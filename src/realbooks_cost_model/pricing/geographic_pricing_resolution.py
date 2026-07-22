from __future__ import annotations

from typing import Any

import pandas as pd

from realbooks_cost_model.geo.proximity import find_nearest_zip_with_credible_support
from realbooks_cost_model.geo.taxonomy import (
    GeoEntityType,
    GeoEvidenceSource,
    GeoPrecision,
    GeoPricingRole,
    GeoValidationStatus,
    pricing_role_for_resolver_level,
)
from realbooks_cost_model.geo.geographic_resolution import resolve_geography_stack
from realbooks_cost_model.geo.zipcodes import normalize_zip_code
from realbooks_cost_model.geo.zone_promotion_policy import ZoneValidationStatus
from realbooks_cost_model.pricing.credibility import (
    blend_local_with_baseline,
    compute_credibility_breakdown,
    compute_credibility_weight,
)
from realbooks_cost_model.pricing.geographic_support import (
    SupportThresholds,
    build_geographic_support_table,
    exclude_non_observed_sources,
    format_geo_id,
    get_support_for_geo,
)
from realbooks_cost_model.pricing.resolution import GeographicPricingResolution
from realbooks_cost_model.taxonomy.refined_categories import refined_baseline_for_request


DEFAULT_MIN_SUPPORT_CONFIG = {
    "zip": 10,
    "nearest_zip": 10,
    "zone": 15,
    "county": 20,
    "cbsa": 25,
    "state": 30,
    "max_distance_miles": 25.0,
}

# Deterministic version metadata for reproducibility/auditability. These are
# hand-maintained constants; bump them when the corresponding logic changes.
RESOLVER_VERSION = "1.3.0"
PRICING_SCHEMA_VERSION = "1.2.0"
GEO_TAXONOMY_VERSION = "1.0.0"
SUPPORT_THRESHOLD_VERSION = "1.0.0"

# ADR 0012: geography remains research/diagnostic evidence until a governed
# challenger clears every promotion gate.  This is deliberately centralized
# so no ZIP/county/metro branch can silently restore point-estimate influence.
PRODUCTION_GEOGRAPHY_WEIGHT = 0.0
def _load_data_snapshot_date() -> str | None:
    """Read `generated` from the data-snapshot manifest; None when absent.

    The manifest (`data/data_snapshot.json`) is written by
    `scripts/build_data_snapshot.py` alongside `data/DATA_SNAPSHOT.md`.
    Never invented: without a manifest the payload keeps emitting None.
    """
    import json
    from pathlib import Path

    for base in (Path(__file__).resolve().parents[3], Path.cwd()):
        manifest = base / "data" / "data_snapshot.json"
        try:
            if manifest.is_file():
                generated = json.loads(manifest.read_text()).get("generated")
                return str(generated) if generated else None
        except (OSError, ValueError):
            return None
    return None


DATA_SNAPSHOT_DATE: str | None = _load_data_snapshot_date()

_BROAD_FALLBACK_LEVELS = {"county", "cbsa", "state"}


def resolve_price_for_location(
    service_category: str,
    zip_code: str | int,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    baseline_estimator: object | None = None,
    provider_geo_support: pd.DataFrame | None = None,
    min_support_config: dict | None = None,
    zone_validation_results: pd.DataFrame | list[dict[str, Any]] | None = None,
    enable_provisionally_validated_zones: bool = False,
    enrichment: object | None = None,
    synthetic_scenario_priors: pd.DataFrame | None = None,
    sub_category: str | None = None,
) -> dict[str, Any]:
    """Resolve one auditable geographic pricing result for a service and ZIP.

    Diagnostic resolution hierarchy (ADR 0010, amended by ADR 0012):

    1. Real transaction support (zip → nearest_zip → zone → county → cbsa →
       state) — support diagnostics only; production weight is exactly zero.
    2. Real service-category baseline — geography not credible, category
       median of observed transactions.
    3. Synthetic scenario prior — only when NO real support exists for the
       category at all, and only if ``synthetic_scenario_priors`` is passed
       explicitly. The result is labeled ``estimate_source=
       synthetic_scenario_prior``, ``confidence=low``, planning-range only.
       (External benchmark priors are fused at the modeling layer — see
       ``modeling/benchmark_fusion.py`` — not walked by this resolver.)

    Provider/listing geolocation support is summarized only as diagnostics. It
    never affects support counts, selected geography, or final estimate.

    ``synthetic_scenario_priors`` accepts the ADR 0010 synthetic transactions
    frame (``data/synthetic/synthetic_transactions_v2.csv``). Rows must carry
    ``model_role=synthetic_scenario_prior`` labels or the call raises: real
    data cannot be smuggled in as a prior, and unlabeled synthetic data cannot
    enter the fallback. Synthetic rows never contribute to support counts,
    credibility weight, or geography validation.

    ``sub_category`` optionally routes the baseline through the promoted
    ``refined_service_category`` median (taxonomy/refined_categories.py) when
    the refined label has >= 30 real observed rows; otherwise the broad
    category median is used and the payload's ``metadata.baseline_taxonomy``
    records why. Without ``sub_category`` the output is unchanged.

    ``enrichment`` optionally accepts a ``geo.schemas.GeoEnrichmentResult``
    (or its ``model_dump()`` dict). Enrichment is attached as **context
    metadata plus named warnings only** — it never changes support counts,
    selected geography, credibility, or the final estimate, because no
    external geo feature has demonstrated out-of-sample pricing lift. Without
    it, the output is byte-identical to the pre-enrichment resolver.
    """
    payload = _resolve_price_core(
        service_category,
        zip_code,
        transactions,
        geo_reference,
        baseline_estimator=baseline_estimator,
        provider_geo_support=provider_geo_support,
        min_support_config=min_support_config,
        zone_validation_results=zone_validation_results,
        enable_provisionally_validated_zones=enable_provisionally_validated_zones,
        synthetic_scenario_priors=synthetic_scenario_priors,
        sub_category=sub_category,
    )
    return _attach_enrichment_context(payload, enrichment)


def _attach_enrichment_context(payload: dict[str, Any], enrichment: object | None) -> dict[str, Any]:
    """Attach optional geo enrichment as context metadata + named warnings."""
    if enrichment is None:
        return payload
    data = (
        enrichment.model_dump()  # type: ignore[union-attr]
        if hasattr(enrichment, "model_dump")
        else dict(enrichment)  # type: ignore[arg-type]
    )
    location = data.get("canonical_location") or {}
    property_context = data.get("property_context")
    hazard_context = data.get("hazard_context")
    supplier_context = data.get("supplier_context")

    warnings = list(payload.get("warnings") or [])
    warnings.append("external_geo_features_available_but_not_validated_for_pricing")
    if property_context:
        warnings.append("parcel_context_used_as_covariate_not_cost_label")
    if hazard_context:
        warnings.append("flood_context_available_not_direct_price_observation")
    if supplier_context:
        warnings.append("supplier_context_available_not_direct_price_observation")
    payload["warnings"] = warnings

    metadata = dict(payload.get("metadata") or {})
    metadata["geo_enrichment"] = {
        "enrichment_level": data.get("enrichment_level"),
        "providers_used": data.get("providers_used"),
        "county": location.get("county"),
        "cbsa": location.get("cbsa"),
        "census_tract": location.get("census_tract"),
        "census_block_group": location.get("census_block_group"),
        "zcta": location.get("zcta"),
        "property_context": property_context,
        "hazard_context": hazard_context,
        "supplier_context": supplier_context,
        "market_context": data.get("market_context") or {},
        "pricing_role": "context_feature_only",
    }
    payload["metadata"] = metadata
    return payload


def _resolve_price_core(
    service_category: str,
    zip_code: str | int,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    baseline_estimator: object | None = None,
    provider_geo_support: pd.DataFrame | None = None,
    min_support_config: dict | None = None,
    zone_validation_results: pd.DataFrame | list[dict[str, Any]] | None = None,
    enable_provisionally_validated_zones: bool = False,
    synthetic_scenario_priors: pd.DataFrame | None = None,
    sub_category: str | None = None,
) -> dict[str, Any]:
    """Core resolver: the real-support fallback walk plus the labeled synthetic tier."""
    config = {**DEFAULT_MIN_SUPPORT_CONFIG, **(min_support_config or {})}
    service = str(service_category).strip().lower()
    warnings: list[str] = []
    warnings.extend(validate_resolver_inputs(transactions, geo_reference))
    fallback_trace: list[dict[str, Any]] = []
    normalized_zip = _normalize_zip(zip_code, warnings)
    reference_row = _reference_row(geo_reference, normalized_zip)
    if normalized_zip and reference_row is None:
        warnings.append("ZIP not found in reference data.")

    support_table = build_geographic_support_table(transactions, geo_reference=geo_reference, thresholds=_thresholds(config))
    baseline = _baseline_estimate(service, transactions, baseline_estimator)
    # Promoted refined-category baseline (Phase 2, promotion & provenance
    # loop): when the caller supplies sub_category and the refined label has
    # sufficient real observed support, the baseline every tier blends toward
    # (and tier-2 falls back to) is the refined median. Geography remains an
    # adjustment around it (ADR 0006) — never the primary signal.
    observed_for_refined = exclude_non_observed_sources(transactions) if not transactions.empty else transactions
    refined_cost_col = "observed_cost" if "observed_cost" in transactions.columns else "amount"
    baseline_taxonomy = refined_baseline_for_request(
        service, sub_category, observed_for_refined, cost_col=refined_cost_col
    )
    if baseline_taxonomy["median"] is not None:
        baseline = float(baseline_taxonomy["median"])
    provider_summary = _provider_geo_summary(provider_geo_support)
    coordinate_metadata = _coordinate_metadata(reference_row, warnings)
    zone_validation_lookup = _zone_validation_lookup(zone_validation_results)
    # Distance diagnostics (nearest_known_zip, nearest support count) must be
    # computed over observed rows only: seed/synthetic rows never appear in
    # any support count, including the geography-stack metadata (ADR 0010).
    geography_stack = resolve_geography_stack(
        zip_code=zip_code,
        geo_reference=geo_reference,
        transactions=observed_for_refined,
        service_category=service,
    )

    if baseline is None:
        # No real support of any kind for this category: last-resort synthetic
        # scenario-prior fallback (ADR 0010), or an honest unresolved result.
        synthetic_result = _synthetic_scenario_prior_resolution(
            synthetic_scenario_priors,
            service=service,
            state=_geo_id("state", reference_row),
            input_zip=zip_code,
            normalized_zip=normalized_zip,
            warnings=warnings,
            coordinate_metadata=coordinate_metadata,
            fallback_trace=fallback_trace,
        )
        if synthetic_result is not None:
            return _payload(synthetic_result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)
        result = GeographicPricingResolution(
            input_zip=str(zip_code),
            normalized_zip=normalized_zip,
            service_category=service,
            selected_geo_level="unresolved",
            selected_geo_id=None,
            selected_geo_label=None,
            assignment_method="unresolved",
            support_count=0,
            baseline_estimate=None,
            local_estimate=None,
            final_estimate=None,
            credibility_weight=0.0,
            confidence="none",
            warnings=[*warnings, "No estimate available."],
            metadata={"coordinate": coordinate_metadata, "provider_geo_ignored": True},
        )
        return _payload(result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)

    if normalized_zip:
        zip_support = get_support_for_geo(support_table, service, "zip", normalized_zip)
        if _accept_support("zip", normalized_zip, zip_support, fallback_trace):
            result = _resolution(
                geo_level="zip",
                geo_id=normalized_zip,
                geo_label=normalized_zip,
                assignment_method="zip_exact_credible",
                support=zip_support,
                baseline=baseline,
                service=service,
                input_zip=zip_code,
                normalized_zip=normalized_zip,
                warnings=warnings,
                metadata={"coordinate": coordinate_metadata},
                config=config,
            )
            return _payload(result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)
        warnings.append("ZIP-level support below threshold.")

        inherited = find_nearest_zip_with_credible_support(
            query_zip=normalized_zip,
            support_table=support_table,
            zip_reference=geo_reference,
            service_category=service,
            min_support=int(config["nearest_zip"]),
            max_distance_miles=float(config["max_distance_miles"]),
        )
        if inherited is not None:
            nearest_support = get_support_for_geo(support_table, service, "zip", inherited["matched_zip"])
            fallback_trace.append(_trace("nearest_zip", inherited["matched_zip"], nearest_support, "accepted", "nearest_zip_credible_support"))
            result = _resolution(
                geo_level="nearest_zip",
                geo_id=inherited["matched_zip"],
                geo_label=f"Nearest credible ZIP {inherited['matched_zip']}",
                assignment_method="nearest_zip_inherited",
                support=nearest_support,
                baseline=baseline,
                service=service,
                input_zip=zip_code,
                normalized_zip=normalized_zip,
                warnings=[*warnings, "Nearest ZIP inherited.", inherited["warning"]],
                metadata={"coordinate": coordinate_metadata, "inheritance": inherited},
                config=config,
            )
            return _payload(result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)
        # Nearest-ZIP inheritance failed: record the rejection so the audit trace
        # reflects every fallback decision (previously this was unreachable code
        # after the return above and silently dropped from the trace).
        fallback_trace.append(_trace("nearest_zip", None, {}, "rejected", "no_credible_nearby_zip"))

    for geo_level, warning, method_suffix in [
        ("zone", "Zone fallback used.", "zone_fallback_credibility_weighted"),
        ("county", "County fallback used.", "county_fallback_credibility_weighted"),
        ("cbsa", "CBSA fallback used.", "cbsa_fallback_credibility_weighted"),
        ("state", "State fallback used.", "state_fallback_credibility_weighted"),
    ]:
        geo_id = _geo_id(geo_level, reference_row)
        if not geo_id:
            fallback_trace.append(_trace(geo_level, None, {}, "skipped", "missing_reference_geo_id"))
            continue
        support = get_support_for_geo(support_table, service, geo_level, geo_id)
        if geo_level == "zone":
            zone_decision = _zone_pricing_decision(
                zone_validation_lookup,
                geo_id,
                service,
                enable_provisionally_validated_zones,
            )
            if not zone_decision["allowed"]:
                fallback_trace.append(
                    _trace(
                        geo_level,
                        geo_id,
                        support,
                        "rejected",
                        str(zone_decision["reason"]),
                    )
                )
                warnings.append(str(zone_decision["warning"]))
                continue
        if _accept_support(geo_level, geo_id, support, fallback_trace):
            result = _resolution(
                geo_level=geo_level,
                geo_id=geo_id,
                geo_label=_geo_label(geo_level, reference_row, geo_id),
                assignment_method=method_suffix,
                support=support,
                baseline=baseline,
                service=service,
                input_zip=zip_code,
                normalized_zip=normalized_zip,
                warnings=[*warnings, warning, f"{geo_level.title()}-level estimate credibility-weighted against service-category baseline."],
                metadata={
                    "coordinate": coordinate_metadata,
                    "zone_validation": _zone_validation_metadata(
                        zone_validation_lookup,
                        geo_id,
                        service,
                    )
                    if geo_level == "zone"
                    else None,
                },
                config=config,
            )
            return _payload(result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)

    baseline_support = get_support_for_geo(support_table, service, "service_category_baseline", service)
    fallback_trace.append(_trace("service_category_baseline", service, baseline_support, "accepted", "geography_not_credible"))
    result = GeographicPricingResolution(
        input_zip=str(zip_code),
        normalized_zip=normalized_zip,
        service_category=service,
        selected_geo_level="service_category_baseline",
        selected_geo_id=service,
        selected_geo_label=service,
        assignment_method="service_category_baseline",
        support_count=int((baseline_support or {}).get("support_count", 0)),
        baseline_estimate=baseline,
        local_estimate=None,
        final_estimate=baseline,
        credibility_weight=0.0,
        confidence="low",
        warnings=[*warnings, "Geography was not credible; service-category baseline used."],
        metadata={
            "coordinate": coordinate_metadata,
            "provider_geo_ignored": True,
            "support_diagnostics": {
                "support_count": int((baseline_support or {}).get("support_count", 0)),
                "min_support": 1,
                "median_cost": baseline,
                "iqr_cost": _safe_float((baseline_support or {}).get("iqr_cost")),
                "std_cost": _safe_float((baseline_support or {}).get("std_cost")),
                "cost_cv": _safe_float((baseline_support or {}).get("cost_cv")),
                "recency_days": _safe_int((baseline_support or {}).get("recency_days")),
            },
        },
    )
    return _payload(result, fallback_trace, provider_summary, geography_stack, baseline_taxonomy)


def _resolution(
    geo_level: str,
    geo_id: str,
    geo_label: str,
    assignment_method: str,
    support: dict[str, Any],
    baseline: float,
    service: str,
    input_zip: str | int,
    normalized_zip: str | None,
    warnings: list[str],
    metadata: dict[str, Any],
    config: dict[str, Any],
) -> GeographicPricingResolution:
    support_count = int(support["support_count"])
    min_support = int(config["nearest_zip"] if geo_level == "nearest_zip" else config.get(geo_level, config["zip"]))
    research_weight = compute_credibility_weight(
        support_count,
        min_support,
        support.get("cost_cv"),
        support.get("recency_days"),
    )
    weight = PRODUCTION_GEOGRAPHY_WEIGHT
    local = float(support["median_cost"])
    final = baseline
    zone_validation = metadata.get("zone_validation") if isinstance(metadata, dict) else None
    zone_status = (
        str(zone_validation.get("validation_status"))
        if isinstance(zone_validation, dict) and zone_validation.get("validation_status")
        else ZoneValidationStatus.EXPERIMENTAL.value
    )
    if geo_level == "zone" and zone_status not in {
        ZoneValidationStatus.CANONICAL_VALIDATED.value,
        ZoneValidationStatus.PROVISIONALLY_VALIDATED.value,
    }:
        warnings = [
            *warnings,
            (
                "Candidate pricing zone was used as an experimental feature only. "
                "This zone is not canonical and has not been validated as an "
                "independent pricing market."
            ),
        ]
    support_diagnostics = {
        "support_count": support_count,
        "min_support": min_support,
        "median_cost": local,
        "iqr_cost": _safe_float(support.get("iqr_cost")),
        "std_cost": _safe_float(support.get("std_cost")),
        "cost_cv": _safe_float(support.get("cost_cv")),
        "recency_days": _safe_int(support.get("recency_days")),
        "min_cost": _safe_float(support.get("min_cost")),
        "max_cost": _safe_float(support.get("max_cost")),
        "research_credibility_weight": research_weight,
        "production_geography_weight": PRODUCTION_GEOGRAPHY_WEIGHT,
    }
    credibility_breakdown = compute_credibility_breakdown(
        support_count, min_support, support.get("cost_cv"), support.get("recency_days")
    )
    credibility_breakdown = {
        **credibility_breakdown,
        "research_credibility_weight": research_weight,
        "final_credibility_weight": PRODUCTION_GEOGRAPHY_WEIGHT,
    }
    return GeographicPricingResolution(
        input_zip=str(input_zip),
        normalized_zip=normalized_zip,
        service_category=service,
        selected_geo_level=geo_level,
        selected_geo_id=str(geo_id),
        selected_geo_label=geo_label,
        assignment_method=assignment_method,
        support_count=support_count,
        baseline_estimate=baseline,
        local_estimate=local,
        final_estimate=final,
        credibility_weight=weight,
        confidence="low",
        warnings=list(
            dict.fromkeys(
                [
                    *warnings,
                    "Geography is diagnostic only and has zero production point-estimate weight.",
                ]
            )
        ),
        metadata={
            **metadata,
            "provider_geo_ignored": True,
            "support_diagnostics": support_diagnostics,
            "credibility_breakdown": credibility_breakdown,
        },
    )


SYNTHETIC_PRIOR_WARNINGS = (
    "Synthetic scenario prior used: no real transaction or benchmark support "
    "is available for this category and geography.",
    "This estimate is a planning range only, not a quote. It is not based on "
    "observed transaction support (ADR 0010).",
)


def _validate_synthetic_priors(priors: pd.DataFrame) -> None:
    """Reject frames that are not the labeled ADR 0010 synthetic lane.

    Two failure modes are blocked symmetrically: real data smuggled in as a
    prior (labels absent/wrong), and synthetic data with its epistemic labels
    stripped.
    """
    if "model_role" not in priors.columns or not (
        priors["model_role"].astype(str) == "synthetic_scenario_prior"
    ).all():
        raise ValueError(
            "synthetic_scenario_priors rows must all carry "
            "model_role='synthetic_scenario_prior' (ADR 0010)."
        )
    if "source_type" in priors.columns and not (
        priors["source_type"].astype(str).str.lower() == "synthetic"
    ).all():
        raise ValueError(
            "synthetic_scenario_priors rows must all carry source_type='synthetic'."
        )
    if "observed_transaction" in priors.columns and priors["observed_transaction"].any():
        raise ValueError(
            "synthetic_scenario_priors rows must all carry observed_transaction=false."
        )


def _synthetic_scenario_prior_resolution(
    priors: pd.DataFrame | None,
    service: str,
    state: str | None,
    input_zip: str | int,
    normalized_zip: str | None,
    warnings: list[str],
    coordinate_metadata: dict[str, Any],
    fallback_trace: list[dict[str, Any]],
) -> GeographicPricingResolution | None:
    """Last-resort scenario-prior fallback; fires only with zero real support.

    Returns None (→ honest unresolved payload) when no labeled priors are
    supplied or none match the category. support_count stays 0 and
    credibility_weight stays 0.0: synthetic rows never count as real support.
    """
    if priors is None or priors.empty:
        fallback_trace.append(
            _trace("synthetic_scenario_prior", None, {}, "skipped", "no_synthetic_priors_supplied")
        )
        return None
    _validate_synthetic_priors(priors)

    rows = priors[priors["service_category"].astype(str).str.lower() == service]
    prior_scope = "category_state" if state else "category_national"
    if state and "state" in rows.columns:
        state_rows = rows[rows["state"].astype(str).str.upper() == str(state).upper()]
        if state_rows.empty:
            prior_scope = "category_national"
        else:
            rows = state_rows
    if rows.empty:
        fallback_trace.append(
            _trace("synthetic_scenario_prior", service, {}, "rejected", "no_matching_synthetic_prior")
        )
        return None

    amounts = pd.to_numeric(rows["amount"], errors="coerce").dropna()
    amounts = amounts[amounts > 0]
    if amounts.empty:
        fallback_trace.append(
            _trace("synthetic_scenario_prior", service, {}, "rejected", "no_matching_synthetic_prior")
        )
        return None

    estimate = float(amounts.median())
    q1, q3 = amounts.quantile(0.25), amounts.quantile(0.75)
    fallback_trace.append(
        _trace("synthetic_scenario_prior", service, {}, "accepted", "no_real_or_benchmark_support")
    )
    return GeographicPricingResolution(
        input_zip=str(input_zip),
        normalized_zip=normalized_zip,
        service_category=service,
        selected_geo_level="synthetic_scenario_prior",
        selected_geo_id=service,
        selected_geo_label=f"Synthetic scenario prior ({prior_scope})",
        assignment_method="synthetic_scenario_prior_fallback",
        support_count=0,  # real support only; synthetic rows never count
        baseline_estimate=None,
        local_estimate=None,
        final_estimate=estimate,
        credibility_weight=0.0,
        confidence="low",
        warnings=[*warnings, *SYNTHETIC_PRIOR_WARNINGS],
        metadata={
            "coordinate": coordinate_metadata,
            "provider_geo_ignored": True,
            "synthetic_prior": {
                "model_role": "synthetic_scenario_prior",
                "prior_scope": prior_scope,
                "state": state,
                "synthetic_row_count": int(len(amounts)),
                "use": "planning_range_only_not_quote",
            },
            "support_diagnostics": {
                "support_count": 0,
                "min_support": 1,
                "median_cost": estimate,
                "iqr_cost": _safe_float(q3 - q1),
                "std_cost": _safe_float(amounts.std(ddof=1)) if len(amounts) > 1 else 0.0,
                "cost_cv": None,
                "recency_days": None,
            },
        },
    )


def _payload(
    result: GeographicPricingResolution,
    fallback_trace: list[dict[str, Any]],
    provider_summary: dict[str, Any],
    geography_stack: object,
    baseline_taxonomy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = result.model_dump()
    if baseline_taxonomy is not None:
        payload["metadata"] = {**(payload.get("metadata") or {}), "baseline_taxonomy": baseline_taxonomy}
    geography_metadata = geography_stack.to_dict()
    geography_metadata["fallback_trace"] = fallback_trace
    official = geography_metadata["official_geography"]
    candidate = geography_metadata["candidate_pricing_zone"]
    distance = geography_metadata["distance_features"]
    payload["geographic_level_used"] = result.selected_geo_level
    payload["geographic_source"] = _geographic_source(result.selected_geo_level).value
    payload["geo_pricing_role_legacy"] = pricing_role_for_resolver_level(result.selected_geo_level).value
    payload["geo_pricing_role"] = _geo_pricing_role(result.selected_geo_level).value
    payload["geo_validation_status"] = _geo_validation_status(result.selected_geo_level).value
    payload["geo_entity_type"] = _geo_entity_type(result.selected_geo_level).value
    payload["geo_precision"] = _geo_precision(result.selected_geo_level).value
    payload["geo_evidence_source"] = payload["geographic_source"]
    payload["latitude"] = official.get("latitude")
    payload["longitude"] = official.get("longitude")
    payload["city"] = official.get("city")
    payload["county"] = official.get("county")
    payload["state"] = official.get("state")
    payload["cbsa_code"] = official.get("cbsa_code")
    payload["cbsa_name"] = official.get("cbsa_name")
    payload["candidate_pricing_zone"] = (
        candidate.get("zone_id")
        if candidate
        else result.selected_geo_id if result.selected_geo_level == "zone" else None
    )
    payload["nearest_known_zip"] = distance.get("nearest_known_zip")
    payload["nearest_known_transaction_distance_miles"] = distance.get(
        "nearest_known_transaction_distance_miles"
    )
    zone_validation = result.metadata.get("zone_validation") if isinstance(result.metadata, dict) else None
    if not isinstance(zone_validation, dict):
        zone_validation = {}
    payload["zone_validation_status"] = zone_validation.get(
        "validation_status",
        payload["geo_validation_status"] if result.selected_geo_level == "zone" else None,
    )
    payload["zone_pricing_role"] = zone_validation.get(
        "pricing_role",
        payload["geo_pricing_role"] if result.selected_geo_level == "zone" else None,
    )
    payload["zone_support_count"] = zone_validation.get("support_count")
    payload["zone_service_support_count"] = zone_validation.get("support_count")
    payload["zone_promotion_eligible"] = zone_validation.get("promotion_eligible", False)
    payload["zone_promotion_blockers"] = zone_validation.get("promotion_blockers", ())
    payload["zone_warning_or_limitation"] = zone_validation.get("warning_or_limitation")
    payload["credibility_score"] = result.credibility_weight
    payload["credibility_label"] = result.confidence
    payload["warning_or_limitation"] = result.warnings[0] if result.warnings else None
    payload["fallback_trace"] = fallback_trace
    payload["geography_metadata"] = geography_metadata
    payload["provider_geo_support_summary"] = provider_summary
    _augment_payload(payload)
    return payload


def _zone_validation_lookup(
    zone_validation_results: pd.DataFrame | list[dict[str, Any]] | None,
) -> dict[tuple[str, str], dict[str, Any]] | None:
    if zone_validation_results is None:
        return None
    frame = (
        zone_validation_results.copy()
        if isinstance(zone_validation_results, pd.DataFrame)
        else pd.DataFrame(zone_validation_results)
    )
    if frame.empty or not {"zone_id", "service_category"}.issubset(frame.columns):
        return {}
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for _, row in frame.iterrows():
        key = (str(row["zone_id"]), str(row["service_category"]).strip().lower())
        lookup[key] = row.to_dict()
    return lookup


def _zone_validation_metadata(
    lookup: dict[tuple[str, str], dict[str, Any]] | None,
    zone_id: str,
    service_category: str,
) -> dict[str, Any]:
    if lookup is None:
        return {
            "validation_status": ZoneValidationStatus.EXPERIMENTAL.value,
            "pricing_role": GeoPricingRole.CANDIDATE_FEATURE.value,
            "promotion_eligible": False,
            "promotion_blockers": ("validation_results_not_supplied",),
            "warning_or_limitation": (
                "Candidate zone is experimental and no promotion validation "
                "result was supplied."
            ),
        }
    return lookup.get(
        (str(zone_id), str(service_category).strip().lower()),
        {
            "validation_status": ZoneValidationStatus.INSUFFICIENT_SUPPORT.value,
            "pricing_role": GeoPricingRole.DIAGNOSTIC_ONLY.value,
            "promotion_eligible": False,
            "promotion_blockers": ("missing_zone_service_validation_result",),
            "warning_or_limitation": "No validation result exists for this zone-service pair.",
        },
    )


def _zone_pricing_decision(
    lookup: dict[tuple[str, str], dict[str, Any]] | None,
    zone_id: str,
    service_category: str,
    enable_provisionally_validated_zones: bool,
) -> dict[str, Any]:
    if lookup is None:
        # Conservative by default: with no zone-validation results supplied,
        # candidate zones are diagnostic only and never price. (Previously
        # this branch failed open as "legacy_zone_behavior", which let
        # unvalidated experimental zones price whenever a caller omitted
        # validation results — inconsistent with the no-promotion policy.)
        return {
            "allowed": False,
            "reason": "zone_validation_not_supplied",
            "warning": (
                "Candidate pricing zone skipped: no zone-validation results were "
                "supplied, so the zone is diagnostic only and not used for pricing."
            ),
        }
    metadata = _zone_validation_metadata(lookup, zone_id, service_category)
    status = str(metadata.get("validation_status", ZoneValidationStatus.EXPERIMENTAL.value))
    if status == ZoneValidationStatus.CANONICAL_VALIDATED.value:
        return {"allowed": True, "reason": status, "warning": "Zone-level pricing used because the zone-service pair is canonical_validated."}
    if status == ZoneValidationStatus.PROVISIONALLY_VALIDATED.value and enable_provisionally_validated_zones:
        return {"allowed": True, "reason": status, "warning": "Zone-level pricing used because ZIP support was sparse. Zone status: provisionally_validated. Use estimate with moderate confidence."}
    return {
        "allowed": False,
        "reason": f"zone_status_{status}_not_pricing_eligible",
        "warning": "Candidate zone is experimental and is reported for diagnostics only. It was not used as a pricing fallback.",
    }


def _geographic_source(geo_level: str) -> GeoEvidenceSource:
    if geo_level == "zip":
        return GeoEvidenceSource.TRANSACTION_RECORD
    if geo_level == "nearest_zip":
        return GeoEvidenceSource.ADMIN_CROSSWALK
    if geo_level == "zone":
        return GeoEvidenceSource.EXPERIMENTAL_CANDIDATE
    if geo_level in {"county", "cbsa", "state"}:
        return GeoEvidenceSource.ADMIN_CROSSWALK
    if geo_level == "service_category_baseline":
        return GeoEvidenceSource.RESOLVER_TRACE
    if geo_level == "synthetic_scenario_prior":
        return GeoEvidenceSource.SYNTHETIC_SCENARIO_PRIOR
    return GeoEvidenceSource.UNKNOWN


def _geo_validation_status(geo_level: str) -> GeoValidationStatus:
    if geo_level == "zip":
        return GeoValidationStatus.OBSERVED
    if geo_level in {"nearest_zip", "county", "cbsa", "state"}:
        return GeoValidationStatus.CROSSWALK_VALIDATED
    if geo_level == "zone":
        return GeoValidationStatus.EXPERIMENTAL
    if geo_level in {"service_category_baseline", "synthetic_scenario_prior"}:
        # Synthetic priors never validate geography (ADR 0010).
        return GeoValidationStatus.UNRESOLVED
    return GeoValidationStatus.UNKNOWN


def _geo_entity_type(geo_level: str) -> GeoEntityType:
    return {
        "zip": GeoEntityType.ZIP,
        "nearest_zip": GeoEntityType.ZIP,
        "zone": GeoEntityType.CANDIDATE_PRICING_ZONE,
        "county": GeoEntityType.COUNTY,
        "cbsa": GeoEntityType.CBSA,
        "state": GeoEntityType.STATE,
        "service_category_baseline": GeoEntityType.SERVICE_CATEGORY_BASELINE,
        "synthetic_scenario_prior": GeoEntityType.SYNTHETIC_SCENARIO_PRIOR,
    }.get(geo_level, GeoEntityType.UNKNOWN)


def _geo_precision(geo_level: str) -> GeoPrecision:
    return {
        "zip": GeoPrecision.ZIP,
        "nearest_zip": GeoPrecision.ZIP_CENTROID,
        "zone": GeoPrecision.ZONE,
        "county": GeoPrecision.COUNTY,
        "cbsa": GeoPrecision.CBSA,
        "state": GeoPrecision.STATE,
        "service_category_baseline": GeoPrecision.SERVICE_CATEGORY,
        "synthetic_scenario_prior": GeoPrecision.SERVICE_CATEGORY,
    }.get(geo_level, GeoPrecision.UNKNOWN)


def _geo_pricing_role(geo_level: str) -> GeoPricingRole:
    if geo_level == "zone":
        return GeoPricingRole.CANDIDATE_FEATURE
    if geo_level == "service_category_baseline":
        return GeoPricingRole.BASELINE_ONLY
    if geo_level in {"unresolved", "synthetic_scenario_prior"}:
        return GeoPricingRole.NOT_FOR_PRICING
    return GeoPricingRole.FALLBACK_LEVEL


def _accept_support(geo_level: str, geo_id: str, support: dict[str, Any], fallback_trace: list[dict[str, Any]]) -> bool:
    if support and bool(support.get("is_credible")):
        fallback_trace.append(_trace(geo_level, geo_id, support, "accepted", "credible_support"))
        return True
    reason = "missing_support" if not support else str(support.get("credibility_reason", "below_min_support"))
    fallback_trace.append(_trace(geo_level, geo_id, support, "rejected", reason))
    return False


def _trace(geo_level: str, geo_id: str | None, support: dict[str, Any], decision: str, reason: str) -> dict[str, Any]:
    return {
        "geo_level": geo_level,
        "geo_id": geo_id,
        "geo_entity_type": _geo_entity_type(geo_level).value,
        "geo_pricing_role": _geo_pricing_role(geo_level).value,
        "geo_validation_status": _geo_validation_status(geo_level).value,
        "geographic_source": _geographic_source(geo_level).value,
        "support_count": int(support.get("support_count", 0)) if support else 0,
        "is_credible": bool(support.get("is_credible", False)) if support else False,
        "decision": decision,
        "reason": reason,
    }


def _baseline_estimate(service: str, transactions: pd.DataFrame, baseline_estimator: object | None) -> float | None:
    if baseline_estimator is not None:
        for method_name in ("predict_baseline", "predict"):
            method = getattr(baseline_estimator, method_name, None)
            if method is None:
                continue
            try:
                value = method(service)
            except TypeError:
                continue
            if isinstance(value, dict):
                for key in ("baseline_estimate", "estimated_cost", "predicted_cost"):
                    if key in value and pd.notna(value[key]):
                        return float(value[key])
            if isinstance(value, (int, float)):
                return float(value)
    if transactions.empty or "service_category" not in transactions.columns:
        return None
    cost_col = "observed_cost" if "observed_cost" in transactions.columns else "amount" if "amount" in transactions.columns else None
    if cost_col is None:
        return None
    # Seed/synthetic prior rows must not move the real category baseline.
    observed = exclude_non_observed_sources(transactions)
    # strip + lower mirrors the support table's _normalize_category: a
    # whitespace-padded category must not produce credible geographic support
    # with no matching baseline (which would kill the whole estimate).
    categories = observed["service_category"].astype(str).str.strip().str.lower()
    rows = observed[categories == service].copy()
    rows[cost_col] = pd.to_numeric(rows[cost_col], errors="coerce")
    rows = rows[rows[cost_col].notna() & (rows[cost_col] >= 0)]
    if rows.empty:
        return None
    return float(rows[cost_col].median())


def _provider_geo_summary(provider_geo_support: pd.DataFrame | None) -> dict[str, Any]:
    if provider_geo_support is None or provider_geo_support.empty:
        return {"support_signal_only": True, "row_count": 0}
    return {
        "support_signal_only": True,
        "row_count": int(len(provider_geo_support)),
        "mean_confidence_score": float(provider_geo_support["provider_geo_confidence_score"].mean()) if "provider_geo_confidence_score" in provider_geo_support.columns else None,
        "mean_risk_score": float(provider_geo_support["provider_geo_risk_score"].mean()) if "provider_geo_risk_score" in provider_geo_support.columns else None,
    }


def _coordinate_metadata(reference_row: pd.Series | None, warnings: list[str]) -> dict[str, Any]:
    if reference_row is None:
        return {}
    precision = str(reference_row.get("coordinate_precision", "unknown") or "unknown")
    metadata = {"coordinate_precision": precision}
    if precision == "zip_centroid":
        warnings.append("ZIP centroid coordinates are approximate, not rooftop precision.")
        metadata["flags"] = ["zip_centroid_approximation", "low_geocode_precision"]
    return metadata


def _thresholds(config: dict[str, Any]) -> SupportThresholds:
    return SupportThresholds(
        min_support_zip=int(config["zip"]),
        min_support_zone=int(config["zone"]),
        min_support_county=int(config["county"]),
        min_support_cbsa=int(config["cbsa"]),
        min_support_state=int(config["state"]),
        max_cost_cv=float(config.get("max_cost_cv", 1.0)),
    )


def _normalize_zip(value: str | int, warnings: list[str]) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        warnings.append("Invalid ZIP.")
        return None


def _reference_row(geo_reference: pd.DataFrame, normalized_zip: str | None) -> pd.Series | None:
    if normalized_zip is None or geo_reference.empty or "zip_code" not in geo_reference.columns:
        return None
    reference = geo_reference.copy()
    reference["_normalized_zip"] = reference["zip_code"].map(_normalize_reference_zip)
    rows = reference[reference["_normalized_zip"] == normalized_zip]
    return None if rows.empty else rows.iloc[0]


def _normalize_reference_zip(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None


def _geo_id(geo_level: str, reference_row: pd.Series | None) -> str | None:
    if reference_row is None:
        return None
    candidates = {
        "zone": ["zone_id", "region_zone_id"],
        "county": ["county_fips", "county_name", "county"],
        "cbsa": ["cbsa_code"],
        "state": ["state"],
    }[geo_level]
    for column in candidates:
        if column in reference_row.index:
            geo_id = format_geo_id(reference_row[column])
            if geo_id:
                return geo_id
    return None


def _geo_label(geo_level: str, reference_row: pd.Series | None, geo_id: str) -> str:
    if reference_row is None:
        return geo_id
    label_columns = {
        "zone": ["zone_name"],
        "county": ["county_name"],
        "cbsa": ["cbsa_name"],
        "state": ["state"],
    }.get(geo_level, [])
    for column in label_columns:
        if column in reference_row.index and pd.notna(reference_row[column]) and str(reference_row[column]).strip():
            return str(reference_row[column]).strip()
    return geo_id


def _confidence(weight: float, support_count: int, geo_level: str | None = None) -> str:
    # Broad fallback tiers (county/cbsa/state) are capped at "medium": a large
    # n at state level means geography below state was NOT credible, and the
    # no-overclaiming policy forbids labeling that "high". estimate_use_tier
    # applies the same cap ("directional" at best for broad tiers).
    if (
        weight >= 0.65
        and support_count >= 25
        and geo_level not in _BROAD_FALLBACK_LEVELS
    ):
        return "high"
    if weight >= 0.35:
        return "medium"
    if weight > 0:
        return "low"
    return "none"


# ---------------------------------------------------------------------------
# Additive payload hardening (version metadata, structured warnings,
# prediction intervals, estimate-use tier). All helpers are total/defensive:
# the augmentation is wrapped so it can never break the canonical payload.
# ---------------------------------------------------------------------------
def _safe_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    f = _safe_float(value)
    return None if f is None else int(f)


def _version_metadata() -> dict[str, Any]:
    return {
        "resolver_version": RESOLVER_VERSION,
        "pricing_schema_version": PRICING_SCHEMA_VERSION,
        "geo_taxonomy_version": GEO_TAXONOMY_VERSION,
        "support_threshold_version": SUPPORT_THRESHOLD_VERSION,
        "data_snapshot_date": DATA_SNAPSHOT_DATE,
    }


def validate_resolver_inputs(transactions: pd.DataFrame, geo_reference: pd.DataFrame) -> list[str]:
    """Return human-readable warnings for missing required input fields.

    Conservative and additive: only warns about genuinely missing *required*
    columns so it never fires on well-formed inputs. Avoids silent pandas
    failures downstream.
    """
    warnings: list[str] = []
    if "service_category" not in transactions.columns:
        warnings.append("Required transaction field missing: service_category.")
    if not any(col in transactions.columns for col in ("observed_cost", "amount")):
        warnings.append("Required transaction field missing: observed_cost or amount.")
    if not any(col in transactions.columns for col in ("zip_code", "normalized_zip")):
        warnings.append("Required transaction field missing: zip_code or normalized_zip.")
    if "zip_code" not in geo_reference.columns:
        warnings.append("Required geo-reference field missing: zip_code.")
    if "state" not in geo_reference.columns:
        warnings.append("Required geo-reference field missing: state.")
    return warnings


_WARNING_CODE_RULES: tuple[tuple[str, str, str], ...] = (
    ("Invalid ZIP.", "INVALID_ZIP", "error"),
    ("ZIP not found in reference data.", "ZIP_NOT_FOUND_IN_REFERENCE", "warning"),
    ("ZIP-level support below threshold.", "ZIP_SUPPORT_BELOW_THRESHOLD", "warning"),
    ("Nearest ZIP inherited.", "NEAREST_ZIP_INHERITED", "info"),
    ("Required transaction field missing", "MISSING_REQUIRED_FIELD", "error"),
    ("Required geo-reference field missing", "MISSING_REQUIRED_FIELD", "error"),
    ("ZIP centroid coordinates", "LOW_GEOCODE_PRECISION", "info"),
    ("diagnostics only", "ZONE_NOT_PRICING_ELIGIBLE", "info"),
    ("not canonical", "ZONE_NOT_PRICING_ELIGIBLE", "info"),
    ("no zone-validation", "ZONE_VALIDATION_NOT_SUPPLIED", "warning"),
    ("Geography was not credible", "SERVICE_BASELINE_USED", "warning"),
    ("No estimate available", "NO_BASELINE_AVAILABLE", "error"),
    ("Synthetic scenario prior used", "SYNTHETIC_SCENARIO_PRIOR_USED", "warning"),
    ("planning range only, not a quote", "PLANNING_RANGE_ONLY_NOT_QUOTE", "warning"),
)

_LEVEL_WARNING_CODES = {
    "county": ("COUNTY_FALLBACK_USED", "warning"),
    "cbsa": ("CBSA_FALLBACK_USED", "warning"),
    "state": ("STATE_FALLBACK_USED", "warning"),
    "service_category_baseline": ("SERVICE_BASELINE_USED", "warning"),
    "synthetic_scenario_prior": ("SYNTHETIC_SCENARIO_PRIOR_USED", "warning"),
}


def _structured_warnings(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Machine-readable warning metadata mirroring the human-readable warnings."""
    level = payload.get("selected_geo_level")
    support_count = payload.get("support_count")
    diagnostics = (payload.get("metadata") or {}).get("support_diagnostics") or {}
    required_support = diagnostics.get("min_support")
    structured: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(code: str, severity: str, message: str) -> None:
        if code in seen:
            return
        seen.add(code)
        structured.append({
            "code": code,
            "severity": severity,
            "message": message,
            "geo_level": level,
            "support_count": support_count,
            "required_support": required_support,
        })

    for warning in payload.get("warnings", []) or []:
        for needle, code, severity in _WARNING_CODE_RULES:
            if needle in str(warning):
                add(code, severity, str(warning))

    if level in _LEVEL_WARNING_CODES:
        code, severity = _LEVEL_WARNING_CODES[level]
        add(code, severity, f"{level} fallback used for pricing.")
    if level == "nearest_zip":
        add("NEAREST_ZIP_INHERITED", "info", "Estimate inherited from nearest credible ZIP.")

    for step in payload.get("fallback_trace", []) or []:
        reason = str(step.get("reason", ""))
        if reason == "no_credible_nearby_zip":
            add("NEAREST_ZIP_NOT_FOUND", "info", "No credible nearby ZIP within distance threshold.")
        if reason == "cost_cv_too_high":
            add("HIGH_COST_VARIANCE", "warning", "Local cost variance too high; support rejected.")

    recency = diagnostics.get("recency_days")
    if isinstance(recency, (int, float)) and recency > 365:
        add("STALE_TRANSACTION_SUPPORT", "warning", "Local transaction support is stale (>365 days).")
    return structured


def _prediction_interval(payload: dict[str, Any]) -> dict[str, Any]:
    """Conservative empirical interval (NOT a formal confidence interval).

    Starts from an IQR/dispersion half-width and widens for low support, high
    cost CV, broad fallback level, stale data, and baseline-only estimates.
    Bounds are clamped to be nonnegative.
    """
    final = _safe_float(payload.get("final_estimate"))
    level = payload.get("selected_geo_level")
    if final is None:
        return {
            "prediction_interval_low": None,
            "prediction_interval_high": None,
            "prediction_interval_method": "no_estimate",
            "prediction_interval_warning": "No estimate available; no interval produced.",
        }

    diagnostics = (payload.get("metadata") or {}).get("support_diagnostics") or {}
    iqr = _safe_float(diagnostics.get("iqr_cost"))
    std = _safe_float(diagnostics.get("std_cost"))
    cost_cv = _safe_float(diagnostics.get("cost_cv"))
    recency = _safe_float(diagnostics.get("recency_days"))
    support_count = _safe_int(payload.get("support_count")) or 0
    weight = _safe_float(payload.get("credibility_weight")) or 0.0
    baseline_only = level == "service_category_baseline" or weight <= 0.0

    if iqr is not None and iqr > 0:
        half = iqr / 2.0
        method = "iqr_empirical"
    elif std is not None and std > 0:
        half = std
        method = "std_empirical"
    else:
        half = 0.5 * final
        method = "relative_dispersion"

    multiplier = 1.0
    if support_count < 10:
        multiplier *= 2.0
    elif support_count < 25:
        multiplier *= 1.5
    if cost_cv is not None and cost_cv > 1.0:
        multiplier *= 1.0 + min(cost_cv, 2.0)
    if level in _BROAD_FALLBACK_LEVELS:
        multiplier *= 1.5 if level != "state" else 2.0
    if recency is not None and recency > 365:
        multiplier *= 1.25
    if recency is not None and recency > 730:
        multiplier *= 1.25
    if baseline_only:
        multiplier *= 1.75
        method = "baseline_wide"

    half *= multiplier
    if baseline_only:
        half = max(half, 0.15 * final)
    low = max(0.0, final - half)
    high = final + half
    return {
        "prediction_interval_low": round(low, 2),
        "prediction_interval_high": round(high, 2),
        "prediction_interval_method": method,
        "prediction_interval_warning": (
            "Empirical conservative band, not a formal statistical confidence "
            "interval; widened for low support, high variance, broad fallback, "
            "stale data, or baseline-only estimates."
        ),
    }


def _estimate_use_tier(payload: dict[str, Any]) -> str:
    """Decision-use tier from support, credibility, fallback level, variance, recency."""
    level = payload.get("selected_geo_level")
    final = _safe_float(payload.get("final_estimate"))
    if final is None or level == "unresolved":
        return "insufficient_evidence"
    support_count = _safe_int(payload.get("support_count")) or 0
    weight = _safe_float(payload.get("credibility_weight")) or 0.0
    diagnostics = (payload.get("metadata") or {}).get("support_diagnostics") or {}
    cost_cv = _safe_float(diagnostics.get("cost_cv"))
    recency = _safe_float(diagnostics.get("recency_days"))
    stale = recency is not None and recency > 365
    high_variance = cost_cv is not None and cost_cv > 1.0

    if level in {"service_category_baseline", "synthetic_scenario_prior"}:
        return "planning_only"
    if (level in {"zip", "nearest_zip"} and support_count >= 25 and weight >= 0.65
            and not high_variance and not stale):
        return "pricing_grade"
    if weight >= 0.35 and support_count >= 10:
        return "directional"
    if weight > 0:
        return "planning_only"
    return "insufficient_evidence"


def _estimate_source(payload: dict[str, Any]) -> str:
    """Provenance of the final estimate, so a synthetic-backed number can never
    masquerade as a normal prediction downstream."""
    level = payload.get("selected_geo_level")
    if level == "synthetic_scenario_prior":
        return "synthetic_scenario_prior"
    if payload.get("final_estimate") is None:
        return "none"
    return "real_transaction_support"


def _augment_payload(payload: dict[str, Any]) -> None:
    """Attach additive hardening fields to the payload in place.

    Wrapped defensively: any failure attaches an error marker rather than
    breaking the canonical payload, so existing callers/tests are unaffected.
    """
    try:
        payload.update(_version_metadata())
        structured = _structured_warnings(payload)
        payload["structured_warnings"] = structured
        payload["warning_codes"] = [item["code"] for item in structured]
        payload.update(_prediction_interval(payload))
        payload["estimate_use_tier"] = _estimate_use_tier(payload)
        payload["estimate_source"] = _estimate_source(payload)
        payload["credibility_breakdown"] = (payload.get("metadata") or {}).get("credibility_breakdown")
    except Exception as exc:  # pragma: no cover - defensive, must not break pricing
        payload["augmentation_error"] = f"{type(exc).__name__}: {exc}"

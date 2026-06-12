from __future__ import annotations

from typing import Any

import pandas as pd


FORBIDDEN_PRICING_COLUMNS = {"final_price", "price_estimate", "local_cost_factor", "zone_assignment", "region_zone_id"}
RISK_FLAGS = {
    "address_conflict",
    "registry_conflict",
    "suite_conflict",
    "service_area_only",
    "out_of_metro_hq",
    "missing_address",
    "zip_centroid_approximation",
}


def build_provider_geo_support_features(
    provider_entities: pd.DataFrame,
    listing_instances: pd.DataFrame,
    job_geo_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build provider geolocation diagnostics as support signals only.

    Scores are provisional heuristics for data quality review. They are not
    validated pricing coefficients and do not compute price estimates, local
    adjustment factors, or zone assignments.
    """
    del job_geo_df
    columns = [
        "provider_entity_id",
        "service_category",
        "observed_search_area_count",
        "listing_instance_count",
        "unique_zip_count",
        "has_address_conflict",
        "has_registry_conflict",
        "has_suite_conflict",
        "has_service_area_only",
        "has_out_of_metro_hq",
        "has_zip_centroid_only",
        "provider_geo_confidence_score",
        "provider_geo_risk_score",
        "support_signal_only",
        "warnings",
    ]
    if provider_entities.empty:
        return pd.DataFrame(columns=columns)

    listing_lookup = listing_instances.copy() if not listing_instances.empty else pd.DataFrame()
    rows: list[dict[str, Any]] = []
    for _, entity in provider_entities.iterrows():
        provider_id = str(entity.get("provider_entity_id"))
        evidence_ids = set(_list_field(entity.get("evidence_listing_ids")))
        matched_listings = (
            listing_lookup[listing_lookup.get("listing_id", pd.Series(dtype=str)).astype(str).isin(evidence_ids)]
            if evidence_ids and not listing_lookup.empty and "listing_id" in listing_lookup.columns
            else pd.DataFrame()
        )
        categories = _list_field(entity.get("service_categories")) or sorted(set(_flatten_series(matched_listings.get("service_categories"))))
        if not categories:
            categories = ["unknown"]
        flags = set(_list_field(entity.get("flags")))
        for _, listing in matched_listings.iterrows():
            flags.update(_list_field(listing.get("flags")))
            if str(listing.get("coordinate_precision") or "").lower() == "zip_centroid":
                flags.add("zip_centroid_approximation")

        observed_search_areas = set(_list_field(entity.get("observed_search_areas")))
        observed_search_areas.update(str(value).strip() for value in matched_listings.get("search_area", pd.Series(dtype=str)).dropna() if str(value).strip())
        zips = set(_list_field(entity.get("canonical_zip")))
        zips.update(str(value).strip() for value in matched_listings.get("public_contact_zip", pd.Series(dtype=str)).dropna() if str(value).strip())

        for category in categories:
            row = {
                "provider_entity_id": provider_id,
                "service_category": category,
                "observed_search_area_count": len(observed_search_areas),
                "listing_instance_count": int(entity.get("listing_instance_count") or len(matched_listings) or 0),
                "unique_zip_count": len(zips),
                "has_address_conflict": "address_conflict" in flags,
                "has_registry_conflict": "registry_conflict" in flags,
                "has_suite_conflict": "suite_conflict" in flags,
                "has_service_area_only": "service_area_only" in flags,
                "has_out_of_metro_hq": "out_of_metro_hq" in flags,
                "has_zip_centroid_only": "zip_centroid_approximation" in flags or str(entity.get("coordinate_precision") or "").lower() == "zip_centroid",
                "support_signal_only": True,
            }
            row["provider_geo_confidence_score"] = _confidence_score(flags)
            row["provider_geo_risk_score"] = _risk_score(flags)
            row["warnings"] = ";".join(_warnings(row, flags))
            rows.append(row)

    result = pd.DataFrame(rows, columns=columns)
    forbidden = FORBIDDEN_PRICING_COLUMNS.intersection(result.columns)
    if forbidden:
        raise AssertionError(f"Provider geo support features emitted forbidden pricing columns: {sorted(forbidden)}")
    return result


def _confidence_score(flags: set[str]) -> float:
    score = 1.0
    penalties = {
        "service_area_only": 0.20,
        "registry_conflict": 0.20,
        "address_conflict": 0.20,
        "suite_conflict": 0.15,
        "zip_centroid_approximation": 0.10,
        "cross_city_listing": 0.10,
        "missing_address": 0.20,
        "out_of_metro_hq": 0.15,
    }
    for flag, penalty in penalties.items():
        if flag in flags:
            score -= penalty
    return round(max(0.0, min(1.0, score)), 3)


def _risk_score(flags: set[str]) -> float:
    return round(min(1.0, 0.15 * len(flags.intersection(RISK_FLAGS))), 3)


def _warnings(row: dict[str, Any], flags: set[str]) -> list[str]:
    warnings = []
    if row["listing_instance_count"] < 2:
        warnings.append("provider_geo_signals_are_sparse")
    if flags.intersection({"address_conflict", "registry_conflict", "suite_conflict"}):
        warnings.append("provider_geo_signals_are_conflicting")
    if "service_area_only" in flags:
        warnings.append("provider_geo_signals_are_service_area_based")
    if "zip_centroid_approximation" in flags:
        warnings.append("provider_geo_uses_zip_centroid_approximation")
    return warnings


def _list_field(value: Any) -> list[str]:
    if value is None or (not isinstance(value, list) and pd.isna(value)):
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).replace("|", ";").split(";") if part.strip()]


def _flatten_series(series: pd.Series | None) -> list[str]:
    if series is None:
        return []
    values: list[str] = []
    for value in series.dropna():
        values.extend(_list_field(value))
    return values

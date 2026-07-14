"""Canonical, in-code catalog of candidate external data sources.

This catalog is the machine-readable expression of the research memo
"Candidate Data Sources - Scope-First Prioritization". It records, for each
candidate source, its provenance (``source_type``), its admissible statistical
role (``cost_role``), its training eligibility, and its ingestion wave.

The catalog is deliberately data, not behavior: it drives documentation and the
``validate_source_catalog`` guardrails, and it makes the scope-first policy
auditable. No source becomes training truth merely because it has a dollar
amount attached — eligibility is governed entirely by ``cost_role``.

Principle (do not weaken): scope is the primary pricing signal; property
context is secondary; geography is a trim-level adjustment.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from collections.abc import Iterable, Mapping
from typing import Any

from realbooks_cost_model.external.source_provenance import (
    CostRole,
    IngestionWave,
    SourceType,
    TrainingEligibility,
    assert_no_ineligible_training_targets,
    infer_training_eligibility,
)


@dataclass(frozen=True)
class CandidateSource:
    """One candidate external data source and its governed role."""

    source_id: str
    name: str
    tier: int
    ingestion_wave: IngestionWave
    source_type: SourceType
    cost_role: CostRole
    training_eligibility: TrainingEligibility
    signal_strength: str
    integration_cost: str
    geographic_scope: str
    primary_join_keys: tuple[str, ...]
    known_biases: tuple[str, ...]
    recommended_use: str
    entry_points: tuple[str, ...] = ()
    notes: str = ""
    # A source may only enter PRODUCTION model targets after a recorded
    # promotion/evaluation decision (see the promotion criteria in
    # docs/external_data_source_strategy.md). Passing the schema/bias-control
    # adapters makes a record *eligible*, never *promoted*. Default False.
    promotion_recorded: bool = False
    promotion_reference: str = ""


# Ordering of training eligibilities from most permissive to most conservative.
# A catalog entry may only deviate from ``infer_training_eligibility`` by being
# *more* conservative, and only when its deviation is documented (known_biases).
_CONSERVATISM_RANK: dict[TrainingEligibility, int] = {
    TrainingEligibility.ELIGIBLE_OBSERVATION: 1,
    TrainingEligibility.ELIGIBLE_AFTER_DEBIASING: 2,
    TrainingEligibility.ELIGIBLE_FEATURE_ONLY: 3,
    TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY: 3,
    TrainingEligibility.ELIGIBLE_TRIM_ONLY: 3,
    TrainingEligibility.NOT_TRAINING_ELIGIBLE: 4,
}


_CANDIDATE_SOURCES: tuple[CandidateSource, ...] = (
    CandidateSource(
        source_id="county_building_permits",
        name="County building-permit records",
        tier=1,
        ingestion_wave=IngestionWave.WAVE_2,
        source_type=SourceType.ADMINISTRATIVE_PERMIT_RECORD,
        cost_role=CostRole.DECLARED_PROJECT_COST,
        training_eligibility=TrainingEligibility.ELIGIBLE_AFTER_DEBIASING,
        signal_strength="high (real scope-adjacent project valuations, at scale)",
        integration_cost="high (per-county portals, schema drift, address joins)",
        geographic_scope="per-county (FL pilot first)",
        primary_join_keys=("address", "parcel_id", "permit_id"),
        known_biases=(
            "applicant-declared valuation, not invoiced cost",
            "systematic under-reporting to reduce fees",
            "permitted-work skew (unpermitted work invisible)",
            "one aggregate value per permit, not line items",
        ),
        recommended_use=(
            "Weak/declared project observations only after debiasing against "
            "receipt-derived actuals; pilot one open-data county before scaling."
        ),
        entry_points=(
            "realbooks_cost_model.external.wave2.permit_schema",
            "realbooks_cost_model.external.wave2.permit_debiasing",
        ),
        notes=(
            "Wave 2: schema + debiasing adapter implemented "
            "(external.wave2.permit_debiasing); promotion to targets still gated "
            "on the documented evidence criteria."
        ),
    ),
    CandidateSource(
        source_id="hud_cdbg_rehab",
        name="HUD CDBG housing-rehabilitation records",
        tier=1,
        ingestion_wave=IngestionWave.WAVE_3,
        source_type=SourceType.PROCUREMENT_PROGRAM_RECORD,
        cost_role=CostRole.OBSERVED_PROJECT_COST,
        # Conservative override: observed project costs, but a program/population
        # biased sample, so not default training truth until controlled.
        training_eligibility=TrainingEligibility.ELIGIBLE_AFTER_DEBIASING,
        signal_strength="medium-high (real rehab project totals)",
        integration_cost="high (program data access, schema adapters)",
        geographic_scope="national (program-defined jurisdictions)",
        primary_join_keys=("address", "project_id"),
        known_biases=(
            "code-compliance / scope-of-work skew vs market rehab",
            "affordable-housing population sample, not investor flips",
            "project totals, not line items",
        ),
        recommended_use=(
            "Useful real observations, but population-biased; admit only after "
            "population-bias controls and debiasing are in place."
        ),
        entry_points=(
            "realbooks_cost_model.external.wave3.hud_cdbg_schema",
            "realbooks_cost_model.external.wave3.population_bias",
        ),
        notes=(
            "Wave 3: schema + population-bias control implemented "
            "(external.wave3.population_bias); eligibility downgraded from "
            "observation to after-debiasing; promotion still gated on evidence."
        ),
    ),
    CandidateSource(
        source_id="csi_masterformat_craftsman",
        name="CSI MasterFormat / Craftsman scope structure",
        tier=2,
        ingestion_wave=IngestionWave.WAVE_2,
        source_type=SourceType.TAXONOMY_SCHEMA_REFERENCE,
        cost_role=CostRole.TAXONOMY_REFERENCE,
        training_eligibility=TrainingEligibility.NOT_TRAINING_ELIGIBLE,
        signal_strength="n/a (vocabulary, not cost values)",
        integration_cost="low-medium (mapping work)",
        geographic_scope="national vocabulary",
        primary_join_keys=("service_category", "scope_code"),
        known_biases=("vocabulary only; no cost content",),
        recommended_use=(
            "Scope decomposition vocabulary for normalizing line-item "
            "categories. Vocabulary only."
        ),
        notes=(
            "LICENSING WARNING: use the free MasterFormat/Craftsman *structure* "
            "only. Do NOT ingest proprietary RSMeans cost tables."
        ),
    ),
    CandidateSource(
        source_id="bls_ppi_assemblies_methodology",
        name="BLS PPI assemblies methodology",
        tier=2,
        ingestion_wave=IngestionWave.WAVE_2,
        source_type=SourceType.STATISTICAL_METHODOLOGY_REFERENCE,
        cost_role=CostRole.DECOMPOSITION_TEMPLATE,
        training_eligibility=TrainingEligibility.NOT_TRAINING_ELIGIBLE,
        signal_strength="n/a (methodology, not cost values)",
        integration_cost="low (documentation review)",
        geographic_scope="national methodology",
        primary_join_keys=(),
        known_biases=("methodology document; not target data",),
        recommended_use=(
            "Reference for decomposing project cost into material/labor "
            "assemblies. Not target data."
        ),
    ),
    CandidateSource(
        source_id="florida_statewide_parcels",
        name="Florida statewide parcel data",
        tier=3,
        ingestion_wave=IngestionWave.WAVE_1,
        source_type=SourceType.ADMINISTRATIVE_ASSESSMENT_RECORD,
        cost_role=CostRole.PROPERTY_CONTEXT_FEATURE,
        training_eligibility=TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
        signal_strength="medium (property context, not cost)",
        integration_cost="low-medium (statewide GIS, normalized addresses)",
        geographic_scope="Florida only",
        primary_join_keys=("parcel_id", "site_address", "normalized_site_address"),
        known_biases=(
            "assessment lag vs market reality",
            "coarse construction-class fields",
            "Florida-only coverage",
        ),
        recommended_use=(
            "Property-context enrichment (year built, area, value split) as "
            "model features. Assessment values are NOT rehab cost."
        ),
        entry_points=("realbooks_cost_model.external.wave1.parcel_schema",),
    ),
    CandidateSource(
        source_id="bls_oews_wages",
        name="BLS OEWS wages by trade x metro",
        tier=4,
        ingestion_wave=IngestionWave.WAVE_1,
        source_type=SourceType.STATISTICAL_BENCHMARK,
        cost_role=CostRole.LABOR_INPUT_PRICE,
        training_eligibility=TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
        signal_strength="medium (labor input price anchor)",
        integration_cost="low (annual public tables)",
        geographic_scope="national, by metro (CBSA)",
        primary_join_keys=("area_code", "occupation_code"),
        known_biases=(
            "excludes self-employed and 1099 trades",
            "annual cadence (slow to reflect spikes)",
        ),
        recommended_use=(
            "Labor input-price feature / calibration anchor. Never an observed "
            "contractor invoice and never a target."
        ),
        entry_points=("realbooks_cost_model.external.wave1.bls_oews_schema",),
    ),
    CandidateSource(
        source_id="bls_ppi_materials",
        name="BLS PPI construction-material series",
        tier=4,
        ingestion_wave=IngestionWave.WAVE_1,
        source_type=SourceType.STATISTICAL_INDEX,
        cost_role=CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR,
        training_eligibility=TrainingEligibility.ELIGIBLE_FEATURE_ONLY,
        signal_strength="medium (temporal normalization factor)",
        integration_cost="low (monthly public series)",
        geographic_scope="national index",
        primary_join_keys=("series_id", "material_group"),
        known_biases=(
            "category mapping required; explicit generic fallback needed",
            "national index does not capture local supply shocks",
        ),
        recommended_use=(
            "Temporal normalization of historical costs to a reference period. "
            "Never a project-cost prediction target."
        ),
        entry_points=(
            "realbooks_cost_model.external.wave1.bls_ppi_schema",
            "realbooks_cost_model.external.temporal_normalization",
        ),
    ),
    CandidateSource(
        source_id="census_fred_nahb_market",
        name="Census/FRED/NAHB permit valuation & market-activity series",
        tier=5,
        ingestion_wave=IngestionWave.DEFERRED,
        source_type=SourceType.MARKET_CONTEXT_SERIES,
        cost_role=CostRole.MARKET_CONTEXT_COVARIATE_TRIM,
        training_eligibility=TrainingEligibility.ELIGIBLE_TRIM_ONLY,
        signal_strength="low (market context, not pricing foundation)",
        integration_cost="low (public APIs)",
        geographic_scope="national / metro",
        primary_join_keys=("area_code", "period"),
        known_biases=(
            "market activity is not project cost",
            "geography is a trim, not the pricing engine",
        ),
        recommended_use=(
            "Trim-level covariate only. Must never be promoted to a canonical "
            "pricing foundation."
        ),
        notes="Deferred; revisit only if held-out validation promotes geography.",
    ),
    CandidateSource(
        source_id="cost_to_renovate_seed",
        name="Cost To Renovate existing seed",
        tier=5,
        ingestion_wave=IngestionWave.ALREADY_INTEGRATED,
        source_type=SourceType.BENCHMARK_COST_GUIDE,
        cost_role=CostRole.BENCHMARK_PRIOR,
        training_eligibility=TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY,
        signal_strength="low-medium (benchmark prior)",
        integration_cost="already integrated",
        geographic_scope="by ZIP (published guide)",
        primary_join_keys=("service_category", "zip_code"),
        known_biases=(
            "published guide, not observed transactions",
            "homeowner/retail framing",
        ),
        recommended_use=(
            "Benchmark prior for seed/external blending only. Never observed "
            "transaction truth."
        ),
        entry_points=("realbooks_cost_model.external.cost_to_renovate_scraper",),
        notes="See docs/external_data/cost_to_renovate.md.",
    ),
    CandidateSource(
        source_id="doe_nlr_remdb",
        name="DOE/NLR National Residential Efficiency Measures Database",
        tier=4,
        ingestion_wave=IngestionWave.ALREADY_INTEGRATED,
        source_type=SourceType.BENCHMARK_COST_GUIDE,
        cost_role=CostRole.BENCHMARK_PRIOR,
        training_eligibility=TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY,
        signal_strength="medium (transparent national retrofit price regressions)",
        integration_cost="low (public versioned workbooks and guidance)",
        geographic_scope="national; 2023-dollar basis",
        primary_join_keys=("component_name", "component_class"),
        known_biases=(
            "modeled national price ranges, not observed RealBooks transactions",
            "reference scenarios evaluate publisher regressions at metric-bound midpoints",
            "publisher source mix and confidence vary by component",
        ),
        recommended_use=(
            "National scope-resolved benchmark prior and range sanity check only; "
            "never transaction truth or geographic validation evidence."
        ),
        entry_points=(
            "realbooks_cost_model.external.remdb",
            "scripts/collect_public_rehab_benchmarks.py",
        ),
        notes=(
            "All populated machine-readable fields are preserved. Official raw "
            "workbooks and calculation guidance remain cached lineage artifacts."
        ),
    ),
    CandidateSource(
        source_id="attom_buildchek",
        name="ATTOM / BuildChek property & permit aggregator",
        tier=5,
        ingestion_wave=IngestionWave.DEFERRED,
        source_type=SourceType.THIRD_PARTY_AGGREGATOR,
        cost_role=CostRole.CROSS_CHECK_ONLY,
        training_eligibility=TrainingEligibility.NOT_TRAINING_ELIGIBLE,
        signal_strength="convenience layer (re-packaged public data)",
        integration_cost="medium (commercial API, licensing)",
        geographic_scope="national",
        primary_join_keys=("parcel_id", "address"),
        known_biases=(
            "re-packaged third-party data; provenance one step removed",
            "licensing constraints",
        ),
        recommended_use=(
            "Convenience/cross-check layer only, never primary truth. Prefer "
            "the underlying public sources."
        ),
        notes="Deferred; not a substitute for first-party parcel/permit ingestion.",
    ),
    CandidateSource(
        source_id="estimationpro_ai_api",
        name="estimationpro.ai (or similar) free construction-cost API",
        tier=5,
        ingestion_wave=IngestionWave.REJECTED,
        source_type=SourceType.THIRD_PARTY_AGGREGATOR,
        cost_role=CostRole.CROSS_CHECK_ONLY,
        training_eligibility=TrainingEligibility.NOT_TRAINING_ELIGIBLE,
        signal_strength="opaque (unknown provenance)",
        integration_cost="low (API) but unverifiable",
        geographic_scope="unknown",
        primary_join_keys=(),
        known_biases=(
            "opaque provenance / methodology",
            "cannot audit how numbers are produced",
        ),
        recommended_use=(
            "Cross-check only, never training truth. Rejected for training due "
            "to unauditable provenance."
        ),
        notes="Rejected for training; usable only as an external sanity check.",
    ),
)


def get_candidate_sources() -> tuple[CandidateSource, ...]:
    """Return the full, deterministic candidate-source catalog."""
    return _CANDIDATE_SOURCES


def get_sources_by_wave(wave: IngestionWave) -> tuple[CandidateSource, ...]:
    """Return all sources scheduled for a given ingestion wave."""
    wave = IngestionWave(wave)
    return tuple(s for s in _CANDIDATE_SOURCES if s.ingestion_wave == wave)


def get_sources_by_cost_role(cost_role: CostRole) -> tuple[CandidateSource, ...]:
    """Return all sources admitted under a given cost role."""
    cost_role = CostRole(cost_role)
    return tuple(s for s in _CANDIDATE_SOURCES if s.cost_role == cost_role)


def get_training_eligible_sources(
    *, include_after_debiasing: bool = False
) -> tuple[CandidateSource, ...]:
    """Return sources that may contribute to training targets.

    By default this is only sources whose eligibility is
    ``eligible_observation``. With ``include_after_debiasing=True`` it also
    includes ``eligible_after_debiasing`` sources (which still require an
    explicit debiasing step before any target use).
    """
    allowed = {TrainingEligibility.ELIGIBLE_OBSERVATION}
    if include_after_debiasing:
        allowed.add(TrainingEligibility.ELIGIBLE_AFTER_DEBIASING)
    return tuple(s for s in _CANDIDATE_SOURCES if s.training_eligibility in allowed)


def catalog_source_eligibility() -> dict[str, TrainingEligibility]:
    """Return ``source_id -> training_eligibility`` for the whole catalog.

    Pass this to
    :func:`source_provenance.assert_no_ineligible_training_targets` so the
    source-level conservative downgrades (e.g. HUD CDBG, county permits) are
    enforced in addition to the role rule.
    """
    return {s.source_id: s.training_eligibility for s in _CANDIDATE_SOURCES}


def assert_records_respect_catalog(records: Iterable[Mapping[str, Any]]) -> None:
    """Catalog-aware training-target guard.

    Convenience wrapper that enforces both the role rule and each record's
    source-level catalog eligibility.
    """
    assert_no_ineligible_training_targets(
        records, source_eligibility=catalog_source_eligibility()
    )


def promoted_source_ids() -> frozenset[str]:
    """Return source IDs with a recorded promotion decision.

    Currently empty: no Wave 2/3 source has cleared the promotion gate. This is
    intentional — passing the bias-control adapters is necessary but not
    sufficient for production target use.
    """
    return frozenset(
        s.source_id for s in _CANDIDATE_SOURCES if s.promotion_recorded
    )


def assert_promotion_recorded(records: Iterable[Mapping[str, Any]]) -> None:
    """Raise if any record's source lacks a recorded promotion decision.

    This is a *separate, stricter* gate than eligibility. A record may be
    eligible (correct role, bias-adjusted, catalog-allowed) yet still barred
    from production targets until a promotion/evaluation decision is recorded for
    its source in the catalog. Records with no catalog ``source_id`` (e.g. raw
    RealBooks receipts) are not governed by this catalog gate.
    """
    promoted = promoted_source_ids()
    known = {s.source_id for s in _CANDIDATE_SOURCES}
    for index, record in enumerate(records):
        source_id = record.get("source_id")
        if source_id in known and source_id not in promoted:
            raise ValueError(
                f"Record at position {index} comes from source '{source_id}', "
                "which has no recorded promotion decision; it cannot enter "
                "production model targets yet (see promotion criteria in "
                "docs/external_data_source_strategy.md)."
            )


def validate_source_catalog() -> None:
    """Validate catalog invariants; raise ``ValueError`` on any violation.

    Enforces the scope-first guardrails so the catalog cannot silently drift
    into treating geography, parcels, benchmarks, indices, taxonomy, or
    aggregators as observed cost truth.
    """
    sources = _CANDIDATE_SOURCES

    # 1. Unique source IDs.
    seen: set[str] = set()
    for source in sources:
        if source.source_id in seen:
            raise ValueError(f"Duplicate source_id in catalog: {source.source_id!r}.")
        seen.add(source.source_id)

    for source in sources:
        # 2. Tier bounds.
        if not 1 <= source.tier <= 5:
            raise ValueError(
                f"{source.source_id}: tier {source.tier} out of range 1..5."
            )

        # 3. Wave 1 must be low-integration and must not include permit ingestion.
        if source.ingestion_wave == IngestionWave.WAVE_1:
            if source.source_type == SourceType.ADMINISTRATIVE_PERMIT_RECORD:
                raise ValueError(
                    f"{source.source_id}: county permit ingestion cannot be Wave 1."
                )
            if "high" in source.integration_cost.lower():
                raise ValueError(
                    f"{source.source_id}: Wave 1 sources must be low-integration."
                )

        # 4. Training eligibility matches inference, or is a documented, more
        #    conservative override.
        inferred = infer_training_eligibility(source.cost_role)
        if source.training_eligibility != inferred:
            is_more_conservative = (
                _CONSERVATISM_RANK[source.training_eligibility]
                > _CONSERVATISM_RANK[inferred]
            )
            if not (is_more_conservative and source.known_biases):
                raise ValueError(
                    f"{source.source_id}: training_eligibility "
                    f"{source.training_eligibility.value!r} disagrees with inferred "
                    f"{inferred.value!r} and is not a documented conservative override."
                )

        # 5. No third-party aggregator is an eligible observation.
        if source.source_type == SourceType.THIRD_PARTY_AGGREGATOR:
            if source.training_eligibility == TrainingEligibility.ELIGIBLE_OBSERVATION:
                raise ValueError(
                    f"{source.source_id}: third-party aggregators cannot be "
                    "eligible observations."
                )
            if source.cost_role in {
                CostRole.OBSERVED_LINE_ITEM_COST,
                CostRole.OBSERVED_PROJECT_COST,
            }:
                raise ValueError(
                    f"{source.source_id}: third-party aggregators cannot hold an "
                    "observed cost role."
                )

        # 6. No taxonomy/methodology source is training eligible.
        if source.source_type in {
            SourceType.TAXONOMY_SCHEMA_REFERENCE,
            SourceType.STATISTICAL_METHODOLOGY_REFERENCE,
        }:
            if source.training_eligibility != TrainingEligibility.NOT_TRAINING_ELIGIBLE:
                raise ValueError(
                    f"{source.source_id}: taxonomy/methodology sources must be "
                    "not_training_eligible."
                )

        # 7. No market-context source is admitted above trim level.
        if source.source_type == SourceType.MARKET_CONTEXT_SERIES:
            if source.cost_role != CostRole.MARKET_CONTEXT_COVARIATE_TRIM:
                raise ValueError(
                    f"{source.source_id}: market-context sources must be "
                    "trim-level covariates only."
                )
            if source.training_eligibility not in {
                TrainingEligibility.ELIGIBLE_TRIM_ONLY,
                TrainingEligibility.NOT_TRAINING_ELIGIBLE,
            }:
                raise ValueError(
                    f"{source.source_id}: market-context sources cannot be "
                    "admitted above trim level."
                )

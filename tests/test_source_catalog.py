"""Source-catalog guardrail tests (the scope-first contract)."""

import pytest

from realbooks_cost_model.external.source_catalog import (
    get_candidate_sources,
    get_sources_by_cost_role,
    get_sources_by_wave,
    get_training_eligible_sources,
    validate_source_catalog,
)
from realbooks_cost_model.external.source_provenance import (
    CostRole,
    IngestionWave,
    SourceType,
    TrainingEligibility,
)


def _by_id(source_id):
    for source in get_candidate_sources():
        if source.source_id == source_id:
            return source
    raise KeyError(source_id)


def test_catalog_validates():
    # Must not raise.
    validate_source_catalog()


def test_source_catalog_has_unique_ids():
    ids = [s.source_id for s in get_candidate_sources()]
    assert len(ids) == len(set(ids))


def test_wave1_sources_are_low_integration_and_not_target_contaminating():
    wave1 = get_sources_by_wave(IngestionWave.WAVE_1)
    assert {s.source_id for s in wave1} == {
        "florida_statewide_parcels",
        "bls_oews_wages",
        "bls_ppi_materials",
    }
    for source in wave1:
        assert "high" not in source.integration_cost.lower()
        assert source.source_type != SourceType.ADMINISTRATIVE_PERMIT_RECORD
        # No Wave 1 source may be a direct observed cost.
        assert source.training_eligibility != TrainingEligibility.ELIGIBLE_OBSERVATION
        assert source.cost_role not in {
            CostRole.OBSERVED_LINE_ITEM_COST,
            CostRole.OBSERVED_PROJECT_COST,
        }


def test_county_permits_are_wave2_and_require_debiasing():
    permits = _by_id("county_building_permits")
    assert permits.ingestion_wave == IngestionWave.WAVE_2
    assert permits.source_type == SourceType.ADMINISTRATIVE_PERMIT_RECORD
    assert permits.cost_role in {
        CostRole.DECLARED_PROJECT_COST,
        CostRole.WEAK_OBSERVED_PROJECT_COST,
    }
    assert permits.training_eligibility == TrainingEligibility.ELIGIBLE_AFTER_DEBIASING
    assert permits.known_biases  # bias must be documented


def test_hud_cdbg_is_not_default_training_truth_without_population_bias_control():
    hud = _by_id("hud_cdbg_rehab")
    assert hud.ingestion_wave == IngestionWave.WAVE_3
    # Real observed project costs, but conservatively downgraded.
    assert hud.cost_role == CostRole.OBSERVED_PROJECT_COST
    assert hud.training_eligibility == TrainingEligibility.ELIGIBLE_AFTER_DEBIASING
    assert hud not in get_training_eligible_sources()
    assert hud in get_training_eligible_sources(include_after_debiasing=True)


def test_parcel_data_is_feature_only():
    parcel = _by_id("florida_statewide_parcels")
    assert parcel.source_type == SourceType.ADMINISTRATIVE_ASSESSMENT_RECORD
    assert parcel.cost_role == CostRole.PROPERTY_CONTEXT_FEATURE
    assert parcel.training_eligibility == TrainingEligibility.ELIGIBLE_FEATURE_ONLY


def test_bls_oews_is_labor_anchor_not_observed_cost():
    oews = _by_id("bls_oews_wages")
    assert oews.source_type == SourceType.STATISTICAL_BENCHMARK
    assert oews.cost_role == CostRole.LABOR_INPUT_PRICE
    assert oews.training_eligibility == TrainingEligibility.ELIGIBLE_FEATURE_ONLY


def test_bls_ppi_is_temporal_adjustment_not_observed_cost():
    ppi = _by_id("bls_ppi_materials")
    assert ppi.source_type == SourceType.STATISTICAL_INDEX
    assert ppi.cost_role == CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR
    assert ppi.training_eligibility == TrainingEligibility.ELIGIBLE_FEATURE_ONLY


def test_market_context_is_trim_only():
    market = get_sources_by_cost_role(CostRole.MARKET_CONTEXT_COVARIATE_TRIM)
    assert market  # at least one
    for source in market:
        assert source.source_type == SourceType.MARKET_CONTEXT_SERIES
        assert source.training_eligibility in {
            TrainingEligibility.ELIGIBLE_TRIM_ONLY,
            TrainingEligibility.NOT_TRAINING_ELIGIBLE,
        }
        assert source.tier == 5


def test_third_party_aggregators_are_not_training_truth():
    aggregators = [
        s
        for s in get_candidate_sources()
        if s.source_type == SourceType.THIRD_PARTY_AGGREGATOR
    ]
    assert aggregators
    for source in aggregators:
        assert source.cost_role == CostRole.CROSS_CHECK_ONLY
        assert source.training_eligibility == TrainingEligibility.NOT_TRAINING_ELIGIBLE
        assert source not in get_training_eligible_sources(include_after_debiasing=True)


def test_only_observed_sources_are_training_eligible_by_default():
    for source in get_training_eligible_sources():
        assert source.cost_role in {
            CostRole.OBSERVED_LINE_ITEM_COST,
            CostRole.OBSERVED_PROJECT_COST,
        }


def test_validate_source_catalog_detects_geography_promotion():
    # Mutating a market-context source above trim level must be rejected.
    from dataclasses import replace

    import realbooks_cost_model.external.source_catalog as catalog

    original = catalog._CANDIDATE_SOURCES
    tampered = []
    for source in original:
        if source.source_id == "census_fred_nahb_market":
            tampered.append(
                replace(
                    source,
                    cost_role=CostRole.OBSERVED_PROJECT_COST,
                    training_eligibility=TrainingEligibility.ELIGIBLE_OBSERVATION,
                )
            )
        else:
            tampered.append(source)
    catalog._CANDIDATE_SOURCES = tuple(tampered)
    try:
        with pytest.raises(ValueError):
            validate_source_catalog()
    finally:
        catalog._CANDIDATE_SOURCES = original

"""Provenance enum and guardrail tests (scope-first invariants)."""

import pytest

from realbooks_cost_model.external.source_provenance import (
    CostRole,
    IngestionWave,
    SourceType,
    TrainingEligibility,
    infer_training_eligibility,
    is_observed_cost_role,
    may_enter_feature_matrix,
    may_enter_training_targets,
    requires_bias_adjustment,
)


def test_required_enum_members_exist():
    for member in (
        "RECEIPT_TRANSACTION",
        "ADMINISTRATIVE_PERMIT_RECORD",
        "STATISTICAL_BENCHMARK",
        "STATISTICAL_INDEX",
        "TAXONOMY_SCHEMA_REFERENCE",
        "MARKET_CONTEXT_SERIES",
        "THIRD_PARTY_AGGREGATOR",
    ):
        assert hasattr(SourceType, member)
    for member in (
        "OBSERVED_LINE_ITEM_COST",
        "DECLARED_PROJECT_COST",
        "PROPERTY_CONTEXT_FEATURE",
        "LABOR_INPUT_PRICE",
        "MATERIAL_INPUT_PRICE",
        "TEMPORAL_PRICE_ADJUSTMENT_FACTOR",
        "BENCHMARK_PRIOR",
        "MARKET_CONTEXT_COVARIATE_TRIM",
        "NOT_COST_DATA",
    ):
        assert hasattr(CostRole, member)
    for member in ("WAVE_1", "WAVE_2", "WAVE_3", "DEFERRED", "REJECTED", "ALREADY_INTEGRATED"):
        assert hasattr(IngestionWave, member)
    for member in (
        "ELIGIBLE_OBSERVATION",
        "ELIGIBLE_AFTER_DEBIASING",
        "ELIGIBLE_FEATURE_ONLY",
        "ELIGIBLE_BENCHMARK_ONLY",
        "ELIGIBLE_TRIM_ONLY",
        "NOT_TRAINING_ELIGIBLE",
    ):
        assert hasattr(TrainingEligibility, member)


@pytest.mark.parametrize(
    "cost_role,expected",
    [
        (CostRole.OBSERVED_LINE_ITEM_COST, TrainingEligibility.ELIGIBLE_OBSERVATION),
        (CostRole.OBSERVED_PROJECT_COST, TrainingEligibility.ELIGIBLE_OBSERVATION),
        (CostRole.DECLARED_PROJECT_COST, TrainingEligibility.ELIGIBLE_AFTER_DEBIASING),
        (CostRole.WEAK_OBSERVED_PROJECT_COST, TrainingEligibility.ELIGIBLE_AFTER_DEBIASING),
        (CostRole.PROPERTY_CONTEXT_FEATURE, TrainingEligibility.ELIGIBLE_FEATURE_ONLY),
        (CostRole.LABOR_INPUT_PRICE, TrainingEligibility.ELIGIBLE_FEATURE_ONLY),
        (CostRole.MATERIAL_INPUT_PRICE, TrainingEligibility.ELIGIBLE_FEATURE_ONLY),
        (CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR, TrainingEligibility.ELIGIBLE_FEATURE_ONLY),
        (CostRole.DECOMPOSITION_TEMPLATE, TrainingEligibility.NOT_TRAINING_ELIGIBLE),
        (CostRole.TAXONOMY_REFERENCE, TrainingEligibility.NOT_TRAINING_ELIGIBLE),
        (CostRole.BENCHMARK_PRIOR, TrainingEligibility.ELIGIBLE_BENCHMARK_ONLY),
        (CostRole.MARKET_CONTEXT_COVARIATE_TRIM, TrainingEligibility.ELIGIBLE_TRIM_ONLY),
        (CostRole.CROSS_CHECK_ONLY, TrainingEligibility.NOT_TRAINING_ELIGIBLE),
        (CostRole.NOT_COST_DATA, TrainingEligibility.NOT_TRAINING_ELIGIBLE),
    ],
)
def test_infer_training_eligibility_is_conservative(cost_role, expected):
    assert infer_training_eligibility(cost_role) == expected


def test_is_observed_cost_role_only_for_real_observations():
    assert is_observed_cost_role(CostRole.OBSERVED_LINE_ITEM_COST)
    assert is_observed_cost_role(CostRole.OBSERVED_PROJECT_COST)
    assert not is_observed_cost_role(CostRole.DECLARED_PROJECT_COST)
    assert not is_observed_cost_role(CostRole.PROPERTY_CONTEXT_FEATURE)
    assert not is_observed_cost_role(CostRole.BENCHMARK_PRIOR)


def test_feature_matrix_admits_features_not_targets():
    assert may_enter_feature_matrix(CostRole.PROPERTY_CONTEXT_FEATURE)
    assert may_enter_feature_matrix(CostRole.LABOR_INPUT_PRICE)
    assert may_enter_feature_matrix(CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR)
    assert not may_enter_feature_matrix(CostRole.OBSERVED_LINE_ITEM_COST)
    assert not may_enter_feature_matrix(CostRole.TAXONOMY_REFERENCE)


def test_requires_bias_adjustment_for_declared_and_weak():
    assert requires_bias_adjustment(CostRole.DECLARED_PROJECT_COST)
    assert requires_bias_adjustment(CostRole.WEAK_OBSERVED_PROJECT_COST)
    assert not requires_bias_adjustment(CostRole.OBSERVED_LINE_ITEM_COST)
    assert not requires_bias_adjustment(CostRole.PROPERTY_CONTEXT_FEATURE)


def test_may_enter_training_targets_respects_bias_adjusted_flag():
    assert may_enter_training_targets(CostRole.OBSERVED_LINE_ITEM_COST)
    assert not may_enter_training_targets(CostRole.DECLARED_PROJECT_COST)
    assert may_enter_training_targets(CostRole.DECLARED_PROJECT_COST, bias_adjusted=True)
    # Non-target roles can never be promoted, bias-adjusted or not.
    assert not may_enter_training_targets(CostRole.PROPERTY_CONTEXT_FEATURE, bias_adjusted=True)
    assert not may_enter_training_targets(CostRole.LABOR_INPUT_PRICE, bias_adjusted=True)

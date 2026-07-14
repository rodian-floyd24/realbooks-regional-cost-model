"""End-to-end guardrails: ineligible roles can never become training targets."""

from dataclasses import replace

import pandas as pd
import pytest

import realbooks_cost_model.external.source_catalog as catalog
from realbooks_cost_model.external.source_catalog import (
    assert_promotion_recorded,
    assert_records_respect_catalog,
    promoted_source_ids,
)
from realbooks_cost_model.external.source_provenance import (
    CostRole,
    assert_no_ineligible_training_targets,
    may_enter_training_targets,
)
from realbooks_cost_model.external.wave2.permit_debiasing import BiasAdjustedPermitObservation
from realbooks_cost_model.external.wave3.population_bias import BiasControlledObservation
from realbooks_cost_model.pipelines.build_training_dataset import build_training_dataframe

INELIGIBLE_TARGET_ROLES = [
    CostRole.PROPERTY_CONTEXT_FEATURE,
    CostRole.LABOR_INPUT_PRICE,
    CostRole.MATERIAL_INPUT_PRICE,
    CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR,
    CostRole.DECOMPOSITION_TEMPLATE,
    CostRole.TAXONOMY_REFERENCE,
    CostRole.BENCHMARK_PRIOR,
    CostRole.MARKET_CONTEXT_COVARIATE_TRIM,
    CostRole.CROSS_CHECK_ONLY,
    CostRole.NOT_COST_DATA,
]


@pytest.mark.parametrize("role", INELIGIBLE_TARGET_ROLES)
def test_ineligible_cost_roles_cannot_enter_training_targets(role):
    with pytest.raises(ValueError):
        assert_no_ineligible_training_targets([{"cost_role": role, "amount": 1000.0}])


def test_parcel_oews_ppi_benchmark_market_rows_cannot_enter_target_y():
    # One concrete row per Wave 1 / benchmark / market source.
    contaminating_rows = [
        {"source_id": "florida_statewide_parcels", "cost_role": CostRole.PROPERTY_CONTEXT_FEATURE},
        {"source_id": "bls_oews_wages", "cost_role": CostRole.LABOR_INPUT_PRICE},
        {"source_id": "bls_ppi_materials", "cost_role": CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR},
        {"source_id": "cost_to_renovate_seed", "cost_role": CostRole.BENCHMARK_PRIOR},
        {"source_id": "census_fred_nahb_market", "cost_role": CostRole.MARKET_CONTEXT_COVARIATE_TRIM},
    ]
    for row in contaminating_rows:
        with pytest.raises(ValueError):
            assert_no_ineligible_training_targets([row])


def test_observed_receipt_rows_still_pass():
    rows = [
        {"cost_role": CostRole.OBSERVED_LINE_ITEM_COST, "amount": 1200.0},
        {"cost_role": CostRole.OBSERVED_PROJECT_COST, "amount": 25000.0},
    ]
    # Must not raise.
    assert_no_ineligible_training_targets(rows)


def test_declared_project_cost_requires_debiasing():
    declared = {"cost_role": CostRole.DECLARED_PROJECT_COST, "amount": 18000.0}
    with pytest.raises(ValueError):
        assert_no_ineligible_training_targets([declared])
    # With an explicit bias-adjustment flag it is permitted.
    assert_no_ineligible_training_targets([{**declared, "bias_adjusted": True}])


def test_records_missing_cost_role_are_rejected():
    with pytest.raises(ValueError):
        assert_no_ineligible_training_targets([{"amount": 1000.0}])


def test_training_pipeline_blocks_contaminating_provenance():
    raw_df = pd.DataFrame(
        [
            {
                "transaction_id": "parcel_1",
                "amount": 325000,
                "category": "Property",
                "state": "FL",
                "zip_code": "34232",
                "cost_role": CostRole.PROPERTY_CONTEXT_FEATURE.value,
            }
        ]
    )
    with pytest.raises(ValueError):
        build_training_dataframe(raw_df)


def test_bias_adjusted_records_still_require_promotion_decision():
    """Passing the bias-control adapter is necessary but not sufficient.

    A bias-adjusted permit and a bias-controlled HUD record clear the
    eligibility guard, yet must still be barred from production targets until a
    promotion/evaluation decision is recorded for their source.
    """
    permit = {
        "source_id": "county_building_permits",
        "cost_role": "weak_observed_project_cost",
        "bias_adjusted": True,
        "adjusted_cost": 20000.0,
    }
    hud = {
        "source_id": "hud_cdbg_rehab",
        "cost_role": "observed_project_cost",
        "bias_adjusted": True,
        "project_cost": 40000.0,
    }

    # Eligibility passes (correct role + bias-adjusted + catalog-allowed).
    assert_records_respect_catalog([permit, hud])

    # But nothing is promoted yet, so the production gate blocks them.
    assert promoted_source_ids() == frozenset()
    for record in (permit, hud):
        with pytest.raises(ValueError):
            assert_promotion_recorded([record])

    # Recording a promotion for one source opens the gate for that source only.
    original = catalog._CANDIDATE_SOURCES
    catalog._CANDIDATE_SOURCES = tuple(
        replace(s, promotion_recorded=True)
        if s.source_id == "county_building_permits"
        else s
        for s in original
    )
    try:
        assert_promotion_recorded([permit])  # now promoted
        with pytest.raises(ValueError):
            assert_promotion_recorded([hud])  # still not promoted
    finally:
        catalog._CANDIDATE_SOURCES = original


def test_bias_adjusted_is_the_exact_bias_control_payload_contract():
    """Guard the semantic flag without banning honest uses of "debiased" in prose."""
    permit = BiasAdjustedPermitObservation(
        adjusted_cost=12000.0,
        declared_valuation=10000.0,
        adjustment_factor=1.2,
        stratum="roofing",
        used_global_fallback=False,
    ).to_dict()
    hud = BiasControlledObservation(
        project_cost=20000.0,
        population_weight=0.8,
        stratum="moderate_rehab",
    ).to_dict()

    for payload in (permit, hud):
        assert payload["bias_adjusted"] is True
        assert "debiased" not in payload

    assert may_enter_training_targets(CostRole.DECLARED_PROJECT_COST, bias_adjusted=True)
    with pytest.raises(TypeError):
        may_enter_training_targets(CostRole.DECLARED_PROJECT_COST, debiased=True)


def test_training_pipeline_allows_plain_receipts():
    raw_df = pd.DataFrame(
        [
            {
                "transaction_id": "txn_1",
                "amount": 1200,
                "category": "Paint",
                "state": "FL",
                "zip_code": "34205",
                "subcategory": "Interior",
            }
        ]
    )
    training_df = build_training_dataframe(raw_df)
    assert list(training_df["transaction_id"]) == ["txn_1"]

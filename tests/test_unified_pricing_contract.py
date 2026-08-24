from __future__ import annotations

import json
from pathlib import Path

from realbooks_cost_model.training.unified_pricing import (
    CANONICAL_EVIDENCE_CONTRACT_VERSION,
    CREW_RATE_HIERARCHY_LEVELS,
    EVALUATION_ARTIFACT_VERSION,
    EVALUATION_POLICY_VERSION,
    EVIDENCE_USE_SOURCE_MASS,
    HIERARCHY_LEVELS,
    MODEL_ARTIFACT_VERSION,
    PARTITION_TARGET_KINDS,
    SPLIT_POLICY_VERSION,
    UNIFIED_MODEL_VERSION,
    WEIGHTING_POLICY_VERSION,
)
from realbooks_cost_model.pricing.unified_serving import (
    HEAD_SERVING_POLICY_VERSION,
    SERVING_RESPONSE_VERSION,
)
from realbooks_cost_model.pricing.release_governance import (
    FIT_SUPPORT_POLICY_VERSION,
    GOVERNANCE_POLICY_VERSION,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/training/unified_pricing_estimator.v1.json"
)
PUBLIC_V1_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/serving/public_pricing_calculator_bundle.v1.json"
)
PUBLIC_V2_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/serving/public_pricing_calculator_bundle.v2.json"
)


def _contract() -> dict[str, object]:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def test_unified_pricing_contract_versions_and_heads_match_implementation() -> None:
    contract = _contract()
    assert contract["input_contract_version"] == CANONICAL_EVIDENCE_CONTRACT_VERSION
    assert contract["model_version"] == UNIFIED_MODEL_VERSION
    assert contract["model_artifact_schema"] == MODEL_ARTIFACT_VERSION
    assert contract["evaluation_artifact_schema"] == EVALUATION_ARTIFACT_VERSION
    assert contract["governance_policy_version"] == GOVERNANCE_POLICY_VERSION
    assert contract["weighting"]["policy_version"] == WEIGHTING_POLICY_VERSION
    assert contract["split"]["policy_version"] == SPLIT_POLICY_VERSION
    assert contract["evaluation"]["policy_version"] == EVALUATION_POLICY_VERSION
    assert contract["heads"] == {
        partition: sorted(targets)
        for partition, targets in PARTITION_TARGET_KINDS.items()
    }


def test_unified_pricing_contract_pins_weighting_split_and_truth_controls() -> None:
    contract = _contract()
    assert contract["weighting"]["source_mass_factors"] == dict(
        EVIDENCE_USE_SOURCE_MASS
    )
    assert contract["weighting"]["row_clone_increases_mass"] is False
    assert contract["split"]["random_row_split_allowed"] is False
    assert contract["split"]["evaluation_rows_used_in_holdout_fit"] is False
    assert contract["fit_support"]["minimum_independent_leakage_groups"] == 2
    assert contract["fit_support"]["policy_version"] == FIT_SUPPORT_POLICY_VERSION
    assert contract["fit_support"]["evidence_family_count_is_support_gate"] is False
    assert "property_id" in contract["split"]["source_specific_semantics"]["k5"]
    assert "evidence-family overlap forbidden" in contract["split"][
        "source_specific_semantics"
    ]["insurance_2026_q2"]
    assert contract["evaluation"]["truth_use"] == "supervised_target only"
    assert contract["evaluation"]["prior_anchors_scored_as_truth"] is False
    assert contract["evaluation"]["calibration_targets_scored_as_outcomes"] is False
    assert contract["evaluation"]["relative_mae_comparison_required"] is True
    assert "per head" in contract["evaluation"]["promotion_policy"]
    assert "train-only" in contract["evaluation"]["required_internal_baseline"]


def test_every_hierarchy_fallback_preserves_unit_and_uses_governed_scope_keys() -> None:
    contract = _contract()
    prohibited = set(contract["prohibited_prediction_features"])
    implemented = {
        column for _, columns in CREW_RATE_HIERARCHY_LEVELS for column in columns
    }
    assert all("normalized_unit" in columns for _, columns in HIERARCHY_LEVELS)
    assert all(
        "normalized_unit" in columns for _, columns in CREW_RATE_HIERARCHY_LEVELS
    )
    assert "scope_id" not in implemented
    assert "category_normalized" not in implemented
    assert implemented.isdisjoint(prohibited)
    assert set(contract["prediction_features"]) == implemented
    assert "scope identity" in contract["governed_namespace_key_semantic"]
    assert contract["architecture"]["raw_scope_label_pooling"] is False
    assert contract["architecture"]["cross_partition_pooling"] is False
    crew = contract["head_specific_conditioning"]["crew_hourly_rate"]
    assert crew["highest_level"] == CREW_RATE_HIERARCHY_LEVELS[0][0]
    assert crew["fields"] == list(CREW_RATE_HIERARCHY_LEVELS[0][1])
    assert contract["head_specific_conditioning"]["all_other_heads"][
        "existing_hierarchy_unchanged"
    ] is True


def test_source_specific_financial_semantics_and_abstention_are_explicit() -> None:
    contract = _contract()
    firewalls = contract["source_firewalls"]
    assert "never direct unit-cost" in firewalls["k5"]
    assert "system_allowance_calibration only" in firewalls["realbooks"]
    assert "native-namespace prior only" in firewalls["faster_freedom"]
    assert contract["abstention"]["cross_unit_fallback_allowed"] is False
    assert contract["abstention"]["cross_partition_fallback_allowed"] is False
    assert contract["serving"]["request_optional"] == ["crew_code", "crew_trade"]
    assert "crew_conditioning" in contract["serving"]["lineage_requires"]


def test_public_v1_contract_is_preserved_and_v2_is_explicit() -> None:
    v1 = json.loads(PUBLIC_V1_CONTRACT_PATH.read_text(encoding="utf-8"))
    v2 = json.loads(PUBLIC_V2_CONTRACT_PATH.read_text(encoding="utf-8"))

    assert v1["properties"]["schema_version"]["const"] == (
        "public-pricing-calculator-bundle.v1"
    )
    assert "head_serving_policies" not in v1["required"]
    assert v2["properties"]["schema_version"]["const"] == (
        "public-pricing-calculator-bundle.v2"
    )
    assert "head_serving_policies" in v2["required"]
    assert "production_promotion_summary" in v2["required"]
    calculator_contract = v2["properties"]["calculator_contract"]
    if "$ref" in calculator_contract:
        assert calculator_contract["$ref"] == "#/$defs/calculatorContract"
        calculator_contract = v2["$defs"]["calculatorContract"]
    required = set(calculator_contract["required"])
    assert {
        "serving_response_version",
        "head_serving_policy_version",
        "calculator_output_version",
        "calculator_csv_export_version",
        "project_export_version",
    }.issubset(required)
    assert SERVING_RESPONSE_VERSION.endswith(".v2")
    assert HEAD_SERVING_POLICY_VERSION.endswith(".v2")
    public_model = v2["$defs"]["publicModel"]
    assert {
        "fit_support_policy",
        "training_governance_controls",
    } <= set(public_model["required"])

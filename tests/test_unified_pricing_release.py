from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/manifests/unified_pricing_release.v1.json"


def _payload() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_unified_release_is_clean_clone_verifiable() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/build_unified_pricing_release.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "without private inputs" in result.stdout


def test_unified_release_is_one_estimator_with_source_firewalls() -> None:
    payload = _payload()
    architecture = payload["architecture"]
    population = payload["population"]
    governance = payload["source_governance"]

    assert architecture["application_count"] == 1
    assert architecture["estimator_artifact_count"] == 1
    assert architecture["cross_partition_pooling"] is False
    assert architecture[
        "raw_source_metadata_unconstrained_prediction_allowed"
    ] is False
    assert architecture["governed_namespace_key_role"] == (
        "scope_identity_compatibility_firewall_and_fallback"
    )
    assert architecture["geography_is_prediction_feature"] is False
    assert architecture["state_adjustment_applied_after_model_lookup"] is True
    assert architecture["state_adjustment_accuracy_claim"] is False
    assert architecture["streamlit_calculator_version"] == (
        "unified-pricing-calculator.v5"
    )
    assert architecture["streamlit_served_partitions"] == [
        "base_unit_cost",
        "scope_job_cost",
    ]
    assert architecture["component_breakdown_is_non_additive"] is True
    assert architecture["component_breakdown_reconciles_to_all_in_base"] is True
    assert architecture["accuracy_claim"] is False
    assert architecture["production_database_writes_authorized"] is False
    assert architecture["streamlit_default_release_path"] == (
        "data/manifests/unified_pricing_release.v1.json"
    )
    assert architecture["streamlit_release_sha256_environment_variable"] == (
        "REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256"
    )
    assert architecture["streamlit_dispositions_path_environment_variable"] == (
        "REALBOOKS_UNIFIED_PRICING_DISPOSITIONS"
    )
    assert "artifacts.dispositions.sha256" in architecture[
        "streamlit_release_hash_binding"
    ]
    assert "state_adjustment.sha256" in architecture[
        "streamlit_release_hash_binding"
    ]
    state_adjustment = payload["state_adjustment"]
    assert state_adjustment["row_count"] == 50
    assert state_adjustment["baseline_state"] == "FL"
    assert state_adjustment["baseline_multiplier"] == "1.00000000"
    assert state_adjustment["validation_status"] == (
        "provisional_benchmark_adjustment"
    )
    assert state_adjustment["model_prediction_feature"] is False
    assert state_adjustment["eligible_for_training_truth"] is False

    assert population["source_record_count"] == 13_520
    assert population["evidence_record_count"] == 53_191
    assert population["estimator_eligible_count"] == 19_552
    assert population["source_record_counts"] == {
        "faster_freedom": 56,
        "insurance_2026_q2": 11_649,
        "k5": 1_202,
        "realbooks": 613,
    }
    assert population["estimator_eligible_counts_by_source"]["realbooks"] == 0
    assert governance["synthetic"]["admitted_count"] == 0
    assert governance["insurance_2026_q2"]["geography_precision"] == "unknown"
    assert governance["insurance_2026_q2"]["scope_mapping_family_count"] == 11_518
    assert governance["insurance_2026_q2"][
        "scope_mapping_approved_family_count"
    ] == 3
    assert governance["insurance_2026_q2"][
        "scope_mapping_human_reviewed_approved_family_count"
    ] == 0
    assert governance["insurance_2026_q2"][
        "scope_mapping_human_reviewed_decision_family_count"
    ] == 0
    assert governance["insurance_2026_q2"][
        "scope_mapping_rule_approved_family_count"
    ] == 3
    assert governance["insurance_2026_q2"][
        "scope_mapping_approvals_are_human_reviewed"
    ] is False
    assert governance["faster_freedom"]["cross_source_scope_bridge"] == (
        "partially_established"
    )
    assert governance["k5"]["direct_unit_cost_labels"] == 0
    assert governance["realbooks"]["production_point_in_time_verified"] is False
    split = payload["model"]["split"]
    assert split["leakage_group_overlap_count"] == 0
    assert split["weighting_family_is_split_key"] is False
    for audit in split["source_overlap_audit"].values():
        assert audit["leakage_group_partition_overlap_count"] == 0
    assert split["source_overlap_audit"]["insurance_2026_q2"][
        "weighting_family_partition_overlap_count"
    ] == 0
    assert split["source_overlap_audit"]["faster_freedom"][
        "weighting_family_partition_overlap_count"
    ] == 0


def test_unified_release_pins_private_artifacts_without_row_values() -> None:
    payload = _payload()
    assert payload["effective_at"] == "2026-08-19"
    assert "generated_at" not in payload
    assert payload["model"]["trained_head_count"] == 9
    assert payload["model"]["crew_rate_highest_hierarchy_level"] == (
        "crew_scope_action_unit_tier_material"
    )
    crew_features = set(
        payload["model"]["head_prediction_features"]["crew_hourly_rate"]
    )
    assert {"crew_code", "crew_trade"}.issubset(crew_features)
    for head, features in payload["model"]["head_prediction_features"].items():
        if head != "crew_hourly_rate":
            assert {"crew_code", "crew_trade"}.isdisjoint(features)
    assert payload["population"]["disposition_ledger"]["row_count"] == 53_191
    assert payload["population"]["disposition_ledger"][
        "admitted_row_count"
    ] == 19_552
    assert len(payload["population"]["disposition_ledger"]["logical_sha256"]) == 64
    input_paths = {entry["path"] for entry in payload["input_fingerprint"]}
    assert "scripts/build_unified_pricing_release.py" in input_paths
    assert "data/reference/florida_rebased_state_multipliers.v1.csv" in input_paths
    assert "src/realbooks_cost_model/pricing/regional_adjustment.py" in input_paths
    assert "src/realbooks_cost_model/pricing/insurance_scope_review.py" in input_paths
    assert len(payload["artifacts"]) == 6
    for artifact in payload["artifacts"].values():
        assert len(artifact["sha256"]) == 64
        assert artifact["tracked_in_git"] is False
        assert artifact["required_private_input"] is True
    assert payload["artifacts"]["canonical_evidence"][
        "contains_or_may_reproduce_private_row_values"
    ] is True
    assert payload["artifacts"]["model"][
        "contains_or_may_reproduce_private_row_values"
    ] is True
    assert payload["artifacts"]["model"]["privacy_classification"] == (
        "authorized_private_derived_model_may_reproduce_source_values"
    )

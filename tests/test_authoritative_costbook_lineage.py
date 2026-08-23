from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_authoritative_costbook_lineage_is_current() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/build_authoritative_costbook_lineage.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_authoritative_costbook_lineage_has_one_target_aware_candidate() -> None:
    payload = json.loads(
        (ROOT / "data/manifests/authoritative_costbook_version_lineage.v1.json").read_text(
            encoding="utf-8"
        )
    )
    candidate = payload["candidate_integration"]
    governance = payload["governance"]
    assert payload["serving_effect"] == (
        "internal_unified_candidate_not_production_promoted"
    )
    assert candidate["production_promotion_summary"] == {
        "status": "no_production_heads_promoted",
        "production_promoted_heads": [],
    }
    assert candidate["pricing_architecture_version"] == (
        "one-source-aware-table-estimator.v2"
    )
    assert candidate["canonical_source_record_count"] == 13_520
    assert candidate["canonical_evidence_record_count"] == 53_191
    assert candidate["training_dataset_version"] == "canonical-pricing-evidence.v1"
    assert candidate["model_version"] == "unified-source-aware-pricing-hierarchy.v2"
    assert candidate["insurance_job_scope_mapping_family_count"] == 11_518
    assert candidate["insurance_job_scope_approved_family_count"] == 3
    assert candidate[
        "insurance_job_scope_human_reviewed_approved_family_count"
    ] == 0
    assert candidate["insurance_scope_review_ledger_version"] == (
        "insurance-job-scope-review-decisions.v1"
    )
    assert candidate["realbooks_reviewed_item_sidecar_version"] == (
        "realbooks-item-scope-reviewed-sidecar.v1"
    )
    assert candidate["geographic_production_readiness_policy_version"] == (
        "geographic-production-readiness.v1"
    )
    assert governance["application_count"] == 1
    assert governance["estimator_artifact_count"] == 1
    assert governance["cross_partition_pooling"] is False
    assert governance["source_systems_are_competing_applications"] is False
    assert governance["costbook_role"] == "authoritative_costbook_training_truth"
    assert governance["costbook_observed_outcome"] is False
    assert governance["costbook_geography_precision"] == "unknown"
    assert governance["realbooks_typical_cost_role"] == "system_allowance"
    assert governance["realbooks_estimator_eligible_count"] == 0
    assert governance[
        "insurance_scope_mapping_human_reviewed_approved_family_count"
    ] == 0
    assert governance[
        "insurance_scope_mapping_human_reviewed_decision_family_count"
    ] == 0
    assert governance[
        "raw_source_metadata_unconstrained_prediction_allowed"
    ] is False
    assert governance["governed_namespace_key_role"] == (
        "scope_identity_compatibility_firewall_and_fallback"
    )
    assert governance["geography_prediction_feature"] is False
    assert governance["synthetic_default_eligible"] is False

    input_paths = {entry["path"] for entry in payload["input_fingerprint"]}
    assert "src/realbooks_cost_model/pricing/insurance_scope_review.py" in input_paths
    assert (
        "src/realbooks_cost_model/integration/realbooks_reviewed_sidecar.py"
        in input_paths
    )
    assert "scripts/compile_realbooks_reviewed_sidecar.py" in input_paths
    assert (
        "src/realbooks_cost_model/evaluation/geographic_production_readiness.py"
        in input_paths
    )

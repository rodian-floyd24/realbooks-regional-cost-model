from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from realbooks_cost_model.evaluation.geographic_production_readiness import (
    FAIL,
    MANUAL_REQUIRED,
    NOT_EVALUABLE,
    NOT_READY,
    PASS,
    READY_FOR_RECORDED_HUMAN_REVIEW,
    READINESS_POLICY_VERSION,
    ReadinessPaths,
    assess_geographic_production_readiness,
    render_json,
    render_markdown,
)


ROOT = Path(__file__).resolve().parents[1]


def _gates(assessment: dict) -> dict[str, dict]:
    return {gate["gate_id"]: gate for gate in assessment["gates"]}


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _fixture_paths(tmp_path: Path) -> ReadinessPaths:
    return ReadinessPaths(
        root=tmp_path,
        release_manifest=tmp_path / "release.json",
        prospective_report=tmp_path / "prospective.json",
        canonical_evidence=tmp_path / "canonical.csv",
        candidate_evaluation=tmp_path / "candidate.json",
        public_bundle_manifest=tmp_path / "public.manifest.json",
        serving_parity=tmp_path / "parity.json",
        rollback_plan=tmp_path / "rollback.json",
        human_decision=tmp_path / "human.json",
    )


def _valid_release() -> dict:
    partitions = [
        "base_unit_cost",
        "scope_job_cost",
        "labor_unit_cost",
        "material_unit_cost",
        "equipment_unit_cost",
    ]
    return {
        "schema_version": "unified-pricing-release-manifest.v2",
        "effective_at": "2026-08-19",
        "architecture": {
            "geography_is_prediction_feature": False,
            "accuracy_claim": False,
            "production_database_writes_authorized": False,
            "streamlit_served_partitions": partitions[:2],
            "component_breakdown_partitions": partitions[2:],
        },
        "population": {
            "source_record_count": 3,
            "source_record_counts": {"insurance_2026_q2": 1, "k5": 1, "realbooks": 1},
            "evidence_record_count": 5,
            "evidence_record_counts": {"insurance_2026_q2": 1, "k5": 3, "realbooks": 1},
            "disposition_counts": {"admitted": 5, "excluded": 0},
            "estimator_eligible_counts_by_source": {
                "insurance_2026_q2": 1,
                "k5": 3,
                "realbooks": 1,
            },
            "eligible_for_geographic_effect_counts_by_source": {
                "insurance_2026_q2": 0,
                "k5": 200,
                "realbooks": 0,
            },
        },
        "source_governance": {
            "insurance_2026_q2": {
                "scope_mapping_family_count": 3,
                "scope_mapping_approved_family_count": 3,
                "scope_mapping_human_reviewed_approved_family_count": 3,
                "scope_mapping_quarantined_family_count": 0,
            },
            "realbooks": {
                "role": "governed_actual",
                "production_point_in_time_verified": True,
            },
        },
        "artifacts": {
            "canonical_evidence": {
                "contains_or_may_reproduce_private_row_values": True,
                "tracked_in_git": False,
            },
            "model": {
                "contains_or_may_reproduce_private_row_values": True,
                "tracked_in_git": False,
            },
        },
        "model": {
            "head_results": {
                partition: {
                    "evaluation_status": "evaluated",
                    "evaluation_truth_rows": 25,
                    "mae_relative_improvement": 0.05,
                    "promotion_decision": {"decision": "internal_candidate"},
                }
                for partition in partitions
            }
        },
    }


def _valid_candidate(candidate_hash: str) -> dict:
    return {
        "schema_version": "geographic-candidate-evaluation.v1",
        "target_product_id": "unified_pricing_calculator",
        "candidate_id": "candidate.v1",
        "candidate_sha256": candidate_hash,
        "target_partitions": [
            "base_unit_cost",
            "scope_job_cost",
            "labor_unit_cost",
            "material_unit_cost",
            "equipment_unit_cost",
        ],
        "validation_status": "meets_statistical_criteria_pending_review",
        "protocol": {
            "random_row_primary": False,
            "splits_present": [
                "property_held_out",
                "future_time",
                "zip_held_out_diagnostic",
                "leave_one_metro_out",
                "leave_one_source_out",
            ],
            "n_splits": 100,
            "test_size": 0.2,
            "seed": 42,
            "min_support": 5,
            "credibility_k": 25,
            "bootstrap_resamples": 1000,
        },
        "statistical_bar": {
            "eval_observations": 25,
            "average_training_support": 25,
            "mae_improvement_pct": 5,
            "pct_splits_improved": 70,
            "bootstrap_95_ci_low": 0.01,
        },
        "hard_split_results": {
            "property_held_out": {
                "mae_improvement_pct": 0.1,
                "tail_risk_regression": False,
                "calibration_regression": False,
            },
            "future_time": {
                "mae_improvement_pct": 0.1,
                "tail_risk_regression": False,
                "calibration_regression": False,
            },
        },
        "feature_governance": {
            "request_time_features_only": True,
            "fold_safe_construction": True,
            "historical_as_of": True,
            "source_missingness_reported": True,
            "source_window_sensitivity_reported": True,
            "revision_vintage_sensitivity_reported": True,
        },
    }


def _write_valid_canonical(
    path: Path,
    *,
    metros: tuple[tuple[str, str], ...] = (
        ("Metro A, FL", "FL"),
        ("Metro B, FL", "FL"),
    ),
) -> None:
    fields = [
        "evidence_record_id",
        "source_record_id",
        "source_system",
        "compatibility_partition",
        "metro_area",
        "state",
        "eligible_for_geographic_effect",
        "estimator_eligible",
        "compatibility_status",
    ]
    partitions = [
        "base_unit_cost",
        "scope_job_cost",
        "labor_unit_cost",
        "material_unit_cost",
        "equipment_unit_cost",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for partition in partitions:
            for metro, state in metros:
                for index in range(100):
                    writer.writerow(
                        {
                            "evidence_record_id": f"{partition}-{metro}-{index}",
                            "source_record_id": f"{metro}-{index}",
                            "source_system": "k5",
                            "compatibility_partition": partition,
                            "metro_area": metro,
                            "state": state,
                            "eligible_for_geographic_effect": "true",
                            "estimator_eligible": "true",
                            "compatibility_status": "compatible",
                        }
                    )


def _write_all_machine_inputs(paths: ReadinessPaths) -> None:
    candidate_hash = "a" * 64
    _write_json(paths.release_manifest, _valid_release())
    release_hash = __import__("hashlib").sha256(paths.release_manifest.read_bytes()).hexdigest()
    _write_json(
        paths.prospective_report,
        {
            "target_product_id": "unified_pricing_calculator",
            "candidate_sha256": candidate_hash,
            "eligible_completed_outcomes": 100,
            "unique_properties": 20,
            "observation_days": 90,
            "review_gates": {
                "preliminary_prospective_review": {
                    "independently_reviewable_tiers": ["supported"]
                }
            },
        },
    )
    _write_json(paths.candidate_evaluation, _valid_candidate(candidate_hash))
    _write_valid_canonical(paths.canonical_evidence)
    _write_json(
        paths.public_bundle_manifest,
        {
            "bundle": {
                "contains_private_row_records": False,
                "source_release_manifest_sha256": release_hash,
            },
            "publication": {"public_distribution_authorized": True},
            "excluded_private_artifacts": [
                "canonical_row_evidence",
                "row_disposition_ledger",
                "production_identifiers",
                "addresses_and_property_identity",
                "vendor_identity",
                "credentials",
            ],
        },
    )
    _write_json(
        paths.serving_parity,
        {
            "schema_version": "geographic-serving-parity.v1",
            "candidate_sha256": candidate_hash,
            "source_release_sha256": release_hash,
            "passed": True,
            "request_count": 10,
            "mismatch_count": 0,
            "max_abs_difference": 0.01,
            "partitions_covered": [
                "base_unit_cost",
                "scope_job_cost",
                "labor_unit_cost",
                "material_unit_cost",
                "equipment_unit_cost",
            ],
            "distinct_metro_count": 2,
            "fallback_levels_covered": ["scope", "category"],
        },
    )
    _write_json(
        paths.rollback_plan,
        {
            "schema_version": "geographic-pricing-rollback.v1",
            "candidate_sha256": candidate_hash,
            "fallback_release_sha256": release_hash,
            "rollback_target_verified": True,
            "kill_switch_tested": True,
            "rollback_dry_run_passed": True,
            "assessment_mutates_release": False,
        },
    )


def test_current_tracked_aggregate_is_not_ready_with_concrete_blockers() -> None:
    release = json.loads(
        ReadinessPaths.from_root(ROOT).release_manifest.read_text(encoding="utf-8")
    )
    assessment = assess_geographic_production_readiness(
        ReadinessPaths.from_root(ROOT), include_local=False
    )
    gates = _gates(assessment)
    insurance = release["source_governance"]["insurance_2026_q2"]
    product_roles = {
        "all_in_unit_cost_predictive",
        "job_scope_planning_prior",
    }
    product_partitions = [
        partition
        for partition, policy in release["head_serving_policies"].items()
        if policy["head_role"] in product_roles
    ]
    expected_non_ready = sorted(
        partition
        for partition in (
            product_partitions
            + release["architecture"]["component_breakdown_partitions"]
        )
        if (
            release["model"]["head_results"][partition]["evaluation_status"]
            != "evaluated"
            or release["model"]["head_results"][partition][
                "evaluation_truth_rows"
            ]
            < 25
            or (
                release["model"]["head_results"][partition][
                    "mae_relative_improvement"
                ]
                or 0.0
            )
            < 0.05
            or release["model"]["head_results"][partition]["promotion_decision"][
                "decision"
            ]
            != "internal_candidate"
        )
    )

    assert assessment["status"] == NOT_READY
    assert not assessment["automatic_promotion"]
    assert not assessment["production_promotion_authorized"]
    assert not assessment["release_mutated_by_assessment"]
    assert gates["scope_mapping_approvals"]["current"][
        "approved_family_count"
    ] == insurance["scope_mapping_approved_family_count"]
    assert gates["scope_mapping_approvals"]["current"][
        "item_family_count"
    ] == insurance["scope_mapping_family_count"]
    assert gates["realbooks_admission"]["current"]["estimator_admitted_rows"] == 0
    assert gates["prospective_outcomes"]["current"]["eligible_finalized_outcomes"] == 0
    assert gates["target_compatible_multi_metro_support"]["status"] == NOT_EVALUABLE
    assert gates["calculator_head_evaluation"]["current"][
        "non_ready_heads"
    ] == expected_non_ready
    assert gates["recorded_human_decision"]["status"] == MANUAL_REQUIRED
    assert not assessment["legacy_zone_policy"]["accepted_as_authoritative_for_release"]


def test_missing_local_and_prospective_inputs_are_blockers_not_exceptions(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_json(paths.release_manifest, _valid_release())

    assessment = assess_geographic_production_readiness(paths, include_local=True)
    gates = _gates(assessment)

    assert assessment["status"] == NOT_READY
    assert gates["prospective_outcomes"]["status"] == NOT_EVALUABLE
    assert gates["target_compatible_multi_metro_support"]["status"] == NOT_EVALUABLE
    assert gates["privacy_and_public_bundle_boundary"]["status"] == NOT_EVALUABLE


def test_all_machine_gates_only_reach_recorded_human_review(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_all_machine_inputs(paths)

    assessment = assess_geographic_production_readiness(paths, include_local=True)
    gates = _gates(assessment)

    assert assessment["status"] == READY_FOR_RECORDED_HUMAN_REVIEW
    assert assessment["machine_gates_pass"]
    assert gates["target_compatible_multi_metro_support"]["status"] == PASS
    assert gates["geographic_candidate_evaluation"]["status"] == PASS
    assert gates["offline_to_serving_parity"]["status"] == PASS
    assert gates["recorded_human_decision"]["status"] == MANUAL_REQUIRED
    assert not assessment["automatic_promotion"]
    assert not assessment["production_promotion_authorized"]
    assert not assessment["legacy_zone_policy"]["accepted_as_authoritative_for_release"]


def test_non_florida_metros_count_toward_binding_support_gate(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_all_machine_inputs(paths)
    _write_valid_canonical(
        paths.canonical_evidence,
        metros=(
            ("Boston-Cambridge-Newton, MA-NH", "MA"),
            ("Providence-Warwick, RI-MA", "RI"),
        ),
    )

    assessment = assess_geographic_production_readiness(paths, include_local=True)
    metro_gate = _gates(assessment)["target_compatible_multi_metro_support"]

    assert metro_gate["status"] == PASS
    assert metro_gate["current"]["compatible_metro_counts_by_partition"][
        "base_unit_cost"
    ] == {
        "Boston-Cambridge-Newton, MA-NH": 100,
        "Providence-Warwick, RI-MA": 100,
    }


def test_explicit_production_mapping_cohort_ignores_unrelated_quarantine(
    tmp_path: Path,
) -> None:
    paths = _fixture_paths(tmp_path)
    release = _valid_release()
    insurance = release["source_governance"]["insurance_2026_q2"]
    insurance.update(
        {
            "scope_mapping_family_count": 100,
            "scope_mapping_approved_family_count": 3,
            "scope_mapping_quarantined_family_count": 97,
            "production_scope_mapping_cohort": {
                "cohort_id": "served-scopes.v1",
                "family_count": 10,
                "human_reviewed_approved_family_count": 10,
                "quarantined_family_count": 0,
            },
        }
    )
    _write_json(paths.release_manifest, release)

    assessment = assess_geographic_production_readiness(paths)
    mapping_gate = _gates(assessment)["scope_mapping_approvals"]

    assert mapping_gate["status"] == PASS
    assert mapping_gate["current"]["gate_denominator"] == 10
    assert mapping_gate["current"]["gate_quarantined_family_count"] == 0
    assert mapping_gate["current"]["quarantined_family_count"] == 97
    assert mapping_gate["current"]["production_cohort_id"] == "served-scopes.v1"


def test_generic_mapping_approval_count_is_not_treated_as_human_review(
    tmp_path: Path,
) -> None:
    paths = _fixture_paths(tmp_path)
    release = _valid_release()
    insurance = release["source_governance"]["insurance_2026_q2"]
    insurance.pop("scope_mapping_human_reviewed_approved_family_count")
    assert insurance["scope_mapping_approved_family_count"] == insurance[
        "scope_mapping_family_count"
    ]
    _write_json(paths.release_manifest, release)

    mapping_gate = _gates(assess_geographic_production_readiness(paths))[
        "scope_mapping_approvals"
    ]

    assert mapping_gate["status"] == FAIL
    assert mapping_gate["current"]["approved_family_count"] == 3
    assert mapping_gate["current"]["gate_numerator"] is None
    assert mapping_gate["current"]["human_review_basis"] == "human_review_not_explicit"


def test_explicit_mapping_cohort_fails_closed_without_cohort_quarantine_count(
    tmp_path: Path,
) -> None:
    paths = _fixture_paths(tmp_path)
    release = _valid_release()
    release["source_governance"]["insurance_2026_q2"][
        "production_scope_mapping_cohort"
    ] = {
        "cohort_id": "served-scopes.v1",
        "family_count": 10,
        "approved_family_count": 10,
        "human_reviewed_approved_family_count": 10,
    }
    _write_json(paths.release_manifest, release)

    mapping_gate = _gates(assess_geographic_production_readiness(paths))[
        "scope_mapping_approvals"
    ]

    assert mapping_gate["status"] == FAIL
    assert mapping_gate["current"]["gate_quarantined_family_count"] is None


def test_legacy_canonical_literal_never_overrides_failed_unified_gate(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_all_machine_inputs(paths)
    release = json.loads(paths.release_manifest.read_text())
    release["source_governance"]["insurance_2026_q2"][
        "scope_mapping_approved_family_count"
    ] = 2
    _write_json(paths.release_manifest, release)

    assessment = assess_geographic_production_readiness(paths, include_local=True)

    assert assessment["status"] == NOT_READY
    assert not assessment["legacy_zone_policy"]["canonical_validated_literal_is_sufficient"]
    assert not assessment["legacy_zone_policy"]["accepted_as_authoritative_for_release"]


def test_binding_statistical_threshold_is_not_weakened(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_all_machine_inputs(paths)
    candidate = json.loads(paths.candidate_evaluation.read_text())
    candidate["statistical_bar"]["mae_improvement_pct"] = 4.99
    _write_json(paths.candidate_evaluation, candidate)

    assessment = assess_geographic_production_readiness(paths, include_local=True)
    candidate_gate = _gates(assessment)["geographic_candidate_evaluation"]

    assert assessment["status"] == NOT_READY
    assert candidate_gate["status"] == FAIL
    assert "minimum_mae_lift" in candidate_gate["current"]["failed_checks"]


def test_recorded_review_still_cannot_authorize_or_mutate_release(tmp_path: Path) -> None:
    paths = _fixture_paths(tmp_path)
    _write_all_machine_inputs(paths)
    release_hash = __import__("hashlib").sha256(
        paths.release_manifest.read_bytes()
    ).hexdigest()
    _write_json(
        paths.human_decision,
        {
            "schema_version": "geographic-pricing-promotion-decision.v1",
            "readiness_policy_version": READINESS_POLICY_VERSION,
            "candidate_sha256": "a" * 64,
            "fallback_release_sha256": release_hash,
            "decision": "approved_for_release_review",
            "approver": "reviewer",
            "recorded_at": "2026-08-19",
            "production_database_writes_authorized": False,
        },
    )

    assessment = assess_geographic_production_readiness(paths, include_local=True)

    assert assessment["status"] == READY_FOR_RECORDED_HUMAN_REVIEW
    assert _gates(assessment)["recorded_human_decision"]["status"] == PASS
    assert assessment["legacy_zone_policy"]["unified_machine_and_human_gates_pass"]
    assert assessment["legacy_zone_policy"]["eligible_for_diagnostic_human_review"]
    assert not assessment["legacy_zone_policy"]["accepted_as_authoritative_for_release"]
    assert not assessment["automatic_promotion"]
    assert not assessment["production_promotion_authorized"]
    assert not assessment["release_mutated_by_assessment"]


def test_rendering_is_deterministic_and_contains_no_generation_timestamp() -> None:
    assessment = assess_geographic_production_readiness(
        ReadinessPaths.from_root(ROOT), include_local=False
    )

    assert render_json(assessment) == render_json(assessment)
    assert render_markdown(assessment) == render_markdown(assessment)
    assert "generated_at" not in render_json(assessment)
    assert "Production promotion authorized: **False**" in render_markdown(assessment)


def test_cli_is_read_only_and_returns_not_ready() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/assess_geographic_production_readiness.py",
            "--format",
            "json",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    payload = json.loads(result.stdout)
    assert result.returncode == 1
    assert payload["status"] == NOT_READY
    assert payload["release_mutated_by_assessment"] is False


@pytest.mark.skipif(
    not (ROOT / "artifacts/public/unified_pricing_calculator_bundle.v1.manifest.json").is_file(),
    reason="authorized local public bundle manifest is absent",
)
def test_stale_v1_public_bundle_does_not_satisfy_v2_publication_gate(
    tmp_path: Path,
) -> None:
    defaults = ReadinessPaths.from_root(ROOT)
    paths = ReadinessPaths(
        root=ROOT,
        release_manifest=defaults.release_manifest,
        prospective_report=defaults.prospective_report,
        canonical_evidence=tmp_path / "deliberately-missing-canonical.csv",
        candidate_evaluation=defaults.candidate_evaluation,
        public_bundle_manifest=defaults.public_bundle_manifest,
        serving_parity=defaults.serving_parity,
        rollback_plan=defaults.rollback_plan,
        human_decision=defaults.human_decision,
    )

    privacy_gate = _gates(
        assess_geographic_production_readiness(paths, include_local=True)
    )["privacy_and_public_bundle_boundary"]

    assert privacy_gate["status"] == NOT_EVALUABLE
    assert privacy_gate["current"]["public_bundle_manifest_status"] == "missing"
    assert all(privacy_gate["current"]["private_boundary_checks"].values())
    assert privacy_gate["blocker_code"] == "public_bundle_manifest_unavailable"

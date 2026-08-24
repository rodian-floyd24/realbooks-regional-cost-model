"""Artifact and local reviewer-interface checks for scope governance v2."""

from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

from realbooks_cost_model.pricing.presentation_taxonomy import (
    load_presentation_taxonomy,
)
from realbooks_cost_model.pricing.scope_governance_v2 import (
    ScopeDisposition,
    finalize_scope_decision,
    load_quorum_policy,
    validate_scope_governance_contract,
)


REPO = Path(__file__).resolve().parents[1]
REPORT_SCRIPT = REPO / "scripts/build_scope_mapping_governance_v2_report.py"
REVIEW_SCRIPT = REPO / "scripts/review_insurance_scope_family.py"


def _load_script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


REPORT_BUILDER = _load_script("scope_mapping_report_test", REPORT_SCRIPT)
REVIEWER = _load_script("scope_family_reviewer_test", REVIEW_SCRIPT)


def _mapping_row() -> dict[str, object]:
    target = "flooring__laminate"
    return {
        "crosswalk_version": "insurance-job-scope-crosswalk.v1",
        "source_system": "insurance_2026_q2",
        "source_costbook_version": "insurance-2026-q2.v1",
        "source_category_key": "category_family_001",
        "duplicate_family_id": "family_001",
        "category_normalized": "Laminate flooring",
        "description_normalized": "Install laminate flooring",
        "controlled_unit": "square_foot",
        "work_action": "installation",
        "source_row_count": "1",
        "source_record_ids_sha256": "a" * 64,
        "target_scope_catalog_version": "faster-freedom-scope-catalog.v2",
        "target_scope_id": target,
        "candidate_scope_ids_json": json.dumps([target]),
        "candidate_rule_id": "candidate_flooring",
        "candidate_rule_kind": "token_overlap",
        "candidate_count": "1",
        "candidate_score": "0.9",
        "bridge_kind": "candidate_exact_grain",
        "unit_bridge_status": "exact",
        "action_bridge_status": "compatible",
        "mapping_status": "quarantined",
        "review_reason_codes_json": json.dumps(["human_signoff_required"]),
        "effective_from": "2026-08-19",
        "effective_to": "",
        "source_workbook_sha256": "b" * 64,
        "source_adapter_sha256": "c" * 64,
        "target_catalog_sha256": "d" * 64,
    }


def test_governance_reference_artifacts_are_closed_and_machine_readable() -> None:
    contract = validate_scope_governance_contract()
    taxonomy = load_presentation_taxonomy()
    quorum = load_quorum_policy()

    assert set(contract["allowed_dispositions"]) == {
        item.value for item in ScopeDisposition
    }
    assert contract["automatic_rebuild_allowed"] is False
    assert contract["automatic_production_promotion_allowed"] is False
    assert contract["relationship_semantics"] == {
        "component_of_is_pricing_permission": False,
        "assembly_candidate_is_pricing_permission": False,
        "relationship_implies_unit_conversion": False,
        "relationship_implies_all_in_sum": False,
    }
    assert taxonomy.pricing_semantics_mutable is False
    assert set(quorum.uses) == {
        "display_only",
        "planning_prior",
        "internal_candidate",
        "production_promotion_review",
    }
    assert all(
        threshold.automatic_approval is False
        for threshold in quorum.uses.values()
    )


def test_local_reviewer_presents_one_family_and_only_prints_an_unfinalized_template(
    tmp_path: Path,
) -> None:
    mapping_path = tmp_path / "mapping.csv"
    source_path = tmp_path / "source.csv"
    candidate_path = tmp_path / "candidate.csv"
    target_catalog_path = tmp_path / "target_catalog.csv"
    decision_ledger_path = tmp_path / "decisions.jsonl"
    source = pd.DataFrame(
        [
            {
                "duplicate_family_id": "family_001",
                "source_record_id": "record_family_001",
                "category_normalized": "Laminate flooring",
                "description_normalized": "Install laminate flooring",
                "controlled_unit": "square_foot",
                "work_action": "installation",
                "costbook_version": "insurance-2026-q2.v1",
                "source_artifact_sha256": "b" * 64,
                "effective_period": "2026-Q2",
                "material_cost_per_unit": "4.0",
                "labor_cost_per_unit": "6.0",
            }
        ]
    )
    source.to_csv(source_path, index=False)
    target_catalog_path.write_text("scope_id\nflooring__laminate\n", encoding="utf-8")
    mapping_row = _mapping_row()
    mapping_row["source_record_ids_sha256"] = hashlib.sha256(
        json.dumps(
            ["record_family_001"], separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    mapping_row["source_adapter_sha256"] = hashlib.sha256(
        source_path.read_bytes()
    ).hexdigest()
    mapping_row["target_catalog_sha256"] = hashlib.sha256(
        target_catalog_path.read_bytes()
    ).hexdigest()
    pd.DataFrame([mapping_row]).to_csv(mapping_path, index=False)
    pd.DataFrame(
        [
            {
                "duplicate_family_id": "family_001",
                "candidate_mapping_version": "candidate.v1",
                "substantive_disposition": "needs_source_clarification",
                "human_signoff_required": "true",
            }
        ]
    ).to_csv(candidate_path, index=False)
    mapping_before = mapping_path.read_bytes()
    source_before = source_path.read_bytes()
    candidate_before = candidate_path.read_bytes()

    payload = REVIEWER.build_review_payload(
        family="family_001",
        mapping_path=mapping_path,
        source_path=source_path,
        candidate_mapping_path=candidate_path,
        target_catalog_path=target_catalog_path,
        decision_ledger_path=decision_ledger_path,
    )
    template = REVIEWER.decision_template(payload)

    assert payload["mode"] == "read_only_local_non_production"
    assert payload["allowed_dispositions"] == sorted(
        item.value for item in ScopeDisposition
    )
    family = payload["family"]
    assert family["source_family_key"] == "family_001"
    assert family["component_kind"] == "mixed_components"
    assert family["source_effective_from"] == "2026-04-01"
    assert family["effective_from"] == "2026-08-19"
    assert family["normalization_eligibility"] == (
        "insurance_q2_2026_documented_reference_only"
    )
    assert template["decision_id"] == ""
    assert template["reviewer_id"] == ""
    assert template["decision_sha256"] == "generated_only_after_complete_validation"
    assert all(
        value is False
        for key, value in template["compatibility"].items()
        if key.endswith("_compatible")
    )
    assert mapping_path.read_bytes() == mapping_before
    assert source_path.read_bytes() == source_before
    assert candidate_path.read_bytes() == candidate_before

    decision = finalize_scope_decision(
        {
            **template,
            "decision_id": "decision_001",
            "disposition": "reject",
            "target_scope_id": None,
            "reviewer_id": "reviewer_private_001",
            "reviewed_at": "2026-08-24T12:00:00Z",
            "rationale": "Reviewed and rejected exact source semantics.",
            "reason_codes": ["manual_semantic_review_complete"],
        }
    )
    decision_ledger_path.write_text(
        decision.model_dump_json() + "\n", encoding="utf-8"
    )
    with_prior = REVIEWER.build_review_payload(
        family="family_001",
        mapping_path=mapping_path,
        source_path=source_path,
        candidate_mapping_path=candidate_path,
        target_catalog_path=target_catalog_path,
        decision_ledger_path=decision_ledger_path,
    )
    assert with_prior["family"]["prior_decision_ids"] == ["decision_001"]
    assert with_prior["family"]["queue_record_sha256"] == family[
        "queue_record_sha256"
    ]


def test_local_reviewer_rejects_unseen_or_duplicate_family(tmp_path: Path) -> None:
    mapping_path = tmp_path / "mapping.csv"
    row = _mapping_row()
    pd.DataFrame([row, row]).to_csv(mapping_path, index=False)
    with pytest.raises(SystemExit, match="exactly once"):
        REVIEWER.build_review_payload(
            family="family_001",
            mapping_path=mapping_path,
            source_path=tmp_path / "missing-source.csv",
            candidate_mapping_path=tmp_path / "missing-candidate.csv",
        )
    with pytest.raises(SystemExit, match="exactly once"):
        REVIEWER.build_review_payload(
            family="family_999",
            mapping_path=mapping_path,
            source_path=tmp_path / "missing-source.csv",
            candidate_mapping_path=tmp_path / "missing-candidate.csv",
        )


def test_current_aggregate_report_is_deterministic_and_privacy_safe() -> None:
    if not REPORT_BUILDER.MAPPING.is_file():
        pytest.skip("authorized local aggregate mapping is not in this checkout")
    expected_json, expected_markdown = REPORT_BUILDER.render_artifacts()
    expected_state = REPORT_BUILDER.governance_state_bytes()

    assert (REPO / REPORT_BUILDER.OUTPUT_JSON).read_bytes() == expected_json
    assert (REPO / REPORT_BUILDER.OUTPUT_MARKDOWN).read_bytes() == expected_markdown
    assert (REPO / REPORT_BUILDER.GOVERNANCE_STATE).read_bytes() == expected_state
    assert b"decision_id" not in expected_state
    assert b"reviewer_id" not in expected_state
    payload = json.loads(expected_json)
    progress = payload["progress"]
    assert progress == {
        "action_compatibility_blockers": 9625,
        "active_human_deferred": 0,
        "active_human_rejected": 0,
        "distinct_candidate_target_scopes": 44,
        "expired_final_v2_decisions": 0,
        "future_final_v2_decisions": 0,
        "grain_relationship_blockers": 3571,
        "historical_rule_approved_exact": 3,
        "human_reviewed_approved_exact": 0,
        "human_reviewed_decisions": 0,
        "pending_human_signoff": 110,
        "production_priority_scopes_changed": 0,
        "proposed_assembly_candidates": 8,
        "proposed_component_relationships": 1,
        "proposed_deferred": 1,
        "proposed_rejected": 100,
        "source_family_count": 11518,
        "source_row_count": 11649,
        "quarantined_families": 11515,
        "stale_hash_final_v2_decisions": 0,
        "unit_compatibility_blockers": 10581,
        "unreviewed_families": 11405,
    }
    state = payload["state_separation"]
    assert state["scope_decision_set_changed"] is False
    assert state["calculator_presentation_configuration_changed"] is True
    assert state["release_manifest_refingerprinted_for_display_configuration"] is True
    assert state["production_model_or_head_promotion_changed"] is False
    assert state["production_pricing_semantics_changed"] is False
    assert payload["priority_scope_effects"] == {
        "active_decision_affected_scope_count": 0,
        "active_decision_affected_scope_ids": [],
        "reason": "no_final_v2_decision_set_exists",
    }
    assert payload["privacy"] == {
        "aggregate_only": True,
        "contains_source_family_labels": False,
        "contains_private_rows": False,
        "contains_reviewer_identifiers": False,
        "contains_local_absolute_paths": False,
    }
    text = expected_json.decode("utf-8")
    assert "/Users/" not in text
    assert "reviewer_private" not in text
    assert "property_id" not in text

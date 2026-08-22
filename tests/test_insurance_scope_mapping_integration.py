from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.pricing.canonical_evidence import (
    CanonicalEvidenceError,
    adapt_insurance_evidence,
    validate_canonical_pricing_evidence,
)


def _insurance(family: str = "family-1") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "source_record_id": "insurance:1",
                "source_role": "authoritative_costbook_training_truth",
                "currency": "USD",
                "category_normalized": "install soffit",
                "description_normalized": "plywood",
                "normalized_unit": "square_foot",
                "controlled_unit": "square_foot",
                "work_action": "installation",
                "training_eligible": True,
                "row_disposition": "training",
                "normalized_unit_cost": "12.50",
                "duplicate_family_id": family,
                "costbook_version": "insurance-2026-q2.v1",
                "scope_id": "siding_exterior",
                "taxonomy_mapping_status": "auto_approved",
                "taxonomy_mapping_method": "controlled_rule.v1",
                "source_artifact_sha256": "b" * 64,
            }
        ]
    )


def _mapping(
    *,
    status: str = "approved",
    family: str = "family-1",
    human_reviewed: bool = False,
    candidate_count: str = "1",
) -> pd.DataFrame:
    approved = status == "approved"
    return pd.DataFrame(
        [
            {
                "crosswalk_version": "insurance-job-scope-crosswalk.v1",
                "authorization_reference": (
                    "review_decision:insurance-review-0001"
                    if human_reviewed
                    else "user_request:2026-08-19"
                ),
                "source_system": "insurance_2026_q2",
                "source_costbook_version": "insurance-2026-q2.v1",
                "source_item_family_id": family,
                "category_normalized": "install soffit",
                "description_normalized": "plywood",
                "controlled_unit": "square_foot",
                "work_action": "installation",
                "target_scope_namespace": "faster_freedom",
                "target_scope_catalog_version": "faster-freedom-scope-catalog.v2",
                "target_scope_id": "exterior__soffits",
                "target_canonical_scope_key": (
                    "faster_freedom:faster-freedom-scope-catalog.v2:"
                    "exterior__soffits"
                ),
                "target_normalized_unit": "square_foot",
                "candidate_count": candidate_count,
                "bridge_kind": (
                    "direct_unit" if status == "approved" else "unit_review_required"
                ),
                "unit_bridge_status": (
                    "exact" if status == "approved" else "incompatible"
                ),
                "unit_conversion_factor": "1" if status == "approved" else "",
                "action_bridge_status": (
                    "compatible" if status == "approved" else "incompatible"
                ),
                "mapping_status": status,
                "mapping_confidence": "1.0000" if approved else "",
                "mapping_method": (
                    "human_semantic_identity_review.v1"
                    if human_reviewed
                    else "explicit_semantic_direct_rule.v1"
                ),
                "manual_review_required": "false" if status == "approved" else "true",
                "review_reason_codes_json": (
                    '["human_review_approved"]' if human_reviewed else "[]"
                ),
                "reviewed_by": (
                    "reviewer:raymond"
                    if human_reviewed
                    else (
                        "automation:insurance-job-scope-crosswalk.v1"
                        if approved
                        else ""
                    )
                ),
                "reviewed_at": "2026-08-19T10:30:00-04:00" if approved else "",
                "source_adapter_sha256": "a" * 64,
                "target_catalog_sha256": "c" * 64,
            }
        ]
    )


def _compiled_mapping(relationship_kind: str) -> pd.DataFrame:
    mapping = _mapping(status="quarantined")
    status_by_kind = {
        "component_relationship": "quarantined_component",
        "assembly_candidate": "quarantined_assembly",
    }
    mapping["candidate_mapping_version"] = (
        "insurance-job-scope-candidate-mapping.v1"
    )
    mapping["decision_compiler_version"] = (
        "insurance-job-scope-decision-compiler.v1"
    )
    mapping["decision_file_sha256"] = "d" * 64
    mapping["decision_queue_sha256"] = "e" * 64
    mapping["substantive_disposition"] = {
        "component_relationship": "approve_component_relationship",
        "assembly_candidate": "assembly_required",
    }[relationship_kind]
    mapping["governance_status"] = "pending_human_signoff"
    mapping["compiled_relationship_kind"] = relationship_kind
    mapping["compiled_mapping_status"] = status_by_kind[relationship_kind]
    mapping["cross_source_pooling_eligible"] = "false"
    mapping["compiler_reason_codes_json"] = "[]"
    mapping["decision_confidence"] = "high"
    mapping["decision_rationale"] = "Reviewed semantic relationship."
    mapping["decision_additional_requirements"] = "Document the complete assembly."
    mapping["human_signoff_required"] = "true"
    return mapping


def test_approved_item_family_bridge_enables_exact_cross_source_pooling() -> None:
    evidence = adapt_insurance_evidence(
        _insurance(),
        source_artifact_sha256="a" * 64,
        scope_mapping=_mapping(),
    )

    assert len(evidence) == 1
    row = evidence.iloc[0]
    assert row["scope_bridge_status"] == "governed_approved"
    assert row["scope_bridge_version"] == "insurance-job-scope-crosswalk.v1"
    assert row["canonical_scope_key"] == (
        "faster_freedom:faster-freedom-scope-catalog.v2:exterior__soffits"
    )
    assert bool(row["eligible_for_cross_source_scope_pooling"]) is True
    assert bool(row["training_eligible"]) is True
    validate_canonical_pricing_evidence(evidence)


def test_quarantined_candidate_preserves_native_training_without_pooling() -> None:
    evidence = adapt_insurance_evidence(
        _insurance(),
        source_artifact_sha256="a" * 64,
        scope_mapping=_mapping(status="quarantined"),
    )

    row = evidence.iloc[0]
    assert row["scope_bridge_status"] == "quarantined"
    assert pd.isna(row["canonical_scope_key"])
    assert bool(row["eligible_for_cross_source_scope_pooling"]) is False
    assert bool(row["training_eligible"]) is True
    validate_canonical_pricing_evidence(evidence)


def test_hash_bound_human_approval_enables_exact_cross_source_pooling() -> None:
    evidence = adapt_insurance_evidence(
        _insurance(),
        source_artifact_sha256="a" * 64,
        scope_mapping=_mapping(human_reviewed=True),
    )

    row = evidence.iloc[0]
    assert row["scope_bridge_status"] == "governed_approved"
    assert row["scope_bridge_method"] == "human_semantic_identity_review.v1"
    assert bool(row["eligible_for_cross_source_scope_pooling"]) is True


def test_ambiguous_human_approval_fails_closed() -> None:
    with pytest.raises(CanonicalEvidenceError, match="candidate_count"):
        adapt_insurance_evidence(
            _insurance(),
            source_artifact_sha256="a" * 64,
            scope_mapping=_mapping(human_reviewed=True, candidate_count="2"),
        )


def test_name_only_human_approval_fails_closed() -> None:
    mapping = _mapping(human_reviewed=True)
    mapping.at[0, "mapping_method"] = "human_name_only_review.v1"

    with pytest.raises(CanonicalEvidenceError, match="name-only identity evidence"):
        adapt_insurance_evidence(
            _insurance(),
            source_artifact_sha256="a" * 64,
            scope_mapping=mapping,
        )


def test_mapping_snapshot_fails_closed_on_unseen_family() -> None:
    with pytest.raises(CanonicalEvidenceError, match="exact item-family snapshot"):
        adapt_insurance_evidence(
            _insurance(family="future-family"),
            source_artifact_sha256="a" * 64,
            scope_mapping=_mapping(family="known-family"),
        )


@pytest.mark.parametrize(
    ("relationship_kind", "expected_status"),
    [
        ("component_relationship", "quarantined_component"),
        ("assembly_candidate", "quarantined_assembly"),
    ],
)
def test_component_and_assembly_relationships_keep_only_component_head_eligible(
    relationship_kind: str, expected_status: str
) -> None:
    insurance = _insurance()
    insurance["labor_cost_per_unit"] = "12.50"

    evidence = adapt_insurance_evidence(
        insurance,
        source_artifact_sha256="a" * 64,
        scope_mapping=_compiled_mapping(relationship_kind),
    )

    by_target = evidence.set_index("target_kind")
    base = by_target.loc["unit_cost"]
    labor = by_target.loc["labor_unit_cost"]
    assert base["compatibility_partition"] == "base_unit_cost"
    assert base["compatibility_status"] == "quarantined"
    assert not bool(base["training_eligible"])
    assert not bool(base["estimator_eligible"])
    assert labor["compatibility_partition"] == "labor_unit_cost"
    assert labor["compatibility_status"] == "compatible"
    assert bool(labor["training_eligible"])
    assert set(evidence["scope_relationship_kind"]) == {relationship_kind}
    assert set(evidence["scope_relationship_status"]) == {expected_status}
    assert set(evidence["scope_relationship_governance_status"]) == {
        "pending_human_signoff"
    }
    assert set(evidence["scope_relationship_target_key"]) == {
        "faster_freedom:faster-freedom-scope-catalog.v2:exterior__soffits"
    }
    assert evidence["canonical_scope_key"].isna().all()
    assert not evidence["eligible_for_cross_source_scope_pooling"].any()
    assert "scope_job_cost" not in set(evidence["compatibility_partition"])
    validate_canonical_pricing_evidence(evidence)


def test_component_reconciliation_fails_closed_on_changed_component_total() -> None:
    insurance = _insurance()
    insurance["labor_cost_per_unit"] = "12.50"
    evidence = adapt_insurance_evidence(
        insurance,
        source_artifact_sha256="a" * 64,
        scope_mapping=_compiled_mapping("component_relationship"),
    )
    labor_index = evidence.loc[evidence.target_kind.eq("labor_unit_cost")].index[0]
    evidence.loc[labor_index, "target_value"] = "11.00"

    with pytest.raises(CanonicalEvidenceError, match="components do not reconcile"):
        validate_canonical_pricing_evidence(evidence)


def test_sibling_target_cannot_gain_duplicate_partition_weight() -> None:
    insurance = _insurance()
    evidence = adapt_insurance_evidence(
        insurance, source_artifact_sha256="a" * 64
    )
    duplicate = evidence.iloc[[0]].copy()
    duplicate.loc[:, "evidence_record_id"] = "duplicate-evidence-id"
    invalid = pd.concat([evidence, duplicate], ignore_index=True)

    with pytest.raises(CanonicalEvidenceError, match="duplicate within-partition"):
        validate_canonical_pricing_evidence(invalid)

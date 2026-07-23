from __future__ import annotations

from realbooks_cost_model.data.linkage import (
    LinkageConfidence,
    LinkageMethod,
    LinkageRegistry,
    ProjectIdentity,
    PropertyIdentity,
    ReviewerDecision,
)
import pytest
from pydantic import ValidationError


def test_stable_property_project_registry_and_audit(tmp_path) -> None:
    registry = LinkageRegistry(tmp_path / "linkage")
    property_identity = PropertyIdentity(
        internal_property_id="prop_fixture_a",
        upstream_system="realbooks",
        upstream_identifier="asset_fixture_a",
        mapping_method=LinkageMethod.upstream_canonical,
        mapping_confidence=LinkageConfidence.high,
        reviewer_decision=ReviewerDecision.approved,
        alias_tokens=("address_hash_fixture",),
    )
    registry.register_property(property_identity)
    project = ProjectIdentity(
        internal_project_id="proj_fixture_a",
        internal_property_id=property_identity.internal_property_id,
        linkage_method=LinkageMethod.operator_entered,
        linkage_confidence=LinkageConfidence.medium,
        reviewer_decision=ReviewerDecision.pending,
    )
    registry.register_project(project)
    registry.record_merge(
        entity_type="property",
        surviving_id="prop_fixture_a",
        superseded_ids=("prop_fixture_old",),
        reason="reviewed duplicate fixture",
        reviewer_decision=ReviewerDecision.approved,
    )
    registry.record_split(
        entity_type="project",
        source_id="proj_fixture_a",
        replacement_ids=("proj_fixture_b", "proj_fixture_c"),
        reason="reviewed scope split fixture",
        reviewer_decision=ReviewerDecision.approved,
    )

    audit = registry.load_audit()
    assert list(audit["action"]) == ["create", "create", "merge", "split"]
    review_queue = registry.review_queue()
    assert list(review_queue["entity_id"]) == ["proj_fixture_a"]
    assert "property_address" not in registry.property_path.read_text(
        encoding="utf-8"
    ).lower()
    with pytest.raises(ValueError, match="already exists"):
        registry.register_property(property_identity)


def test_ambiguous_or_episode_linkage_cannot_be_silently_promoted(tmp_path) -> None:
    registry = LinkageRegistry(tmp_path / "linkage")
    with pytest.raises(ValidationError, match="cannot be silently approved"):
        ProjectIdentity(
            internal_project_id="proj_fixture",
            internal_property_id="prop_fixture",
            linkage_method=LinkageMethod.provisional_episode,
            linkage_confidence=LinkageConfidence.low,
            reviewer_decision=ReviewerDecision.approved,
        )
    with pytest.raises(ValueError, match="approved human decision"):
        registry.record_merge(
            entity_type="property",
            surviving_id="prop_a",
            superseded_ids=("prop_b",),
            reason="ambiguous fixture",
            reviewer_decision=ReviewerDecision.ambiguous,
        )

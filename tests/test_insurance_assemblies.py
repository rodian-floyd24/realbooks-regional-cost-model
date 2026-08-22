from __future__ import annotations

from datetime import datetime, timezone

import pytest

from realbooks_cost_model.pricing.insurance_assemblies import (
    AssemblyComponentDefinition,
    ComponentKind,
    InsuranceAssemblyDefinition,
    InsuranceComponentEvidence,
    MissingComponentPolicy,
    ReviewStatus,
    evaluate_insurance_assembly,
)


NOW = datetime(2026, 8, 21, tzinfo=timezone.utc)


def _definition() -> InsuranceAssemblyDefinition:
    return InsuranceAssemblyDefinition(
        assembly_id="test-assembly",
        version="1",
        target_scope_id="scope__a",
        action="installation",
        output_unit="sqft",
        components=(
            AssemblyComponentDefinition(component_id="labor", kind="installation_labor", input_unit="sqft", quantity_conversion_factor=1, inclusion_semantic="labor", mapping_decision_references=("decision-labor",)),
            AssemblyComponentDefinition(component_id="material", kind="materials", input_unit="sqft", quantity_conversion_factor=1, waste_factor=1.1, inclusion_semantic="material", mapping_decision_references=("decision-material",)),
        ),
        source_families=("insurance",),
        review_status="approved",
        reviewed_by="reviewer",
        reviewed_at=NOW,
        missing_component_policy=MissingComponentPolicy.incomplete,
    )


def _evidence(component_id: str, kind: ComponentKind, cost: float, decision: str, family: str) -> InsuranceComponentEvidence:
    return InsuranceComponentEvidence(
        evidence_record_id=f"record-{component_id}",
        duplicate_family_id=family,
        component_id=component_id,
        kind=kind,
        input_unit="sqft",
        unit_cost=cost,
        source_family="insurance",
        mapping_decision_id=decision,
        mapping_review_status=ReviewStatus.approved,
        mapping_reviewed_by="reviewer",
        mapping_reviewed_at=NOW,
        provenance={"source": component_id},
    )


def test_assembly_enforces_required_components_conversion_and_provenance() -> None:
    labor = _evidence("labor", ComponentKind.installation_labor, 2, "decision-labor", "family-labor")
    incomplete = evaluate_insurance_assembly(_definition(), [labor], output_quantity=10)
    assert incomplete["status"] == "incomplete"
    assert incomplete["missing_components"] == ["material"]

    material = _evidence("material", ComponentKind.materials, 3, "decision-material", "family-material")
    complete = evaluate_insurance_assembly(_definition(), [material, labor], output_quantity=10)
    assert complete["status"] == "complete"
    assert complete["total"] == 53
    assert complete["components"][1]["converted_quantity"] == pytest.approx(11)
    assert {item["source"] for item in complete["provenance"]} == {"labor", "material"}


def test_assembly_rejects_duplicate_families_and_all_in_component_mixing() -> None:
    evidence = [
        _evidence("labor", ComponentKind.installation_labor, 2, "decision-labor", "same"),
        _evidence("material", ComponentKind.materials, 3, "decision-material", "same"),
    ]
    with pytest.raises(ValueError, match="duplicate component"):
        evaluate_insurance_assembly(_definition(), evidence, output_quantity=1)

    with pytest.raises(ValueError, match="all-in evidence"):
        InsuranceAssemblyDefinition(
            assembly_id="bad", version="1", target_scope_id="scope__a", action="x", output_unit="job",
            components=(
                AssemblyComponentDefinition(component_id="all", kind="all_in", input_unit="job", quantity_conversion_factor=1, inclusion_semantic="all"),
                AssemblyComponentDefinition(component_id="labor", kind="installation_labor", input_unit="job", quantity_conversion_factor=1, inclusion_semantic="labor"),
            ),
            source_families=("insurance",), review_status="approved", reviewed_by="r", reviewed_at=NOW,
        )


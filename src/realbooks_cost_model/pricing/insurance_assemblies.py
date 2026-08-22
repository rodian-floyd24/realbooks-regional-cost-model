"""Versioned, human-reviewed Insurance component assembly evaluation."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
import math
from typing import Any, Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator


ASSEMBLY_CONTRACT_VERSION = "insurance-installed-assembly.v1"
ASSEMBLY_EVALUATOR_VERSION = "insurance-installed-assembly-evaluator.v1"


class ComponentKind(StrEnum):
    demolition = "demolition"
    installation_labor = "installation_labor"
    materials = "materials"
    equipment = "equipment"
    hauling = "hauling"
    disposal = "disposal"
    minimum_charge = "minimum_charge"
    other = "other"
    all_in = "all_in"


class ReviewStatus(StrEnum):
    approved = "approved"
    pending_human_review = "pending_human_review"
    deferred = "deferred"
    rejected = "rejected"


class MissingComponentPolicy(StrEnum):
    incomplete = "incomplete"
    prior_only = "prior_only"
    abstain = "abstain"


class AssemblyComponentDefinition(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    component_id: str = Field(min_length=1)
    kind: ComponentKind
    input_unit: str = Field(min_length=1)
    quantity_conversion_factor: float = Field(gt=0, allow_inf_nan=False)
    waste_factor: float = Field(default=1.0, ge=1.0, allow_inf_nan=False)
    required: bool = True
    inclusion_semantic: str = Field(min_length=1)
    mapping_decision_references: tuple[str, ...] = ()


class InsuranceAssemblyDefinition(BaseModel):
    """Reviewed semantics for a complete installed controlled scope."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    contract_version: str = ASSEMBLY_CONTRACT_VERSION
    assembly_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    target_scope_id: str = Field(min_length=3)
    action: str = Field(min_length=1)
    output_unit: str = Field(min_length=1)
    components: tuple[AssemblyComponentDefinition, ...]
    exclusions: tuple[str, ...] = ()
    source_families: tuple[str, ...]
    review_status: ReviewStatus
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    missing_component_policy: MissingComponentPolicy = MissingComponentPolicy.incomplete
    prohibit_all_in_component_mixing: bool = True
    prohibit_duplicate_component_evidence: bool = True

    @model_validator(mode="after")
    def validate_review_and_components(self) -> "InsuranceAssemblyDefinition":
        if not self.components:
            raise ValueError("assembly requires at least one component definition")
        ids = [component.component_id for component in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("assembly component_id must be unique")
        if self.review_status == ReviewStatus.approved and not (self.reviewed_by and self.reviewed_at):
            raise ValueError("approved assemblies require reviewer and review timestamp")
        kinds = {component.kind for component in self.components}
        if ComponentKind.all_in in kinds and len(kinds) > 1:
            raise ValueError("all-in evidence cannot be defined beside components")
        return self


class InsuranceComponentEvidence(BaseModel):
    """One reviewed costbook component selected for an assembly."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    evidence_record_id: str = Field(min_length=1)
    duplicate_family_id: str = Field(min_length=1)
    component_id: str = Field(min_length=1)
    kind: ComponentKind
    input_unit: str = Field(min_length=1)
    unit_cost: float = Field(ge=0, allow_inf_nan=False)
    currency: str = "USD"
    source_family: str = Field(min_length=1)
    mapping_decision_id: str = Field(min_length=1)
    mapping_review_status: ReviewStatus
    mapping_reviewed_by: str | None = None
    mapping_reviewed_at: datetime | None = None
    provenance: Mapping[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_mapping_review(self) -> "InsuranceComponentEvidence":
        if self.mapping_review_status == ReviewStatus.approved and not (
            self.mapping_reviewed_by and self.mapping_reviewed_at
        ):
            raise ValueError("approved component mappings require reviewer and timestamp")
        return self


def evaluate_insurance_assembly(
    definition: InsuranceAssemblyDefinition,
    evidence: Iterable[InsuranceComponentEvidence],
    *,
    output_quantity: float,
) -> dict[str, object]:
    """Evaluate an assembly deterministically or return an explicit blocked state."""

    if not math.isfinite(output_quantity) or output_quantity <= 0:
        raise ValueError("output_quantity must be finite and positive")
    if definition.review_status != ReviewStatus.approved:
        return {
            "evaluator_version": ASSEMBLY_EVALUATOR_VERSION,
            "assembly_id": definition.assembly_id,
            "status": "incomplete",
            "pricing_role": "prior_only",
            "total": None,
            "missing_components": [component.component_id for component in definition.components if component.required],
            "reason_codes": ["assembly_definition_not_human_approved"],
            "provenance": [],
        }
    admitted = [row for row in evidence if row.mapping_review_status == ReviewStatus.approved]
    rejected_count = sum(1 for row in evidence if row.mapping_review_status != ReviewStatus.approved)
    record_ids = [row.evidence_record_id for row in admitted]
    family_ids = [row.duplicate_family_id for row in admitted]
    if len(record_ids) != len(set(record_ids)) or (
        definition.prohibit_duplicate_component_evidence and len(family_ids) != len(set(family_ids))
    ):
        raise ValueError("duplicate component evidence is forbidden")
    kinds = {row.kind for row in admitted}
    if definition.prohibit_all_in_component_mixing and ComponentKind.all_in in kinds and len(kinds) > 1:
        raise ValueError("all-in and component evidence cannot be added together")
    by_component = {row.component_id: row for row in admitted}
    unknown = set(by_component).difference(component.component_id for component in definition.components)
    if unknown:
        raise ValueError(f"assembly evidence has undefined components: {sorted(unknown)}")
    missing = [
        component.component_id
        for component in definition.components
        if component.required and component.component_id not in by_component
    ]
    if missing:
        role = "prior_only" if definition.missing_component_policy == MissingComponentPolicy.prior_only else "abstained"
        return {
            "evaluator_version": ASSEMBLY_EVALUATOR_VERSION,
            "assembly_id": definition.assembly_id,
            "status": "incomplete",
            "pricing_role": role,
            "total": None,
            "missing_components": missing,
            "reason_codes": ["required_components_missing"] + (["unreviewed_mappings_excluded"] if rejected_count else []),
            "provenance": [],
        }
    component_results: list[dict[str, object]] = []
    for component in definition.components:
        row = by_component.get(component.component_id)
        if row is None:
            continue
        if row.kind != component.kind or row.input_unit != component.input_unit:
            raise ValueError(f"component kind/unit mismatch: {component.component_id}")
        if row.source_family not in definition.source_families:
            raise ValueError(f"component source family is not allowed: {row.source_family}")
        if component.mapping_decision_references and row.mapping_decision_id not in component.mapping_decision_references:
            raise ValueError(f"component mapping decision is not referenced: {component.component_id}")
        converted_quantity = output_quantity * component.quantity_conversion_factor * component.waste_factor
        total = round(converted_quantity * row.unit_cost, 2)
        component_results.append(
            {
                "component_id": component.component_id,
                "kind": component.kind.value,
                "input_unit": component.input_unit,
                "converted_quantity": converted_quantity,
                "unit_cost": row.unit_cost,
                "total": total,
                "evidence_record_id": row.evidence_record_id,
                "duplicate_family_id": row.duplicate_family_id,
                "mapping_decision_id": row.mapping_decision_id,
                "provenance": dict(row.provenance),
            }
        )
    return {
        "evaluator_version": ASSEMBLY_EVALUATOR_VERSION,
        "assembly_id": definition.assembly_id,
        "assembly_version": definition.version,
        "target_scope_id": definition.target_scope_id,
        "status": "complete",
        "pricing_role": "insurance_assembly_candidate",
        "output_quantity": output_quantity,
        "output_unit": definition.output_unit,
        "total": round(sum(float(row["total"]) for row in component_results), 2),
        "missing_components": [],
        "reason_codes": ["unreviewed_mappings_excluded"] if rejected_count else [],
        "components": component_results,
        "provenance": [row["provenance"] for row in component_results],
    }


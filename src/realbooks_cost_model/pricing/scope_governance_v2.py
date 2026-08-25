"""Additive, fail-closed scope-review and quorum governance v2.

The accepted v1 mapping and semantic-review compilation remain immutable.
This module creates deterministic family review records, validates append-only
human decisions, derives (but never writes or promotes) candidate mappings,
and reports the downstream artifacts invalidated by a decision-set change.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import StrEnum
import hashlib
import io
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable, Literal, Mapping

import pandas as pd
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)


SCOPE_REVIEW_SCHEMA_VERSION = "scope-family-review-record.v2"
SCOPE_DECISION_SCHEMA_VERSION = "scope-family-decision.v2"
SCOPE_COMPILATION_SCHEMA_VERSION = "scope-decision-compilation.v2"
SCOPE_GOVERNANCE_CONTRACT_VERSION = "scope-mapping-governance-contract.v2"
QUORUM_POLICY_VERSION = "pricing-evidence-quorum-policy.v1"
DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/contracts/governance/scope_mapping_governance.v2.json"
)
DEFAULT_QUORUM_POLICY_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/reference/pricing_evidence_quorum_policy.v1.json"
)
DEFAULT_SCOPE_DECISION_LEDGER_PATH = (
    Path(__file__).resolve().parents[3]
    / "data/private/insurance_costbook/scope_family_decisions.v2.jsonl"
)
SCOPE_DECISION_SET_SHA256_ENV = "REALBOOKS_SCOPE_DECISION_SET_SHA256"
EMPTY_SCOPE_DECISION_SET_SHA256 = hashlib.sha256(b"").hexdigest()
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$")
_MAPPING_REQUIRED_COLUMNS = frozenset(
    {
        "crosswalk_version",
        "source_system",
        "source_costbook_version",
        "source_category_key",
        "duplicate_family_id",
        "category_normalized",
        "description_normalized",
        "controlled_unit",
        "work_action",
        "source_row_count",
        "source_record_ids_sha256",
        "target_scope_catalog_version",
        "target_scope_id",
        "candidate_scope_ids_json",
        "candidate_rule_id",
        "candidate_rule_kind",
        "candidate_count",
        "candidate_score",
        "bridge_kind",
        "unit_bridge_status",
        "action_bridge_status",
        "mapping_status",
        "review_reason_codes_json",
        "effective_from",
        "effective_to",
        "source_workbook_sha256",
        "source_adapter_sha256",
        "target_catalog_sha256",
    }
)


class ScopeGovernanceError(ValueError):
    """Raised when review, decision, compatibility, or lineage fails closed."""


def trusted_scope_decision_set_sha256(
    environ: Mapping[str, str] | None = None,
) -> str:
    """Resolve the independent current-ledger digest or the immutable empty set.

    A non-empty private decision ledger therefore requires the expected digest
    to arrive outside the ledger and tracked aggregate state.  The only safe
    default is the canonical digest of an empty decision set.
    """

    values = os.environ if environ is None else environ
    raw = values.get(
        SCOPE_DECISION_SET_SHA256_ENV,
        EMPTY_SCOPE_DECISION_SET_SHA256,
    )
    normalized = str(raw).strip().casefold()
    if not _SHA256_RE.fullmatch(normalized):
        raise ScopeGovernanceError(
            "trusted current scope decision-set SHA-256 is invalid"
        )
    return normalized


class _FrozenDict(dict):
    """JSON-serializable dictionary that rejects every in-place mutation."""

    @staticmethod
    def _immutable(*_args: object, **_kwargs: object) -> None:
        raise TypeError("scope compilation mappings are immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    clear = _immutable
    pop = _immutable
    popitem = _immutable
    setdefault = _immutable
    update = _immutable

    def __ior__(self, _other: object) -> "_FrozenDict":
        self._immutable()
        return self  # pragma: no cover - _immutable always raises


class ScopeDisposition(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    COMPONENT_OF = "component_of"
    ASSEMBLY_CANDIDATE = "assembly_candidate"
    DEFER = "defer"
    CREATE_NEW_CONTROLLED_SCOPE = "create_new_controlled_scope"


class CompatibilityResultV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    unit_compatible: bool
    grain_compatible: bool
    action_compatible: bool
    component_compatible: bool
    reason_codes: tuple[str, ...]

    @field_validator("reason_codes")
    @classmethod
    def _ordered_reasons(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value):
            raise ValueError("compatibility reason codes cannot be blank")
        return tuple(sorted(set(value)))

    @property
    def exact_mapping_compatible(self) -> bool:
        return all(
            (
                self.unit_compatible,
                self.grain_compatible,
                self.action_compatible,
                self.component_compatible,
            )
        )


class ScopeFamilyReviewRecordV2(BaseModel):
    """Immutable local review surface for exactly one source family variant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["scope-family-review-record.v2"] = (
        SCOPE_REVIEW_SCHEMA_VERSION
    )
    source_namespace: str
    source_family_key: str
    source_family_label: str
    source_description: str
    source_category_key: str
    source_variant_key: str
    controlled_unit: str
    work_action: str
    component_kind: str
    financial_grain: str
    unit_bridge_status: str
    action_bridge_status: str
    grain_bridge_kind: str
    source_effective_from: date
    source_effective_to: date
    effective_from: date
    effective_to: date
    normalization_eligibility: str
    source_costbook_version: str
    source_artifact_sha256: str
    source_adapter_sha256: str
    source_record_ids_sha256: str
    source_row_count: int = Field(ge=1)
    target_catalog_version: str
    target_catalog_sha256: str
    proposed_target_scope_id: str | None
    competing_candidate_scope_ids: tuple[str, ...]
    match_features: tuple[str, ...]
    reason_codes: tuple[str, ...]
    prior_decision_ids: tuple[str, ...] = ()
    downstream_artifacts: tuple[str, ...]
    review_state: Literal[
        "historical_rule_approved",
        "requires_review",
    ]
    queue_record_sha256: str

    @field_validator(
        "source_family_key",
        "source_category_key",
        "source_variant_key",
    )
    @classmethod
    def _opaque_identifiers(cls, value: str) -> str:
        normalized = value.strip()
        if not _OPAQUE_ID_RE.fullmatch(normalized):
            raise ValueError("source review identifiers must be privacy-safe opaque IDs")
        return normalized

    @field_validator(
        "source_artifact_sha256",
        "source_adapter_sha256",
        "source_record_ids_sha256",
        "target_catalog_sha256",
        "queue_record_sha256",
    )
    @classmethod
    def _hashes(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not _SHA256_RE.fullmatch(normalized):
            raise ValueError("review lineage requires lowercase SHA-256 digests")
        return normalized

    @field_validator(
        "competing_candidate_scope_ids",
        "match_features",
        "reason_codes",
        "prior_decision_ids",
        "downstream_artifacts",
    )
    @classmethod
    def _ordered_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not str(item).strip() for item in value):
            raise ValueError("review list values cannot be blank")
        return tuple(sorted(set(value)))

    @model_validator(mode="after")
    def _interval_and_candidates(self) -> "ScopeFamilyReviewRecordV2":
        if self.source_effective_to < self.source_effective_from:
            raise ValueError("source price effective interval is reversed")
        if self.effective_to < self.effective_from:
            raise ValueError("governance effective interval is reversed")
        if self.proposed_target_scope_id is not None and (
            self.proposed_target_scope_id not in self.competing_candidate_scope_ids
        ):
            raise ValueError("proposed target must be among competing candidates")
        return self


class ScopeDecisionV2(BaseModel):
    """Append-only, hash-bound final decision authored inside the private boundary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["scope-family-decision.v2"] = SCOPE_DECISION_SCHEMA_VERSION
    decision_id: str
    source_family_key: str
    source_variant_key: str
    queue_record_sha256: str
    disposition: ScopeDisposition
    target_scope_id: str | None
    reviewer_id: str
    reviewed_at: datetime
    rationale: str
    reason_codes: tuple[str, ...]
    compatibility: CompatibilityResultV2
    effective_from: date
    effective_to: date
    source_costbook_version: str
    source_artifact_sha256: str
    source_adapter_sha256: str
    target_catalog_version: str
    target_catalog_sha256: str
    supersedes_decision_id: str | None = None
    rollback_of_decision_id: str | None = None
    status: Literal["final"] = "final"
    decision_sha256: str

    @field_validator(
        "decision_id",
        "source_family_key",
        "source_variant_key",
        "reviewer_id",
        "supersedes_decision_id",
        "rollback_of_decision_id",
    )
    @classmethod
    def _opaque_ids(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not _OPAQUE_ID_RE.fullmatch(normalized):
            raise ValueError("decision identifiers must be privacy-safe opaque IDs")
        return normalized

    @field_validator(
        "queue_record_sha256",
        "source_artifact_sha256",
        "source_adapter_sha256",
        "target_catalog_sha256",
        "decision_sha256",
    )
    @classmethod
    def _hashes(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not _SHA256_RE.fullmatch(normalized):
            raise ValueError("decision lineage requires lowercase SHA-256 digests")
        return normalized

    @field_validator("reviewed_at")
    @classmethod
    def _aware_review_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value.astimezone(timezone.utc)

    @field_validator("reason_codes")
    @classmethod
    def _ordered_reasons(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value):
            raise ValueError("decision reason codes cannot be blank")
        return tuple(sorted(set(value)))

    @model_validator(mode="after")
    def _decision_semantics(self) -> "ScopeDecisionV2":
        if self.effective_to < self.effective_from:
            raise ValueError("decision effective interval is reversed")
        if len(self.rationale.strip()) < 12:
            raise ValueError("decision rationale is too short")
        requires_target = self.disposition in {
            ScopeDisposition.APPROVE,
            ScopeDisposition.COMPONENT_OF,
            ScopeDisposition.ASSEMBLY_CANDIDATE,
            ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE,
        }
        if requires_target and not self.target_scope_id:
            raise ValueError("decision disposition requires a target scope")
        if (
            self.disposition is ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE
            and self.target_scope_id is not None
            and not self.target_scope_id.startswith("controlled:")
        ):
            raise ValueError("new controlled scopes require the controlled: namespace")
        if (
            self.disposition is ScopeDisposition.APPROVE
            and not self.compatibility.exact_mapping_compatible
        ):
            raise ValueError("approve requires exact unit/grain/action/component compatibility")
        if self.rollback_of_decision_id and (
            self.supersedes_decision_id != self.rollback_of_decision_id
        ):
            raise ValueError("rollback must explicitly supersede the rolled-back decision")
        return self


class CompiledDecisionV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision_id: str
    source_family_key: str
    source_variant_key: str
    queue_record_sha256: str
    disposition: ScopeDisposition
    target_scope_id: str | None
    effective_from: date
    effective_to: date
    source_costbook_version: str
    source_artifact_sha256: str
    source_adapter_sha256: str
    target_catalog_version: str
    target_catalog_sha256: str
    supersedes_decision_id: str | None
    rollback_of_decision_id: str | None
    derived_status: Literal[
        "active",
        "superseded",
        "rolled_back",
        "expired",
        "future_effective",
        "future_reviewed",
    ]
    reason_codes: tuple[str, ...]
    relationship_kind: Literal[
        "exact_mapping",
        "component_relationship",
        "assembly_candidate",
        "new_scope_candidate",
        "none",
    ]
    cross_source_pooling_eligible: bool
    reviewed_decision: ScopeDecisionV2

    @model_validator(mode="after")
    def _matches_reviewed_decision(self) -> "CompiledDecisionV2":
        try:
            reviewed = validate_scope_decision_integrity(self.reviewed_decision)
        except ScopeGovernanceError as exc:
            raise ValueError("compiled reviewed decision hash is invalid") from exc
        matching_fields = (
            "decision_id",
            "source_family_key",
            "source_variant_key",
            "queue_record_sha256",
            "disposition",
            "target_scope_id",
            "effective_from",
            "effective_to",
            "source_costbook_version",
            "source_artifact_sha256",
            "source_adapter_sha256",
            "target_catalog_version",
            "target_catalog_sha256",
            "supersedes_decision_id",
            "rollback_of_decision_id",
        )
        mismatches = [
            field
            for field in matching_fields
            if getattr(self, field) != getattr(reviewed, field)
        ]
        if mismatches:
            raise ValueError(
                "compiled decision contradicts reviewed decision: "
                + ", ".join(mismatches)
            )
        return self


class ActiveExactBindingV2(BaseModel):
    """Complete exact binding retained for safe resolution after compilation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision_id: str
    decision_sha256: str
    compilation_queue_sha256: str
    source_family_key: str
    source_variant_key: str
    queue_record_sha256: str
    controlled_unit: str
    work_action: str
    effective_from: date
    effective_to: date
    source_costbook_version: str
    source_artifact_sha256: str
    source_adapter_sha256: str
    target_catalog_version: str
    target_catalog_sha256: str
    target_scope_id: str


class ScopeDecisionCompilationV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["scope-decision-compilation.v2"] = (
        SCOPE_COMPILATION_SCHEMA_VERSION
    )
    as_of: datetime
    queue_sha256: str
    decision_set_sha256: str
    previous_decision_set_sha256: str | None = None
    dependency_graph_sha256: str
    compilation_sha256: str
    decisions: tuple[CompiledDecisionV2, ...]
    active_exact_mappings: dict[str, str]
    active_exact_bindings: dict[str, ActiveExactBindingV2]
    component_relationships: dict[str, str]
    assembly_candidates: dict[str, str]
    downstream_dependency_graph: dict[str, tuple[str, ...]]
    invalidated_downstream_artifacts: tuple[str, ...]
    automatic_rebuild_allowed: Literal[False] = False
    automatic_production_promotion_allowed: Literal[False] = False

    @field_validator(
        "queue_sha256",
        "decision_set_sha256",
        "previous_decision_set_sha256",
        "dependency_graph_sha256",
        "compilation_sha256",
    )
    @classmethod
    def _compilation_hashes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().casefold()
        if not _SHA256_RE.fullmatch(normalized):
            raise ValueError("scope compilation requires lowercase SHA-256 digests")
        return normalized

    @field_validator("as_of")
    @classmethod
    def _aware_compilation_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("scope compilation as_of must be timezone-aware")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def _validate_compilation_integrity(
        self, info: ValidationInfo
    ) -> "ScopeDecisionCompilationV2":
        context = info.context
        if not isinstance(context, Mapping) or (
            "trusted_previous_decision_set_sha256" not in context
        ):
            raise ValueError(
                "scope compilation requires a trusted prior decision set"
            )
        if "trusted_decision_set_sha256" not in context:
            raise ValueError(
                "scope compilation requires a trusted current decision set"
            )
        trusted_previous = context["trusted_previous_decision_set_sha256"]
        if trusted_previous is not None:
            trusted_previous = str(trusted_previous).strip().casefold()
            if not _SHA256_RE.fullmatch(trusted_previous):
                raise ValueError(
                    "scope compilation trusted prior decision set is invalid"
                )
        if trusted_previous != self.previous_decision_set_sha256:
            raise ValueError(
                "scope compilation contradicts the trusted prior decision set"
            )
        trusted_current = str(
            context["trusted_decision_set_sha256"]
        ).strip().casefold()
        if not _SHA256_RE.fullmatch(trusted_current):
            raise ValueError(
                "scope compilation trusted current decision set is invalid"
            )
        if trusted_current != self.decision_set_sha256:
            raise ValueError(
                "scope compilation contradicts the trusted current decision set"
            )
        decision_by_id: dict[str, CompiledDecisionV2] = {}
        for compiled in self.decisions:
            if compiled.decision_id in decision_by_id:
                raise ValueError("scope compilation contains duplicate decision IDs")
            decision_by_id[compiled.decision_id] = compiled
        expected_decision_set_sha256 = hashlib.sha256(
            "\n".join(
                sorted(
                    item.reviewed_decision.decision_sha256
                    for item in self.decisions
                )
            ).encode("utf-8")
        ).hexdigest()
        if self.decision_set_sha256 != expected_decision_set_sha256:
            raise ValueError("scope compilation decision set hash is invalid")

        ordered = sorted(
            (item.reviewed_decision for item in self.decisions),
            key=lambda item: (item.reviewed_at, item.decision_id),
        )
        expected_status: dict[str, str] = {}
        expected_reasons: dict[str, tuple[str, ...]] = {}
        for decision in ordered:
            if decision.reviewed_at > self.as_of:
                expected_status[decision.decision_id] = "future_reviewed"
                expected_reasons[decision.decision_id] = (
                    "future_reviewed_decision_inactive",
                )
            elif decision.effective_from > self.as_of.date():
                expected_status[decision.decision_id] = "future_effective"
                expected_reasons[decision.decision_id] = (
                    "future_effective_decision_inactive",
                )
            elif decision.effective_to < self.as_of.date():
                expected_status[decision.decision_id] = "expired"
                expected_reasons[decision.decision_id] = (
                    "expired_decision_inactive",
                )
            else:
                expected_status[decision.decision_id] = "active"
                expected_reasons[decision.decision_id] = ()

        decisions_by_binding: dict[
            tuple[str, str], list[ScopeDecisionV2]
        ] = {}
        prior_by_id: dict[str, ScopeDecisionV2] = {}
        for decision in ordered:
            decision_key = (
                decision.source_family_key,
                decision.source_variant_key,
            )
            prior_binding_decisions = decisions_by_binding.get(decision_key, [])
            overlapping = [
                item
                for item in prior_binding_decisions
                if not (
                    item.effective_to < decision.effective_from
                    or decision.effective_to < item.effective_from
                )
            ]
            if overlapping and (
                decision.supersedes_decision_id != overlapping[-1].decision_id
            ):
                raise ValueError(
                    "scope compilation conflicting decision lacks supersession"
                )
            if decision.supersedes_decision_id is not None:
                predecessor = prior_by_id.get(decision.supersedes_decision_id)
                if predecessor is None or (
                    predecessor.source_family_key,
                    predecessor.source_variant_key,
                ) != decision_key:
                    raise ValueError(
                        "scope compilation has invalid supersession lineage"
                    )
            decisions_by_binding.setdefault(decision_key, []).append(decision)
            prior_by_id[decision.decision_id] = decision

        for decision in ordered:
            predecessor_id = decision.supersedes_decision_id
            if predecessor_id is None:
                continue
            predecessor = decision_by_id.get(predecessor_id)
            if predecessor is None or (
                predecessor.source_family_key,
                predecessor.source_variant_key,
            ) != (
                decision.source_family_key,
                decision.source_variant_key,
            ):
                raise ValueError(
                    "scope compilation has invalid supersession lineage"
                )
            if (
                decision.reviewed_at > self.as_of
                or decision.effective_from > self.as_of.date()
            ):
                continue
            expected_status[predecessor_id] = (
                "rolled_back"
                if decision.rollback_of_decision_id == predecessor_id
                else "superseded"
            )
            expected_reasons[predecessor_id] = (
                "explicitly_rolled_back_by_successor"
                if decision.rollback_of_decision_id == predecessor_id
                else "explicitly_superseded_by_successor",
            )
        for binding_decisions in decisions_by_binding.values():
            active_ids = [
                item.decision_id
                for item in binding_decisions
                if expected_status[item.decision_id] == "active"
            ]
            if len(active_ids) > 1:
                raise ValueError(
                    "scope compilation has conflicting active decisions: "
                    + ", ".join(active_ids)
                )
        expected_relationship = {
            ScopeDisposition.APPROVE: "exact_mapping",
            ScopeDisposition.COMPONENT_OF: "component_relationship",
            ScopeDisposition.ASSEMBLY_CANDIDATE: "assembly_candidate",
            ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE: "new_scope_candidate",
        }
        for compiled in self.decisions:
            status = expected_status[compiled.decision_id]
            relationship = expected_relationship.get(compiled.disposition, "none")
            pooling = (
                compiled.disposition is ScopeDisposition.APPROVE
                and status == "active"
            )
            if (
                compiled.derived_status != status
                or compiled.reason_codes
                != expected_reasons[compiled.decision_id]
                or compiled.relationship_kind != relationship
                or compiled.cross_source_pooling_eligible is not pooling
            ):
                raise ValueError(
                    "scope compilation derived decision state is invalid"
                )

        expected_exact: dict[str, str] = {}
        expected_components: dict[str, str] = {}
        expected_assemblies: dict[str, str] = {}
        active_queue_bindings: dict[str, str] = {}
        for compiled in self.decisions:
            if compiled.derived_status != "active":
                continue
            target = compiled.reviewed_decision.target_scope_id
            binding_id = compiled.reviewed_decision.queue_record_sha256
            previous_active = active_queue_bindings.get(binding_id)
            if previous_active is not None:
                raise ValueError(
                    "scope compilation has conflicting active queue binding: "
                    f"{previous_active}, {compiled.decision_id}"
                )
            active_queue_bindings[binding_id] = compiled.decision_id
            if compiled.disposition is ScopeDisposition.APPROVE:
                if not compiled.cross_source_pooling_eligible:
                    raise ValueError("active exact decision must be pooling eligible")
                if compiled.relationship_kind != "exact_mapping" or target is None:
                    raise ValueError(
                        "active exact decision has invalid derived semantics"
                    )
                expected_exact[binding_id] = target
            elif compiled.disposition is ScopeDisposition.COMPONENT_OF:
                if (
                    compiled.relationship_kind != "component_relationship"
                    or target is None
                ):
                    raise ValueError(
                        "active component decision has invalid derived semantics"
                    )
                expected_components[binding_id] = target
            elif compiled.disposition is ScopeDisposition.ASSEMBLY_CANDIDATE:
                if (
                    compiled.relationship_kind != "assembly_candidate"
                    or target is None
                ):
                    raise ValueError(
                        "active assembly decision has invalid derived semantics"
                    )
                expected_assemblies[binding_id] = target

        if dict(self.active_exact_mappings) != expected_exact:
            raise ValueError(
                "scope compilation exact mappings contradict reviewed decisions"
            )
        if dict(self.component_relationships) != expected_components:
            raise ValueError(
                "scope compilation component mappings contradict reviewed decisions"
            )
        if dict(self.assembly_candidates) != expected_assemblies:
            raise ValueError(
                "scope compilation assembly mappings contradict reviewed decisions"
            )
        if set(self.active_exact_bindings) != set(expected_exact):
            raise ValueError("scope compilation exact bindings are incomplete")
        for binding_id, binding in self.active_exact_bindings.items():
            compiled = decision_by_id.get(binding.decision_id)
            if compiled is None:
                raise ValueError("scope compilation binding has no reviewed decision")
            reviewed = compiled.reviewed_decision
            binding_pairs = (
                (binding.decision_sha256, reviewed.decision_sha256),
                (binding.compilation_queue_sha256, self.queue_sha256),
                (binding.source_family_key, reviewed.source_family_key),
                (binding.source_variant_key, reviewed.source_variant_key),
                (binding.queue_record_sha256, reviewed.queue_record_sha256),
                (binding.effective_from, reviewed.effective_from),
                (binding.effective_to, reviewed.effective_to),
                (binding.source_costbook_version, reviewed.source_costbook_version),
                (binding.source_artifact_sha256, reviewed.source_artifact_sha256),
                (binding.source_adapter_sha256, reviewed.source_adapter_sha256),
                (binding.target_catalog_version, reviewed.target_catalog_version),
                (binding.target_catalog_sha256, reviewed.target_catalog_sha256),
                (binding.target_scope_id, reviewed.target_scope_id),
                (binding.target_scope_id, expected_exact[binding_id]),
            )
            if any(actual != expected for actual, expected in binding_pairs):
                raise ValueError(
                    "scope compilation binding contradicts reviewed decision"
                )

        normalized_graph = _normalize_dependency_graph(
            self.downstream_dependency_graph
        )
        governed_graph = _normalize_dependency_graph(
            validate_scope_governance_contract()[
                "downstream_dependency_graph"
            ]
        )
        if normalized_graph != governed_graph:
            raise ValueError(
                "scope compilation contradicts the governed dependency graph"
            )
        if self.dependency_graph_sha256 != _dependency_graph_hash(
            governed_graph
        ):
            raise ValueError("scope compilation dependency graph hash is invalid")
        expected_invalidations: tuple[str, ...] = ()
        if (
            self.previous_decision_set_sha256 is not None
            and self.previous_decision_set_sha256 != self.decision_set_sha256
        ):
            expected_invalidations = dependent_artifacts(
                ("scope_decisions_v2",),
                dependency_graph=normalized_graph,
            )
        if self.invalidated_downstream_artifacts != expected_invalidations:
            raise ValueError(
                "scope compilation downstream invalidation closure is invalid"
            )

        actual_compilation_sha256 = _scope_compilation_hash(self)
        if self.compilation_sha256 != actual_compilation_sha256:
            raise ValueError("scope compilation content hash is invalid")

        for field in (
            "active_exact_mappings",
            "active_exact_bindings",
            "component_relationships",
            "assembly_candidates",
            "downstream_dependency_graph",
        ):
            object.__setattr__(self, field, _FrozenDict(getattr(self, field)))
        return self


class FamilyResolutionV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_family_key: str
    mapped_target_scope_id: str | None
    eligible: bool
    reason_codes: tuple[str, ...]


class QuorumThreshold(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    minimum_source_families: int = Field(ge=0)
    minimum_properties: int = Field(ge=0)
    minimum_projects: int = Field(ge=0)
    minimum_markets: int = Field(ge=0)
    automatic_approval: Literal[False]


class PricingEvidenceQuorumPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["pricing-evidence-quorum-policy.v1"]
    policy_version: Literal["pricing-evidence-quorum-policy.2026-08.v1"]
    evidence_unit: Literal["independent_identifiers_not_rows"]
    component_children_count_as_independent_support: Literal[False]
    repeated_snapshots_count_as_independent_support: Literal[False]
    uses: dict[
        Literal[
            "display_only",
            "planning_prior",
            "internal_candidate",
            "production_promotion_review",
        ],
        QuorumThreshold,
    ]

    @model_validator(mode="after")
    def _all_uses(self) -> "PricingEvidenceQuorumPolicy":
        required = {
            "display_only",
            "planning_prior",
            "internal_candidate",
            "production_promotion_review",
        }
        if set(self.uses) != required:
            raise ValueError("quorum policy must define all four governed uses")
        return self


class QuorumAssessmentV2(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    use: str
    independent_source_families: int
    independent_properties: int
    independent_projects: int
    independent_markets: int
    eligible_rows_after_relationship_exclusion: int
    quorum_met: bool
    automatic_approval: Literal[False] = False
    reason_codes: tuple[str, ...]


class EvidenceRelationshipKind(StrEnum):
    EXACT_MAPPING = "exact_mapping"
    INDEPENDENT_OBSERVATION = "independent_observation"
    COMPONENT_RELATIONSHIP = "component_relationship"
    COMPONENT_OF = "component_of"
    ASSEMBLY_CANDIDATE = "assembly_candidate"


def _text(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _json_list(value: Any) -> tuple[str, ...]:
    text = _text(value)
    if not text:
        return ()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScopeGovernanceError("mapping contains malformed JSON list") from exc
    if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
        raise ScopeGovernanceError("mapping JSON list must contain strings")
    return tuple(sorted(set(item for item in parsed if item.strip())))


def _canonical_hash(model: BaseModel, *, exclude: str) -> str:
    payload = model.model_dump(mode="json", exclude={exclude})
    return hashlib.sha256(
        json.dumps(payload, allow_nan=False, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
    ).hexdigest()


def _scope_compilation_hash(compilation: BaseModel) -> str:
    payload = compilation.model_dump(mode="json", exclude={"compilation_sha256"})
    return hashlib.sha256(
        json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _normalize_dependency_graph(
    graph: Mapping[str, Iterable[str]],
) -> dict[str, tuple[str, ...]]:
    """Return a closed, deterministic representation of invalidation edges."""

    normalized: dict[str, tuple[str, ...]] = {}
    for raw_parent, raw_children in graph.items():
        parent = str(raw_parent).strip()
        if not parent:
            raise ValueError("scope dependency graph contains a blank parent")
        if isinstance(raw_children, (str, bytes)):
            raise ValueError("scope dependency graph children must be an iterable")
        children = tuple(sorted({str(item).strip() for item in raw_children}))
        if any(not item for item in children):
            raise ValueError("scope dependency graph contains a blank child")
        normalized[parent] = children
    return dict(sorted(normalized.items()))


def _dependency_graph_hash(graph: Mapping[str, Iterable[str]]) -> str:
    normalized = _normalize_dependency_graph(graph)
    return hashlib.sha256(
        json.dumps(
            normalized,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _review_record_hash(record: ScopeFamilyReviewRecordV2) -> str:
    """Hash immutable source/candidate content, not evolving prior lineage."""

    payload = record.model_dump(
        mode="json", exclude={"queue_record_sha256", "prior_decision_ids"}
    )
    return hashlib.sha256(
        json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _variant_key(row: Mapping[str, Any]) -> str:
    return _variant_key_values(
        family=_text(row.get("duplicate_family_id")),
        unit=_text(row.get("controlled_unit")),
        action=_text(row.get("work_action")),
        source_version=_text(row.get("source_costbook_version")),
        source_hash=_text(row.get("source_workbook_sha256")),
    )


def _variant_key_values(
    *,
    family: str,
    unit: str,
    action: str,
    source_version: str,
    source_hash: str,
) -> str:
    payload = {
        "family": family,
        "unit": unit,
        "action": action,
        "source_version": source_version,
        "source_hash": source_hash,
    }
    return "variant:" + hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _source_record_ids_sha256(values: Iterable[object]) -> str:
    payload = json.dumps(
        sorted(_text(value) for value in values),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _single_source_value(group: pd.DataFrame, column: str) -> str:
    values = sorted({_text(value) for value in group[column]})
    if len(values) != 1 or not values[0]:
        raise ScopeGovernanceError(
            f"source family variant must have one populated {column}"
        )
    return values[0]


def _source_family_semantics(
    family_rows: pd.DataFrame | None,
    *,
    controlled_unit: str,
    bridge_kind: str,
) -> tuple[str, str, date, date, str]:
    component_kind = "unknown_requires_review"
    financial_grain = (
        "relationship_only_no_grain_conversion"
        if bridge_kind in {"assembly_component", "assembly_required"}
        else ("scope_job_cost" if controlled_unit in {"job", "lump_sum"} else "source_unit_cost")
    )
    effective_from, effective_to = date(2026, 4, 1), date(2026, 6, 30)
    normalization = "insurance_q2_2026_documented_reference_only"
    if family_rows is None or family_rows.empty:
        return component_kind, financial_grain, effective_from, effective_to, normalization

    component_columns = {
        "material": "material_cost_per_unit",
        "labor": "labor_cost_per_unit",
        "equipment": "equipment_cost_per_unit",
        "all_in": "lump_sum_cost",
    }
    present = []
    for component, column in component_columns.items():
        if column in family_rows and pd.to_numeric(
            family_rows[column], errors="coerce"
        ).notna().any():
            present.append(component)
    if len(present) == 1:
        component_kind = present[0]
    elif present:
        component_kind = "mixed_components"
    periods = sorted(
        set(family_rows.get("effective_period", pd.Series(dtype=str)).dropna().astype(str))
    )
    if periods and periods != ["2026-Q2"]:
        normalization = "source_effective_period_requires_review"
    return component_kind, financial_grain, effective_from, effective_to, normalization


def build_scope_review_queue_v2(
    mapping: pd.DataFrame,
    *,
    source_rows: pd.DataFrame | None = None,
    actual_source_rows_sha256: str | None = None,
    actual_target_catalog_sha256: str | None = None,
    downstream_artifacts: Iterable[str] = (),
    prior_decisions_by_family: Mapping[str, Iterable[str]] | None = None,
) -> tuple[ScopeFamilyReviewRecordV2, ...]:
    """Create a complete deterministic queue without changing v1 inputs.

    When the current source table is supplied, every current source binding is
    reconciled against the generated mapping.  Drifted and unseen bindings are
    emitted without candidates, making them review-visible but impossible to
    approve until the generated mapping is rebuilt from the exact source.
    """

    missing = sorted(_MAPPING_REQUIRED_COLUMNS - set(mapping.columns))
    if missing:
        raise ScopeGovernanceError(f"mapping is missing columns: {missing}")
    if mapping.empty:
        raise ScopeGovernanceError("mapping must contain at least one governed family")
    families = mapping["duplicate_family_id"].map(_text)
    if families.eq("").any() or families.duplicated().any():
        raise ScopeGovernanceError("mapping family keys must be populated and unique")
    source_groups: dict[str, pd.DataFrame] = {}
    if source_rows is not None:
        source_required = {
            "duplicate_family_id",
            "source_record_id",
            "category_normalized",
            "description_normalized",
            "controlled_unit",
            "work_action",
            "costbook_version",
            "source_artifact_sha256",
        }
        source_missing = sorted(source_required - set(source_rows.columns))
        if source_missing:
            raise ScopeGovernanceError(
                f"current source rows are missing columns: {source_missing}"
            )
        if actual_source_rows_sha256 is None or not _SHA256_RE.fullmatch(
            actual_source_rows_sha256
        ):
            raise ScopeGovernanceError(
                "current source rows require their exact artifact SHA-256"
            )
        if actual_target_catalog_sha256 is None or not _SHA256_RE.fullmatch(
            actual_target_catalog_sha256
        ):
            raise ScopeGovernanceError(
                "current target catalog requires its exact artifact SHA-256"
            )
        normalized_source = source_rows.copy(deep=True)
        for column in source_required:
            normalized_source[column] = normalized_source[column].map(_text)
        if normalized_source["duplicate_family_id"].eq("").any():
            raise ScopeGovernanceError("current source family IDs cannot be blank")
        if normalized_source["source_record_id"].eq("").any() or normalized_source[
            "source_record_id"
        ].duplicated().any():
            raise ScopeGovernanceError(
                "current source record IDs must be populated and unique"
            )
        source_groups = {
            _text(family): group.copy()
            for family, group in normalized_source.groupby(
                "duplicate_family_id", sort=True, dropna=False
            )
        }

    mapping_rows = {
        _text(row["duplicate_family_id"]): row
        for row in mapping.to_dict(orient="records")
    }
    records: list[ScopeFamilyReviewRecordV2] = []
    drifted_families: set[str] = set()
    for row in sorted(mapping_rows.values(), key=lambda item: _text(item["duplicate_family_id"])):
        family = _text(row["duplicate_family_id"])
        family_rows = source_groups.get(family)
        binding_reasons: list[str] = []
        if source_rows is not None:
            if family_rows is None:
                binding_reasons.append("source_family_missing_from_current_source")
            else:
                expected = {
                    "controlled_unit": _text(row["controlled_unit"]),
                    "work_action": _text(row["work_action"]),
                    "costbook_version": _text(row["source_costbook_version"]),
                    "source_artifact_sha256": _text(row["source_workbook_sha256"]),
                }
                for column, expected_value in expected.items():
                    actual_values = sorted(set(family_rows[column].map(_text)))
                    if actual_values != [expected_value]:
                        binding_reasons.append(
                            f"unseen_source_{column}_requires_review"
                        )
                if len(family_rows) != int(_text(row["source_row_count"])):
                    binding_reasons.append("source_row_count_drift_requires_review")
                if _source_record_ids_sha256(
                    family_rows["source_record_id"]
                ) != _text(row["source_record_ids_sha256"]):
                    binding_reasons.append("source_record_set_drift_requires_review")
                if actual_source_rows_sha256 != _text(row["source_adapter_sha256"]):
                    binding_reasons.append("source_rows_hash_drift_requires_review")
                if actual_target_catalog_sha256 != _text(row["target_catalog_sha256"]):
                    binding_reasons.append("target_catalog_hash_drift_requires_review")
        if binding_reasons and family_rows is not None:
            drifted_families.add(family)
            continue

        candidates = _json_list(row.get("candidate_scope_ids_json"))
        proposed = _text(row.get("target_scope_id")) or None
        if proposed is not None and proposed not in candidates:
            candidates = tuple(sorted(set((*candidates, proposed))))
        component, grain, effective_from, effective_to, normalization = (
            _source_family_semantics(
                family_rows,
                controlled_unit=_text(row["controlled_unit"]),
                bridge_kind=_text(row["bridge_kind"]),
            )
        )
        source_effective_from, source_effective_to = effective_from, effective_to
        mapping_effective_from = _text(row.get("effective_from"))
        mapping_effective_to = _text(row.get("effective_to"))
        effective_from = (
            date.fromisoformat(mapping_effective_from)
            if mapping_effective_from
            else date(2026, 8, 19)
        )
        effective_to = (
            date.fromisoformat(mapping_effective_to)
            if mapping_effective_to
            else date(9999, 12, 31)
        )
        features = (
            f"candidate_rule:{_text(row['candidate_rule_id'])}",
            f"candidate_kind:{_text(row['candidate_rule_kind'])}",
            f"candidate_score:{_text(row['candidate_score'])}",
            f"unit_bridge:{_text(row['unit_bridge_status'])}",
            f"action_bridge:{_text(row['action_bridge_status'])}",
            f"grain_bridge:{_text(row['bridge_kind'])}",
        )
        reasons = _json_list(row.get("review_reason_codes_json"))
        provisional = ScopeFamilyReviewRecordV2(
            source_namespace=_text(row["source_system"]),
            source_family_key=family,
            source_family_label=_text(row["category_normalized"]),
            source_description=_text(row["description_normalized"]),
            source_category_key=_text(row["source_category_key"]),
            source_variant_key=_variant_key(row),
            controlled_unit=_text(row["controlled_unit"]),
            work_action=_text(row["work_action"]),
            component_kind=component,
            financial_grain=grain,
            unit_bridge_status=_text(row["unit_bridge_status"]),
            action_bridge_status=_text(row["action_bridge_status"]),
            grain_bridge_kind=_text(row["bridge_kind"]),
            source_effective_from=source_effective_from,
            source_effective_to=source_effective_to,
            effective_from=effective_from,
            effective_to=effective_to,
            normalization_eligibility=normalization,
            source_costbook_version=_text(row["source_costbook_version"]),
            source_artifact_sha256=_text(row["source_workbook_sha256"]),
            source_adapter_sha256=_text(row["source_adapter_sha256"]),
            source_record_ids_sha256=_text(row["source_record_ids_sha256"]),
            source_row_count=int(_text(row["source_row_count"])),
            target_catalog_version=_text(row["target_scope_catalog_version"]),
            target_catalog_sha256=_text(row["target_catalog_sha256"]),
            proposed_target_scope_id=proposed,
            competing_candidate_scope_ids=candidates,
            match_features=features,
            reason_codes=tuple(sorted(set((*reasons, *binding_reasons)))),
            prior_decision_ids=tuple(
                prior_decisions_by_family.get(family, ())
                if prior_decisions_by_family
                else ()
            ),
            downstream_artifacts=tuple(downstream_artifacts),
            review_state=(
                "historical_rule_approved"
                if _text(row["mapping_status"]) == "approved" and not binding_reasons
                else "requires_review"
            ),
            queue_record_sha256="0" * 64,
        )
        if binding_reasons:
            provisional = provisional.model_copy(
                update={
                    "proposed_target_scope_id": None,
                    "competing_candidate_scope_ids": (),
                }
            )
        records.append(
            provisional.model_copy(
                update={
                    "queue_record_sha256": _review_record_hash(provisional)
                }
            )
        )

    unseen_families = sorted((set(source_groups) - set(mapping_rows)) | drifted_families)
    common_row = next(iter(mapping_rows.values()))
    for family in unseen_families:
        family_rows = source_groups[family]
        grouping_columns = [
            "category_normalized",
            "description_normalized",
            "controlled_unit",
            "work_action",
            "costbook_version",
            "source_artifact_sha256",
        ]
        for _, group in family_rows.groupby(grouping_columns, sort=True, dropna=False):
            unit = _single_source_value(group, "controlled_unit")
            action = _single_source_value(group, "work_action")
            version = _single_source_value(group, "costbook_version")
            upstream_hash = _single_source_value(group, "source_artifact_sha256")
            label = _single_source_value(group, "category_normalized")
            description = _single_source_value(group, "description_normalized")
            component, grain, source_from, source_to, normalization = (
                _source_family_semantics(
                    group,
                    controlled_unit=unit,
                    bridge_kind="unseen_requires_review",
                )
            )
            reasons = ["unseen_source_binding_requires_review"]
            prior = mapping_rows.get(family)
            if prior is None:
                reasons.append("unseen_source_family_requires_review")
            else:
                comparisons = {
                    "unit": (unit, _text(prior["controlled_unit"])),
                    "action": (action, _text(prior["work_action"])),
                    "version": (version, _text(prior["source_costbook_version"])),
                    "hash": (upstream_hash, _text(prior["source_workbook_sha256"])),
                }
                reasons.extend(
                    f"unseen_source_{name}_requires_review"
                    for name, (actual, expected) in comparisons.items()
                    if actual != expected
                )
                if len(group) != int(_text(prior["source_row_count"])):
                    reasons.append("source_row_count_drift_requires_review")
                if _source_record_ids_sha256(group["source_record_id"]) != _text(
                    prior["source_record_ids_sha256"]
                ):
                    reasons.append("source_record_set_drift_requires_review")
            category_key = "unseen_" + hashlib.sha256(
                label.encode("utf-8")
            ).hexdigest()
            mapping_from = date.fromisoformat(_text(common_row["effective_from"]))
            mapping_to_text = _text(common_row["effective_to"])
            provisional = ScopeFamilyReviewRecordV2(
                source_namespace=_text(common_row["source_system"]),
                source_family_key=family,
                source_family_label=label,
                source_description=description,
                source_category_key=category_key,
                source_variant_key=_variant_key_values(
                    family=family,
                    unit=unit,
                    action=action,
                    source_version=version,
                    source_hash=upstream_hash,
                ),
                controlled_unit=unit,
                work_action=action,
                component_kind=component,
                financial_grain=grain,
                unit_bridge_status="unseen_requires_review",
                action_bridge_status="unseen_requires_review",
                grain_bridge_kind="unseen_requires_review",
                source_effective_from=source_from,
                source_effective_to=source_to,
                effective_from=mapping_from,
                effective_to=(
                    date.fromisoformat(mapping_to_text)
                    if mapping_to_text
                    else date(9999, 12, 31)
                ),
                normalization_eligibility=normalization,
                source_costbook_version=version,
                source_artifact_sha256=upstream_hash,
                source_adapter_sha256=str(actual_source_rows_sha256),
                source_record_ids_sha256=_source_record_ids_sha256(
                    group["source_record_id"]
                ),
                source_row_count=len(group),
                target_catalog_version=_text(common_row["target_scope_catalog_version"]),
                target_catalog_sha256=str(actual_target_catalog_sha256),
                proposed_target_scope_id=None,
                competing_candidate_scope_ids=(),
                match_features=("no_candidate_generation_for_unseen_binding",),
                reason_codes=tuple(reasons),
                prior_decision_ids=tuple(
                    prior_decisions_by_family.get(family, ())
                    if prior_decisions_by_family
                    else ()
                ),
                downstream_artifacts=tuple(downstream_artifacts),
                review_state="requires_review",
                queue_record_sha256="0" * 64,
            )
            records.append(
                provisional.model_copy(
                    update={
                        "queue_record_sha256": _review_record_hash(provisional)
                    }
                )
            )
    ordered_records = sorted(
        records, key=lambda item: (item.source_family_key, item.source_variant_key)
    )
    keys = [(item.source_family_key, item.source_variant_key) for item in ordered_records]
    if len(keys) != len(set(keys)):
        raise ScopeGovernanceError("review queue contains duplicate source bindings")
    return tuple(ordered_records)


def validate_review_record_integrity(
    record: ScopeFamilyReviewRecordV2 | Mapping[str, Any],
) -> ScopeFamilyReviewRecordV2:
    validated = (
        record
        if isinstance(record, ScopeFamilyReviewRecordV2)
        else ScopeFamilyReviewRecordV2.model_validate(record)
    )
    if validated.queue_record_sha256 != _review_record_hash(validated):
        raise ScopeGovernanceError("review record SHA-256 does not match content")
    return validated


def review_queue_jsonl_bytes(records: Iterable[ScopeFamilyReviewRecordV2]) -> bytes:
    """Serialize local reviewer records in deterministic family order."""

    validated = sorted(
        (validate_review_record_integrity(record) for record in records),
        key=lambda record: (record.source_family_key, record.source_variant_key),
    )
    return b"".join(
        (
            json.dumps(
                record.model_dump(mode="json"),
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        for record in validated
    )


def finalize_scope_decision(payload: Mapping[str, Any]) -> ScopeDecisionV2:
    """Validate and content-hash one append-only decision payload."""

    provisional = ScopeDecisionV2.model_validate(
        {**payload, "decision_sha256": "0" * 64}
    )
    return provisional.model_copy(
        update={
            "decision_sha256": _canonical_hash(
                provisional, exclude="decision_sha256"
            )
        }
    )


def validate_scope_decision_integrity(
    decision: ScopeDecisionV2 | Mapping[str, Any],
) -> ScopeDecisionV2:
    validated = (
        decision
        if isinstance(decision, ScopeDecisionV2)
        else ScopeDecisionV2.model_validate(decision)
    )
    if validated.decision_sha256 != _canonical_hash(
        validated, exclude="decision_sha256"
    ):
        raise ScopeGovernanceError("decision SHA-256 does not match content")
    return validated


def load_scope_decision_ledger_v2(
    path: str | Path = DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    *,
    trusted_decision_set_sha256: str,
) -> tuple[ScopeDecisionV2, ...]:
    """Load the private ledger only when its set matches external trust."""

    trusted_current = str(trusted_decision_set_sha256).strip().casefold()
    if not _SHA256_RE.fullmatch(trusted_current):
        raise ScopeGovernanceError(
            "trusted current scope decision-set SHA-256 is invalid"
        )
    ledger_path = Path(path)
    if not ledger_path.is_file():
        if trusted_current != EMPTY_SCOPE_DECISION_SET_SHA256:
            raise ScopeGovernanceError(
                "scope decision ledger is missing for the trusted current "
                "decision set"
            )
        return ()
    decisions: list[ScopeDecisionV2] = []
    for line_number, line in enumerate(
        ledger_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            decisions.append(
                validate_scope_decision_integrity(
                    ScopeDecisionV2.model_validate_json(line)
                )
            )
        except ValueError as exc:
            raise ScopeGovernanceError(
                f"invalid append-only v2 decision at line {line_number}"
            ) from exc
    if len({item.decision_id for item in decisions}) != len(decisions):
        raise ScopeGovernanceError(
            "append-only v2 decision ledger repeats a decision ID"
        )
    if _decision_set_hash(decisions) != trusted_current:
        raise ScopeGovernanceError(
            "scope decision ledger contradicts the trusted current decision set"
        )
    return tuple(decisions)


def validate_scope_state_ledger_binding_v2(
    state: Mapping[str, Any],
    *,
    ledger_path: str | Path = DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    trusted_decision_set_sha256: str,
) -> tuple[ScopeDecisionV2, ...]:
    """Verify that aggregate tracked state exactly binds the private ledger."""

    ledger_state = state.get("decision_ledger")
    inputs = state.get("input_artifacts")
    if not isinstance(ledger_state, Mapping) or not isinstance(inputs, Mapping):
        raise ScopeGovernanceError("scope governance state lacks ledger binding")
    resolved_path = Path(ledger_path)
    decisions = load_scope_decision_ledger_v2(
        resolved_path,
        trusted_decision_set_sha256=trusted_decision_set_sha256,
    )
    raw = resolved_path.read_bytes() if resolved_path.is_file() else b""
    actual_sha256 = hashlib.sha256(raw).hexdigest() if raw else None
    actual_set_sha256 = _decision_set_hash(decisions)
    expected = {
        "decision_count": len(decisions),
        "decision_set_sha256": actual_set_sha256,
        "byte_count": len(raw),
    }
    mismatches = sorted(
        name for name, value in expected.items() if ledger_state.get(name) != value
    )
    if inputs.get("decision_ledger_sha256") != actual_sha256:
        mismatches.append("decision_ledger_sha256")
    if mismatches:
        raise ScopeGovernanceError(
            "scope governance state is stale relative to private v2 ledger: "
            + ", ".join(sorted(set(mismatches)))
        )
    return decisions


def _queue_hash(records: Iterable[ScopeFamilyReviewRecordV2]) -> str:
    return hashlib.sha256(review_queue_jsonl_bytes(records)).hexdigest()


def _decision_set_hash(decisions: Iterable[ScopeDecisionV2]) -> str:
    hashes = sorted(decision.decision_sha256 for decision in decisions)
    return hashlib.sha256("\n".join(hashes).encode("utf-8")).hexdigest()


def validate_scope_governance_contract(
    path: str | Path = DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH,
) -> Mapping[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScopeGovernanceError("scope governance contract is unreadable") from exc
    if payload.get("contract_version") != SCOPE_GOVERNANCE_CONTRACT_VERSION:
        raise ScopeGovernanceError("unsupported scope governance contract")
    graph = payload.get("downstream_dependency_graph")
    if not isinstance(graph, dict) or not all(
        isinstance(key, str)
        and isinstance(value, list)
        and all(isinstance(item, str) for item in value)
        for key, value in graph.items()
    ):
        raise ScopeGovernanceError("invalid downstream dependency graph")
    return payload


def dependent_artifacts(
    roots: Iterable[str],
    *,
    dependency_graph: Mapping[str, Iterable[str]],
) -> tuple[str, ...]:
    """Return the exact deterministic transitive invalidation closure."""

    pending = list(sorted(set(roots)))
    visited: set[str] = set()
    affected: set[str] = set()
    while pending:
        current = pending.pop(0)
        if current in visited:
            continue
        visited.add(current)
        children = sorted(set(dependency_graph.get(current, ())))
        affected.update(children)
        pending.extend(child for child in children if child not in visited)
    return tuple(sorted(affected))


def _immutable_approval_conflicts(
    record: ScopeFamilyReviewRecordV2,
    decision: ScopeDecisionV2,
) -> tuple[str, ...]:
    conflicts: list[str] = []
    if record.unit_bridge_status != "exact":
        conflicts.append("immutable_unit_bridge_not_exact")
    if record.action_bridge_status != "compatible":
        conflicts.append("immutable_action_bridge_not_compatible")
    if record.grain_bridge_kind != "direct_unit":
        conflicts.append("immutable_grain_bridge_not_direct")
    if record.review_state == "requires_review" and not record.competing_candidate_scope_ids:
        conflicts.append("unseen_or_stale_binding_has_no_governed_candidates")
    if not decision.compatibility.exact_mapping_compatible:
        conflicts.append("reviewer_compatibility_not_exact")
    return tuple(sorted(conflicts))


def audit_scope_decision_bindings_v2(
    queue: Iterable[ScopeFamilyReviewRecordV2],
    decisions: Iterable[ScopeDecisionV2 | Mapping[str, Any]],
) -> dict[str, tuple[str, ...]]:
    """Return deterministic binding failures without activating any decision.

    This audit is intentionally separate from compilation so aggregate public
    governance state can count stale final decisions while keeping them fully
    inactive. Invalid decision hashes and duplicate decision IDs remain fatal
    ledger errors rather than reportable binding drift.
    """

    queue_records = tuple(validate_review_record_integrity(record) for record in queue)
    queue_by_key = {
        (record.source_family_key, record.source_variant_key): record
        for record in queue_records
    }
    if len(queue_by_key) != len(queue_records):
        raise ScopeGovernanceError("review queue repeats an exact source binding")
    validated = tuple(validate_scope_decision_integrity(item) for item in decisions)
    if len({item.decision_id for item in validated}) != len(validated):
        raise ScopeGovernanceError("decision IDs must be unique and append-only")

    family_keys = {record.source_family_key for record in queue_records}
    findings: dict[str, tuple[str, ...]] = {}
    for decision in sorted(validated, key=lambda item: item.decision_id):
        reasons: list[str] = []
        key = (decision.source_family_key, decision.source_variant_key)
        record = queue_by_key.get(key)
        if record is None:
            reasons.append(
                "unseen_source_variant_requires_review"
                if decision.source_family_key in family_keys
                else "unseen_source_family_requires_review"
            )
        else:
            binding_pairs = {
                "queue_record_sha256": (
                    decision.queue_record_sha256,
                    record.queue_record_sha256,
                ),
                "source_costbook_version": (
                    decision.source_costbook_version,
                    record.source_costbook_version,
                ),
                "source_artifact_sha256": (
                    decision.source_artifact_sha256,
                    record.source_artifact_sha256,
                ),
                "source_adapter_sha256": (
                    decision.source_adapter_sha256,
                    record.source_adapter_sha256,
                ),
                "target_catalog_version": (
                    decision.target_catalog_version,
                    record.target_catalog_version,
                ),
                "target_catalog_sha256": (
                    decision.target_catalog_sha256,
                    record.target_catalog_sha256,
                ),
            }
            reasons.extend(
                f"stale_{name}_requires_review"
                for name, (actual, expected) in binding_pairs.items()
                if actual != expected
            )
            if (
                decision.effective_from < record.effective_from
                or decision.effective_to > record.effective_to
            ):
                reasons.append("decision_effective_window_outside_governed_binding")
            if (
                decision.target_scope_id
                and decision.disposition
                is not ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE
                and decision.target_scope_id
                not in record.competing_candidate_scope_ids
            ):
                reasons.append("target_outside_exact_governed_candidates")
            if decision.disposition is ScopeDisposition.APPROVE:
                reasons.extend(_immutable_approval_conflicts(record, decision))
        if reasons:
            findings[decision.decision_id] = tuple(sorted(set(reasons)))
    return dict(sorted(findings.items()))


def compile_scope_decisions_v2(
    queue: Iterable[ScopeFamilyReviewRecordV2],
    decisions: Iterable[ScopeDecisionV2 | Mapping[str, Any]],
    *,
    as_of: datetime,
    trusted_decision_set_sha256: str,
    previous_decision_set_sha256: str | None = None,
    previous_decisions: Iterable[ScopeDecisionV2 | Mapping[str, Any]] | None = None,
    dependency_graph: Mapping[str, Iterable[str]] | None = None,
) -> ScopeDecisionCompilationV2:
    """Compile only the independently trusted append-only decision set."""

    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ScopeGovernanceError("compilation as_of must be timezone-aware")
    trusted_current = str(trusted_decision_set_sha256).strip().casefold()
    if not _SHA256_RE.fullmatch(trusted_current):
        raise ScopeGovernanceError(
            "trusted current scope decision-set SHA-256 is invalid"
        )
    timestamp = as_of.astimezone(timezone.utc)
    queue_records = tuple(validate_review_record_integrity(record) for record in queue)
    queue_by_key = {
        (record.source_family_key, record.source_variant_key): record
        for record in queue_records
    }
    if len(queue_by_key) != len(queue_records):
        raise ScopeGovernanceError("review queue repeats an exact source binding")
    validated = tuple(validate_scope_decision_integrity(item) for item in decisions)
    if len({item.decision_id for item in validated}) != len(validated):
        raise ScopeGovernanceError("decision IDs must be unique and append-only")
    ordered = tuple(sorted(validated, key=lambda item: (item.reviewed_at, item.decision_id)))

    prior_hash: str | None = None
    if previous_decisions is not None:
        prior = tuple(
            validate_scope_decision_integrity(item) for item in previous_decisions
        )
        if len({item.decision_id for item in prior}) != len(prior):
            raise ScopeGovernanceError("previous decision IDs are duplicated")
        prior_hash = _decision_set_hash(prior)
        if (
            previous_decision_set_sha256 is not None
            and previous_decision_set_sha256 != prior_hash
        ):
            raise ScopeGovernanceError("previous decision-set hash does not match ledger")
        current_by_id = {item.decision_id: item.decision_sha256 for item in ordered}
        removed_or_rewritten = sorted(
            item.decision_id
            for item in prior
            if current_by_id.get(item.decision_id) != item.decision_sha256
        )
        if removed_or_rewritten:
            raise ScopeGovernanceError(
                "append-only history removed or rewrote decisions: "
                + ", ".join(removed_or_rewritten)
            )
    elif previous_decision_set_sha256 is not None:
        raise ScopeGovernanceError(
            "previous decision-set hash requires the complete prior ledger"
        )

    status: dict[str, str] = {}
    status_reasons: dict[str, tuple[str, ...]] = {}
    decisions_by_binding: dict[
        tuple[str, str], list[ScopeDecisionV2]
    ] = {}
    by_id: dict[str, ScopeDecisionV2] = {}
    record_by_decision: dict[str, ScopeFamilyReviewRecordV2] = {}
    for decision in ordered:
        decision_key = (decision.source_family_key, decision.source_variant_key)
        record = queue_by_key.get(decision_key)
        if record is None:
            family_exists = any(
                family == decision.source_family_key for family, _ in queue_by_key
            )
            reason = (
                "unseen source_variant_key requires review queue entry"
                if family_exists
                else "unseen source family requires review queue entry"
            )
            raise ScopeGovernanceError(reason)
        binding_pairs = {
            "source_variant_key": (decision.source_variant_key, record.source_variant_key),
            "queue_record_sha256": (
                decision.queue_record_sha256,
                record.queue_record_sha256,
            ),
            "source_costbook_version": (
                decision.source_costbook_version,
                record.source_costbook_version,
            ),
            "source_artifact_sha256": (
                decision.source_artifact_sha256,
                record.source_artifact_sha256,
            ),
            "source_adapter_sha256": (
                decision.source_adapter_sha256,
                record.source_adapter_sha256,
            ),
            "target_catalog_version": (
                decision.target_catalog_version,
                record.target_catalog_version,
            ),
            "target_catalog_sha256": (
                decision.target_catalog_sha256,
                record.target_catalog_sha256,
            ),
        }
        mismatches = sorted(
            name for name, (actual, expected) in binding_pairs.items() if actual != expected
        )
        if mismatches:
            raise ScopeGovernanceError(
                "stale or changed source decision binding: " + ", ".join(mismatches)
            )
        if (
            decision.effective_from < record.effective_from
            or decision.effective_to > record.effective_to
        ):
            raise ScopeGovernanceError("decision exceeds governed effective window")
        if decision.target_scope_id and decision.disposition is not ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE:
            if decision.target_scope_id not in record.competing_candidate_scope_ids:
                raise ScopeGovernanceError("decision target is outside exact governed candidates")
        if decision.disposition is ScopeDisposition.APPROVE:
            immutable_conflicts = _immutable_approval_conflicts(record, decision)
            if immutable_conflicts:
                raise ScopeGovernanceError(
                    "approve contradicts immutable queue compatibility: "
                    + ", ".join(immutable_conflicts)
                )

        prior_binding_decisions = decisions_by_binding.get(decision_key, [])
        overlapping = [
            item
            for item in prior_binding_decisions
            if not (
                item.effective_to < decision.effective_from
                or decision.effective_to < item.effective_from
            )
        ]
        if overlapping:
            latest_overlap = overlapping[-1]
            if decision.supersedes_decision_id != latest_overlap.decision_id:
                raise ScopeGovernanceError("conflicting active decision lacks supersession")
        if decision.supersedes_decision_id is not None:
            referenced = by_id.get(decision.supersedes_decision_id)
            if referenced is None or (
                referenced.source_family_key,
                referenced.source_variant_key,
            ) != decision_key:
                raise ScopeGovernanceError("supersession lineage is missing or cross-family")
        decisions_by_binding.setdefault(decision_key, []).append(decision)
        by_id[decision.decision_id] = decision
        if decision.reviewed_at > timestamp:
            status[decision.decision_id] = "future_reviewed"
            status_reasons[decision.decision_id] = (
                "future_reviewed_decision_inactive",
            )
        elif decision.effective_from > timestamp.date():
            status[decision.decision_id] = "future_effective"
            status_reasons[decision.decision_id] = (
                "future_effective_decision_inactive",
            )
        elif decision.effective_to < timestamp.date():
            status[decision.decision_id] = "expired"
            status_reasons[decision.decision_id] = (
                "expired_decision_inactive",
            )
        else:
            status[decision.decision_id] = "active"
            status_reasons[decision.decision_id] = ()
        record_by_decision[decision.decision_id] = record

    # A successor changes historical status only after it has been reviewed and
    # its governed window has commenced. Future-reviewed/effective decisions
    # therefore cannot suppress the decision that is active today. Once a
    # successor commences, supersession remains durable after its own expiry;
    # an older decision never silently resurfaces without an explicit rollback.
    for decision in ordered:
        predecessor_id = decision.supersedes_decision_id
        if (
            predecessor_id is None
            or decision.reviewed_at > timestamp
            or decision.effective_from > timestamp.date()
        ):
            continue
        status[predecessor_id] = (
            "rolled_back"
            if decision.rollback_of_decision_id == predecessor_id
            else "superseded"
        )
        status_reasons[predecessor_id] = (
            "explicitly_rolled_back_by_successor"
            if decision.rollback_of_decision_id == predecessor_id
            else "explicitly_superseded_by_successor",
        )

    for decision_key, binding_decisions in decisions_by_binding.items():
        active_ids = [
            item.decision_id
            for item in binding_decisions
            if status[item.decision_id] == "active"
        ]
        if len(active_ids) > 1:
            raise ScopeGovernanceError(
                "conflicting active decisions remain after supersession: "
                + ", ".join(active_ids)
            )

    compiled: list[CompiledDecisionV2] = []
    active_exact: dict[str, str] = {}
    active_bindings: dict[str, ActiveExactBindingV2] = {}
    components: dict[str, str] = {}
    assemblies: dict[str, str] = {}
    queue_hash = _queue_hash(queue_records)
    for decision in ordered:
        record = record_by_decision[decision.decision_id]
        binding_id = record.queue_record_sha256
        relationship = "none"
        pooling = False
        if decision.disposition is ScopeDisposition.APPROVE:
            relationship = "exact_mapping"
            pooling = status[decision.decision_id] == "active"
            if pooling:
                assert decision.target_scope_id is not None
                active_exact[binding_id] = decision.target_scope_id
                active_bindings[binding_id] = ActiveExactBindingV2(
                    decision_id=decision.decision_id,
                    decision_sha256=decision.decision_sha256,
                    compilation_queue_sha256=queue_hash,
                    source_family_key=decision.source_family_key,
                    source_variant_key=decision.source_variant_key,
                    queue_record_sha256=decision.queue_record_sha256,
                    controlled_unit=record.controlled_unit,
                    work_action=record.work_action,
                    effective_from=decision.effective_from,
                    effective_to=decision.effective_to,
                    source_costbook_version=decision.source_costbook_version,
                    source_artifact_sha256=decision.source_artifact_sha256,
                    source_adapter_sha256=decision.source_adapter_sha256,
                    target_catalog_version=decision.target_catalog_version,
                    target_catalog_sha256=decision.target_catalog_sha256,
                    target_scope_id=decision.target_scope_id,
                )
        elif decision.disposition is ScopeDisposition.COMPONENT_OF:
            relationship = "component_relationship"
            if status[decision.decision_id] == "active":
                assert decision.target_scope_id is not None
                components[binding_id] = decision.target_scope_id
        elif decision.disposition is ScopeDisposition.ASSEMBLY_CANDIDATE:
            relationship = "assembly_candidate"
            if status[decision.decision_id] == "active":
                assert decision.target_scope_id is not None
                assemblies[binding_id] = decision.target_scope_id
        elif decision.disposition is ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE:
            relationship = "new_scope_candidate"
        compiled.append(
            CompiledDecisionV2(
                decision_id=decision.decision_id,
                source_family_key=decision.source_family_key,
                source_variant_key=decision.source_variant_key,
                queue_record_sha256=decision.queue_record_sha256,
                disposition=decision.disposition,
                target_scope_id=decision.target_scope_id,
                effective_from=decision.effective_from,
                effective_to=decision.effective_to,
                source_costbook_version=decision.source_costbook_version,
                source_artifact_sha256=decision.source_artifact_sha256,
                source_adapter_sha256=decision.source_adapter_sha256,
                target_catalog_version=decision.target_catalog_version,
                target_catalog_sha256=decision.target_catalog_sha256,
                supersedes_decision_id=decision.supersedes_decision_id,
                rollback_of_decision_id=decision.rollback_of_decision_id,
                derived_status=status[decision.decision_id],
                reason_codes=status_reasons[decision.decision_id],
                relationship_kind=relationship,
                cross_source_pooling_eligible=pooling,
                reviewed_decision=decision,
            )
        )

    decision_set_hash = _decision_set_hash(ordered)
    if decision_set_hash != trusted_current:
        raise ScopeGovernanceError(
            "scope compilation contradicts the trusted current decision set"
        )
    governed_graph = _normalize_dependency_graph(
        validate_scope_governance_contract()["downstream_dependency_graph"]
    )
    if dependency_graph is not None and (
        _normalize_dependency_graph(dependency_graph) != governed_graph
    ):
        raise ScopeGovernanceError(
            "compilation requires the governed dependency graph"
        )
    graph = governed_graph
    invalidated: tuple[str, ...] = ()
    if prior_hash is not None and prior_hash != decision_set_hash:
        invalidated = dependent_artifacts(
            ("scope_decisions_v2",), dependency_graph=graph
        )
    provisional = ScopeDecisionCompilationV2.model_construct(
        as_of=timestamp,
        queue_sha256=queue_hash,
        decision_set_sha256=decision_set_hash,
        previous_decision_set_sha256=prior_hash,
        dependency_graph_sha256=_dependency_graph_hash(graph),
        compilation_sha256="0" * 64,
        decisions=tuple(compiled),
        active_exact_mappings=dict(sorted(active_exact.items())),
        active_exact_bindings=dict(sorted(active_bindings.items())),
        component_relationships=dict(sorted(components.items())),
        assembly_candidates=dict(sorted(assemblies.items())),
        downstream_dependency_graph=graph,
        invalidated_downstream_artifacts=invalidated,
    )
    payload = provisional.model_dump(mode="json")
    payload["compilation_sha256"] = _scope_compilation_hash(provisional)
    return ScopeDecisionCompilationV2.model_validate(
        payload,
        context={
            "trusted_previous_decision_set_sha256": prior_hash,
            "trusted_decision_set_sha256": trusted_current,
        },
    )


def scope_compilation_json_bytes(
    compilation: ScopeDecisionCompilationV2,
) -> bytes:
    """Serialize one private compilation deterministically without losing audit IDs."""

    return (
        json.dumps(
            compilation.model_dump(mode="json"),
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def resolve_family_binding_v2(
    record: ScopeFamilyReviewRecordV2,
    compilation: ScopeDecisionCompilationV2,
    *,
    source_variant_key: str,
    source_costbook_version: str,
    source_artifact_sha256: str,
    controlled_unit: str,
    work_action: str,
    trusted_previous_decision_set_sha256: str | None,
    trusted_decision_set_sha256: str,
) -> FamilyResolutionV2:
    """Resolve only an exact active binding; every drift dimension fails closed."""

    record = validate_review_record_integrity(record)
    try:
        compilation = ScopeDecisionCompilationV2.model_validate(
            compilation.model_dump(mode="json"),
            context={
                "trusted_previous_decision_set_sha256": (
                    trusted_previous_decision_set_sha256
                ),
                "trusted_decision_set_sha256": trusted_decision_set_sha256,
            },
        )
    except (ValidationError, ValueError, TypeError) as exc:
        raise ScopeGovernanceError(
            "scope compilation integrity validation failed"
        ) from exc
    reasons: list[str] = []
    if source_variant_key != record.source_variant_key:
        reasons.append("unseen_source_variant_requires_review")
    if source_costbook_version != record.source_costbook_version:
        reasons.append("unseen_source_version_requires_review")
    if source_artifact_sha256 != record.source_artifact_sha256:
        reasons.append("stale_source_hash_requires_review")
    if controlled_unit != record.controlled_unit:
        reasons.append("unseen_source_unit_requires_review")
    if work_action != record.work_action:
        reasons.append("unseen_source_action_requires_review")
    binding = compilation.active_exact_bindings.get(record.queue_record_sha256)
    target = None if binding is None else binding.target_scope_id
    if binding is None:
        reasons.append("no_active_exact_decision")
    else:
        binding_pairs = {
            "compilation_queue_sha256": (
                binding.compilation_queue_sha256,
                compilation.queue_sha256,
            ),
            "source_family_key": (binding.source_family_key, record.source_family_key),
            "source_variant_key": (binding.source_variant_key, record.source_variant_key),
            "queue_record_sha256": (
                binding.queue_record_sha256,
                record.queue_record_sha256,
            ),
            "controlled_unit": (binding.controlled_unit, record.controlled_unit),
            "work_action": (binding.work_action, record.work_action),
            "source_costbook_version": (
                binding.source_costbook_version,
                record.source_costbook_version,
            ),
            "source_artifact_sha256": (
                binding.source_artifact_sha256,
                record.source_artifact_sha256,
            ),
            "source_adapter_sha256": (
                binding.source_adapter_sha256,
                record.source_adapter_sha256,
            ),
            "target_catalog_version": (
                binding.target_catalog_version,
                record.target_catalog_version,
            ),
            "target_catalog_sha256": (
                binding.target_catalog_sha256,
                record.target_catalog_sha256,
            ),
        }
        reasons.extend(
            f"compiled_{name}_changed_requires_review"
            for name, (actual, expected) in binding_pairs.items()
            if actual != expected
        )
        as_of_date = compilation.as_of.date()
        if not binding.effective_from <= as_of_date <= binding.effective_to:
            reasons.append("compiled_decision_effective_window_inactive")
        if binding.target_scope_id not in record.competing_candidate_scope_ids:
            reasons.append(
                "compiled_target_outside_governed_candidates_requires_review"
            )
    return FamilyResolutionV2(
        source_family_key=record.source_family_key,
        mapped_target_scope_id=target if not reasons else None,
        eligible=not reasons,
        reason_codes=tuple(sorted(reasons)),
    )


def load_quorum_policy(
    path: str | Path = DEFAULT_QUORUM_POLICY_PATH,
) -> PricingEvidenceQuorumPolicy:
    try:
        return PricingEvidenceQuorumPolicy.model_validate_json(
            Path(path).read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        raise ScopeGovernanceError("invalid pricing evidence quorum policy") from exc


def assess_evidence_quorum(
    frame: pd.DataFrame,
    *,
    use: str,
    policy: PricingEvidenceQuorumPolicy | None = None,
) -> QuorumAssessmentV2:
    """Count independent support identifiers; duplicate rows never add support."""

    resolved_policy = policy or load_quorum_policy()
    if use not in resolved_policy.uses:
        raise ScopeGovernanceError(f"unknown quorum use: {use}")
    required = {
        "source_family_id",
        "property_id",
        "project_id",
        "market_id",
        "relationship_kind",
        "independent_support_eligible",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ScopeGovernanceError(f"quorum evidence is missing columns: {missing}")
    eligible_flag = frame["independent_support_eligible"].map(
        lambda value: value is True or str(value).casefold() == "true"
    )
    relationships = frame["relationship_kind"].astype(str).str.casefold()
    allowed_relationships = {item.value for item in EvidenceRelationshipKind}
    unknown_relationships = sorted(
        set(relationships.loc[relationships.ne("")]) - allowed_relationships
    )
    if unknown_relationships:
        raise ScopeGovernanceError(
            f"quorum evidence has unknown relationship kinds: {unknown_relationships}"
        )
    pooling_relationships = {
        EvidenceRelationshipKind.EXACT_MAPPING.value,
        EvidenceRelationshipKind.INDEPENDENT_OBSERVATION.value,
    }
    eligible = frame.loc[
        eligible_flag & relationships.isin(pooling_relationships)
    ].copy()

    def distinct(column: str) -> int:
        values = eligible[column].dropna().astype(str).str.strip()
        return int(values.loc[values.ne("")].nunique())

    counts = {
        "independent_source_families": distinct("source_family_id"),
        "independent_properties": distinct("property_id"),
        "independent_projects": distinct("project_id"),
        "independent_markets": distinct("market_id"),
    }
    threshold = resolved_policy.uses[use]
    comparisons = {
        "source_families": (
            counts["independent_source_families"],
            threshold.minimum_source_families,
        ),
        "properties": (counts["independent_properties"], threshold.minimum_properties),
        "projects": (counts["independent_projects"], threshold.minimum_projects),
        "markets": (counts["independent_markets"], threshold.minimum_markets),
    }
    reasons = tuple(
        sorted(
            f"insufficient_independent_{name}"
            for name, (actual, minimum) in comparisons.items()
            if actual < minimum
        )
    )
    return QuorumAssessmentV2(
        use=use,
        **counts,
        eligible_rows_after_relationship_exclusion=int(len(eligible)),
        quorum_met=not reasons,
        reason_codes=reasons,
    )


__all__ = [
    "CompatibilityResultV2",
    "ActiveExactBindingV2",
    "DEFAULT_SCOPE_DECISION_LEDGER_PATH",
    "EMPTY_SCOPE_DECISION_SET_SHA256",
    "EvidenceRelationshipKind",
    "FamilyResolutionV2",
    "PricingEvidenceQuorumPolicy",
    "QuorumAssessmentV2",
    "ScopeDecisionCompilationV2",
    "ScopeDecisionV2",
    "ScopeDisposition",
    "ScopeFamilyReviewRecordV2",
    "ScopeGovernanceError",
    "SCOPE_DECISION_SET_SHA256_ENV",
    "assess_evidence_quorum",
    "audit_scope_decision_bindings_v2",
    "build_scope_review_queue_v2",
    "compile_scope_decisions_v2",
    "dependent_artifacts",
    "finalize_scope_decision",
    "load_quorum_policy",
    "load_scope_decision_ledger_v2",
    "resolve_family_binding_v2",
    "review_queue_jsonl_bytes",
    "scope_compilation_json_bytes",
    "trusted_scope_decision_set_sha256",
    "validate_review_record_integrity",
    "validate_scope_decision_integrity",
    "validate_scope_governance_contract",
    "validate_scope_state_ledger_binding_v2",
]

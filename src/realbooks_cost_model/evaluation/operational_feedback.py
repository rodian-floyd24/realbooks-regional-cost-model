"""UI-neutral, append-only operational feedback lifecycle.

The lifecycle extends the frozen property-operation record instead of replacing
it.  A private adapter writes only to an explicitly injected local SQLite file;
the public/demo adapter is structurally read-only.  Neither adapter trains a
model, mutates a release, or changes an immutable estimate snapshot.
"""

from __future__ import annotations

import json
import math
import sqlite3
import tempfile
from collections import Counter
from datetime import date, datetime, timezone
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.evaluation.property_operations import (
    OPERATIONAL_SCHEMA_VERSION,
    OperationalLearningStore,
    ProspectiveEstimateRecord,
)
from realbooks_cost_model.external.normalization_v2 import (
    NORMALIZATION_METHOD_VERSION,
)
from realbooks_cost_model.pricing.property_estimator import PropertyEstimate
from realbooks_cost_model.pricing.scope_catalog import (
    DEFAULT_SCOPE_CATALOG_PATH,
    SCOPE_ANOMALY_POLICY_VERSION,
    ScopeCatalog,
    ScopeFeedbackObservation,
    build_scope_feedback_observations,
    load_scope_catalog,
)


FEEDBACK_SCHEMA_VERSION = "operational-feedback.v1"
FEEDBACK_REPORT_VERSION = "operational-feedback-aggregate.v1"
MIN_READY_OUTCOMES = 30
MIN_READY_PROPERTIES = 30
MIN_PUBLIC_AGGREGATE_CELL_N = 5
OVERRIDE_PREFERENCE_WEIGHT = 0.1
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AUTHORITY_MANIFEST_PATH = (
    REPOSITORY_ROOT / "data/manifests/operational_feedback_authority.v1.json"
)
_SHA256_PATTERN = r"^[a-f0-9]{64}$"


def _canonical_json(payload: object) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone")
    return value.astimezone(timezone.utc)


class AdapterMode(StrEnum):
    """Explicit modes accepted by the adapter factory."""

    public_demo = "public_demo"
    private_research = "private_research"


class FinancialComponent(StrEnum):
    labor = "labor"
    material = "material"
    equipment = "equipment"
    permit = "permit"
    labor_and_material = "labor_and_material"
    all_in = "all_in"
    installation = "installation"
    painting = "painting"
    unknown = "unknown"


class FeedbackEventType(StrEnum):
    """Non-interchangeable event stages extending the v5 property store."""

    user_override = "user_override"
    contractor_quote = "contractor_quote"
    accepted_bid = "accepted_bid"
    approved_contract = "approved_contract"
    approved_change_order = "approved_change_order"
    invoice = "invoice"
    receipt_payment = "receipt_payment"
    final_paid = "final_paid"
    project_outcome = "project_outcome"


class FeedbackAmountBasis(StrEnum):
    """Financial basis retained separately from event truth stage."""

    original_scope_line = "original_scope_line"
    original_scope_total = "original_scope_total"
    original_scope_price_change = "original_scope_price_change"
    scope_growth = "scope_growth"
    quantity_growth = "quantity_growth"
    mixed_change = "mixed_change"
    incremental_payment = "incremental_payment"
    cumulative_payment = "cumulative_payment"
    reconciled_total = "reconciled_total"
    status_only = "status_only"


class FeedbackOutcomeStatus(StrEnum):
    open = "open"
    completed = "completed"
    canceled = "canceled"
    not_performed = "not_performed"
    rejected_bid = "rejected_bid"
    partially_performed = "partially_performed"
    disputed = "disputed"
    lost_to_follow_up = "lost_to_follow_up"
    unknown = "unknown"


class ReviewDisposition(StrEnum):
    unreviewed = "unreviewed"
    verified = "verified"
    rejected = "rejected"
    corrected = "corrected"
    deferred = "deferred"


class AnomalyReviewDecision(StrEnum):
    verify = "verify"
    reject = "reject"
    correct = "correct"
    defer = "defer"


class OperationalArtifactBindings(BaseModel):
    """Hash-bound artifacts required to interpret an immutable estimate."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    model_version: str = Field(min_length=1)
    model_sha256: str = Field(pattern=_SHA256_PATTERN)
    policy_version: str = Field(min_length=1)
    policy_sha256: str = Field(pattern=_SHA256_PATTERN)
    release_id: str = Field(min_length=1)
    release_manifest_sha256: str = Field(pattern=_SHA256_PATTERN)
    evaluation_id: str = Field(min_length=1)
    evaluation_sha256: str = Field(pattern=_SHA256_PATTERN)
    mapping_version: str = Field(min_length=1)
    mapping_sha256: str = Field(pattern=_SHA256_PATTERN)
    normalization_version: str = Field(min_length=1)
    normalization_sha256: str = Field(pattern=_SHA256_PATTERN)
    geography_version: str = Field(min_length=1)
    geography_sha256: str = Field(pattern=_SHA256_PATTERN)
    output_contract_version: str = Field(min_length=1)
    output_contract_sha256: str = Field(pattern=_SHA256_PATTERN)
    source_artifact_sha256s: list[str] = Field(min_length=1)

    @field_validator("source_artifact_sha256s")
    @classmethod
    def validate_source_hashes(cls, values: list[str]) -> list[str]:
        normalized = [value.casefold() for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("source artifact hashes must be unique")
        if any(
            len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in normalized
        ):
            raise ValueError("source artifact hashes must be SHA-256 values")
        return sorted(normalized)


class OperationalFeedbackAuthority(BaseModel):
    """Repository-verified authority for one feedback interpretation contract."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    schema_version: Literal["operational-feedback-authority.v1"]
    status: Literal["accepted_research_contract"]
    artifact_bindings: OperationalArtifactBindings
    artifact_paths: dict[str, str]
    source_artifact_paths: list[str]
    scope_catalog_version: str = Field(min_length=1)
    scope_catalog_sha256: str = Field(pattern=_SHA256_PATTERN)
    anomaly_policy_version: Literal["scope-feedback-anomaly-review.v1"]
    manifest_sha256: str = Field(pattern=_SHA256_PATTERN)


def _repository_file(path_text: str) -> Path:
    path = (REPOSITORY_ROOT / path_text).resolve()
    if not path.is_relative_to(REPOSITORY_ROOT.resolve()) or not path.is_file():
        raise ValueError("feedback authority references an unavailable repository file")
    return path


def load_operational_feedback_authority(
    path: str | Path = DEFAULT_AUTHORITY_MANIFEST_PATH,
) -> OperationalFeedbackAuthority:
    """Load the one accepted, hash-verified repository authority manifest."""

    manifest_path = Path(path).resolve()
    if manifest_path != DEFAULT_AUTHORITY_MANIFEST_PATH.resolve():
        raise ValueError("operational feedback authority must use the accepted manifest")
    raw = manifest_path.read_bytes()
    payload = json.loads(raw)
    payload["manifest_sha256"] = sha256(raw).hexdigest()
    authority = OperationalFeedbackAuthority.model_validate(payload)
    required_paths = {
        "model": authority.artifact_bindings.model_sha256,
        "policy": authority.artifact_bindings.policy_sha256,
        "release": authority.artifact_bindings.release_manifest_sha256,
        "evaluation": authority.artifact_bindings.evaluation_sha256,
        "mapping": authority.artifact_bindings.mapping_sha256,
        "normalization": authority.artifact_bindings.normalization_sha256,
        "geography": authority.artifact_bindings.geography_sha256,
        "output_contract": authority.artifact_bindings.output_contract_sha256,
    }
    if set(authority.artifact_paths) != set(required_paths):
        raise ValueError("feedback authority artifact path roles are incomplete")
    for role, expected_hash in required_paths.items():
        actual = sha256(_repository_file(authority.artifact_paths[role]).read_bytes())
        if actual.hexdigest() != expected_hash:
            raise ValueError(f"feedback authority {role} artifact hash mismatch")
    source_hashes = sorted(
        sha256(_repository_file(item).read_bytes()).hexdigest()
        for item in authority.source_artifact_paths
    )
    if source_hashes != authority.artifact_bindings.source_artifact_sha256s:
        raise ValueError("feedback authority source artifact hashes do not match")
    catalog_hash = sha256(DEFAULT_SCOPE_CATALOG_PATH.read_bytes()).hexdigest()
    if (
        authority.scope_catalog_sha256 != catalog_hash
        or authority.scope_catalog_version != load_scope_catalog().version
        or authority.anomaly_policy_version != SCOPE_ANOMALY_POLICY_VERSION
        or authority.artifact_bindings.normalization_version
        != NORMALIZATION_METHOD_VERSION
    ):
        raise ValueError("feedback authority versions do not match accepted contracts")
    return authority


class FeedbackScopeBinding(BaseModel):
    """Controlled original-scope semantics frozen with the estimate."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    line_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    action: str = Field(min_length=1)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    grain: str = Field(min_length=1)
    component: FinancialComponent
    amount_basis: FeedbackAmountBasis

    @model_validator(mode="after")
    def require_original_scope_basis(self) -> "FeedbackScopeBinding":
        if self.amount_basis not in {
            FeedbackAmountBasis.original_scope_line,
            FeedbackAmountBasis.original_scope_total,
        }:
            raise ValueError("estimate scope requires an original-scope amount basis")
        return self


def _frozen_request_inputs(estimate: PropertyEstimate) -> dict[str, object]:
    """Project pricing-affecting request state retained by the frozen response."""

    return {
        "name": estimate.name,
        "property_id": estimate.property_id,
        "project_id": estimate.project_id,
        "property_zip": estimate.property_zip,
        "state": estimate.state,
        "property_square_feet": estimate.property_square_feet,
        "property_year_built": estimate.property_year_built,
        "finish_level": estimate.finish_level,
        "estimate_mode": estimate.estimate_mode.value,
        "inspection_completeness": (
            estimate.contingency_policy.inspection_completeness.value
        ),
        "selected_contingency_rate": estimate.contingency_policy.selected_rate,
        "scope_lines": [
            {
                "line_id": line.line_id,
                "scope_id": line.scope_id,
                "construction_subcategory": line.construction_subcategory,
                "construction_confirmed": line.construction_confirmed,
                "job_type": line.job_type,
                "quantity": line.quantity,
                "unit": line.unit,
                "labor_material_composition": line.labor_material_composition,
                "construction_factor": line.construction_factor,
                "applicable_region_factor": line.applicable_region_factor,
                "region_factor_provenance": line.region_factor_provenance,
                "contingency_rate_override": (
                    line.contingency_rate
                    if not math.isclose(
                        line.contingency_rate,
                        estimate.contingency_policy.selected_rate,
                        rel_tol=1e-9,
                        abs_tol=1e-9,
                    )
                    else None
                ),
                "manual_override_amount": (
                    line.manual_override.override_amount
                    if line.manual_override is not None
                    else None
                ),
                "manual_override_reason": (
                    line.manual_override.reason
                    if line.manual_override is not None
                    else None
                ),
                "notes": line.notes,
            }
            for line in estimate.scope_lines
        ],
    }


def frozen_request_inputs(
    estimate: ProspectiveEstimateRecord,
) -> dict[str, object]:
    """Return the canonical request projection for lifecycle capture."""

    frozen = PropertyEstimate.model_validate(estimate.original_estimate_snapshot)
    return _frozen_request_inputs(frozen)


class ImmutableEstimateBinding(BaseModel):
    """Private lifecycle envelope around the existing frozen estimate record."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    schema_version: Literal["operational-feedback.v1"] = FEEDBACK_SCHEMA_VERSION
    snapshot_version: int = Field(default=1, ge=1)
    tenant_id: str = Field(min_length=1)
    account_id: str | None = Field(default=None, min_length=1)
    request_id: str = Field(min_length=1)
    calculation_id: str = Field(min_length=1)
    estimate: ProspectiveEstimateRecord
    request_inputs: dict[str, object]
    serving_mode: str = Field(min_length=1)
    result_status: str = Field(min_length=1)
    model_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    served_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    user_entered_amount: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    scopes: list[FeedbackScopeBinding] = Field(min_length=1)
    artifact_bindings: OperationalArtifactBindings
    market_basis_id: str = Field(min_length=1)
    time_normalization_basis: str = Field(min_length=1)
    currency: str = Field(min_length=3, max_length=3)
    trust_label: str = Field(min_length=1)
    head_role: str = Field(min_length=1)
    head_class: str = Field(min_length=1)
    head_decision: str = Field(min_length=1)
    head_blockers: list[str] = Field(default_factory=list)
    component_eligible: bool
    assumptions: list[str] = Field(default_factory=list)
    privacy_classification: str = Field(min_length=1)
    created_at: datetime
    fingerprint_sha256: str | None = Field(default=None, pattern=_SHA256_PATTERN)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        currency = value.upper()
        if not currency.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return currency

    @model_validator(mode="after")
    def validate_snapshot(self) -> "ImmutableEstimateBinding":
        self.created_at = _aware(self.created_at, "created_at")
        if not self.request_inputs:
            raise ValueError("request_inputs cannot be empty")
        if not self.privacy_classification.casefold().startswith(
            ("private", "restricted")
        ):
            raise ValueError("operational estimate binding must be privately classified")
        if self.created_at < self.estimate.recorded_at:
            raise ValueError("estimate lifecycle binding predates the frozen estimate")
        frozen_estimate = PropertyEstimate.model_validate(
            self.estimate.original_estimate_snapshot
        )
        authority = load_operational_feedback_authority()
        if self.artifact_bindings != authority.artifact_bindings:
            raise ValueError("artifact bindings do not match the accepted authority")
        version_pairs = {
            "model": (
                self.artifact_bindings.model_version,
                self.estimate.versions.median_artifact_version,
            ),
            "policy": (
                self.artifact_bindings.policy_version,
                self.estimate.versions.pricing_policy_version,
            ),
            "release": (
                self.artifact_bindings.release_id,
                self.estimate.versions.contract_version,
            ),
            "mapping": (
                self.artifact_bindings.mapping_version,
                self.estimate.versions.taxonomy_version,
            ),
            "geography": (
                self.artifact_bindings.geography_version,
                self.estimate.versions.geographic_adjustment_version,
            ),
            "output contract": (
                self.artifact_bindings.output_contract_version,
                self.estimate.versions.schema_version,
            ),
        }
        for label, (observed, expected_version) in version_pairs.items():
            if observed != expected_version:
                raise ValueError(
                    f"{label} version does not match the frozen estimate contract"
                )
        if self.request_inputs != _frozen_request_inputs(frozen_estimate):
            raise ValueError("request_inputs do not match the frozen estimate request")
        frozen_served_amount = frozen_estimate.final_planning_allowance
        frozen_model_amount = sum(
            (
                line.manual_override.original_resolved_amount
                if line.manual_override is not None
                else line.effective_scope_allowance
            )
            * (1 + line.contingency_rate)
            for line in frozen_estimate.scope_lines
        )
        if self.model_amount is not None and (
            not math.isclose(
                self.model_amount,
                float(frozen_model_amount),
                rel_tol=1e-9,
                abs_tol=0.01,
            )
        ):
            raise ValueError("model_amount must match the untouched system result")
        if self.served_amount is not None and not math.isclose(
            self.served_amount,
            float(frozen_served_amount),
            rel_tol=1e-9,
            abs_tol=0.01,
        ):
            raise ValueError("served_amount must match the immutable served result")
        has_request_time_override = any(
            line.manual_override is not None for line in frozen_estimate.scope_lines
        )
        if has_request_time_override:
            if self.user_entered_amount is None or not math.isclose(
                self.user_entered_amount,
                float(frozen_served_amount),
                rel_tol=1e-9,
                abs_tol=0.01,
            ):
                raise ValueError(
                    "request-time override must remain separate from model_amount"
                )
        elif self.user_entered_amount is not None:
            raise ValueError(
                "user_entered_amount requires an override in the immutable estimate"
            )
        line_ids = [scope.line_id for scope in self.scopes]
        if len(line_ids) != len(set(line_ids)):
            raise ValueError("scope line bindings must be unique")
        frozen_lines = {
            line.line_id: (line.scope_id, line.quantity, line.unit)
            for line in self.estimate.scope_lines
        }
        if set(line_ids) != set(frozen_lines):
            raise ValueError("scope bindings must cover every frozen estimate line")
        if line_ids != list(frozen_lines):
            raise ValueError("scope bindings must preserve frozen estimate line order")
        for scope in self.scopes:
            frozen = frozen_lines[scope.line_id]
            if (
                scope.scope_id != frozen[0]
                or not math.isclose(
                    scope.quantity, frozen[1], rel_tol=1e-9, abs_tol=1e-9
                )
                or scope.unit.casefold() != frozen[2].casefold()
            ):
                raise ValueError("scope binding does not match the frozen estimate")
            catalog_entry = load_scope_catalog().get(scope.scope_id)
            try:
                expected_component = FinancialComponent(
                    catalog_entry.cost_composition
                )
            except ValueError:
                expected_component = FinancialComponent.unknown
            if (
                scope.variant != catalog_entry.operation
                or scope.action != catalog_entry.work_action
                or scope.grain != "scope_line"
                or scope.component != expected_component
                or scope.amount_basis != FeedbackAmountBasis.original_scope_line
            ):
                raise ValueError(
                    "scope semantics do not match the accepted scope catalog"
                )
        expected = sha256(self.canonical_snapshot_bytes()).hexdigest()
        if self.fingerprint_sha256 is None:
            self.fingerprint_sha256 = expected
        elif self.fingerprint_sha256 != expected:
            raise ValueError("estimate fingerprint does not match immutable snapshot bytes")
        return self

    def canonical_snapshot_bytes(self) -> bytes:
        """Return the only bytes used for the immutable snapshot fingerprint."""

        payload = self.model_dump(mode="json", exclude={"fingerprint_sha256"})
        return _canonical_json(payload)

    @classmethod
    def capture(cls, **values: object) -> "ImmutableEstimateBinding":
        """Validate and fingerprint one existing prospective estimate."""

        return cls.model_validate(values)


def review_interpretation_fields(
    binding: ImmutableEstimateBinding,
    authority: OperationalFeedbackAuthority | None = None,
) -> dict[str, str]:
    """Return the exact authority fields every evidence decision must bind."""

    selected = authority or load_operational_feedback_authority()
    return {
        "authority_manifest_sha256": selected.manifest_sha256,
        "anomaly_policy_version": selected.anomaly_policy_version,
        "scope_catalog_version": selected.scope_catalog_version,
        "scope_catalog_sha256": selected.scope_catalog_sha256,
        "mapping_version": binding.artifact_bindings.mapping_version,
        "mapping_sha256": binding.artifact_bindings.mapping_sha256,
        "normalization_version": binding.artifact_bindings.normalization_version,
        "normalization_sha256": binding.artifact_bindings.normalization_sha256,
    }


class FeedbackLineAllocation(BaseModel):
    """Explicit original-scope allocation for a project-total financial event."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    line_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    action: str = Field(min_length=1)
    grain: Literal["scope_line"] = "scope_line"
    component: FinancialComponent
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    original_scope_amount: float = Field(ge=0, allow_inf_nan=False)


class FeedbackEvent(BaseModel):
    """One immutable, typed lifecycle event in optimistic stream order."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    event_schema_version: Literal["operational-feedback.v1"] = FEEDBACK_SCHEMA_VERSION
    event_id: str = Field(min_length=1)
    event_type: FeedbackEventType
    stream_version: int = Field(ge=1)
    estimate_id: str = Field(min_length=1)
    estimate_snapshot_version: int = Field(ge=1)
    estimate_fingerprint: str = Field(pattern=_SHA256_PATTERN)
    tenant_id: str = Field(min_length=1)
    account_id: str | None = Field(default=None, min_length=1)
    property_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    calculation_id: str = Field(min_length=1)
    line_id: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    action: str = Field(min_length=1)
    grain: str = Field(min_length=1)
    component: FinancialComponent
    amount: float | None = Field(default=None, allow_inf_nan=False)
    currency: str = Field(min_length=3, max_length=3)
    amount_basis: FeedbackAmountBasis
    original_scope_allocations: list[FeedbackLineAllocation] = Field(
        default_factory=list
    )
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: str | None = Field(default=None, min_length=1)
    market_basis_id: str = Field(min_length=1)
    time_normalization_basis: str = Field(min_length=1)
    effective_at: datetime
    recorded_at: datetime
    document_id: str | None = Field(default=None, min_length=1)
    document_reference: str | None = Field(default=None, min_length=1)
    document_sha256: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    reviewer_decision: ReviewDisposition = ReviewDisposition.unreviewed
    reviewed_at: datetime | None = None
    rationale: str | None = Field(default=None, max_length=2000)
    related_event_id: str | None = Field(default=None, min_length=1)
    supersedes_event_id: str | None = Field(default=None, min_length=1)
    outcome_status: FeedbackOutcomeStatus | None = None
    original_scope_price_change_amount: float = Field(default=0, allow_inf_nan=False)
    scope_growth_amount: float = Field(default=0, ge=0, allow_inf_nan=False)
    quantity_growth_amount: float = Field(default=0, ge=0, allow_inf_nan=False)
    is_synthetic: bool = False

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        currency = value.upper()
        if not currency.isalpha():
            raise ValueError("currency must be a three-letter alphabetic code")
        return currency

    @model_validator(mode="after")
    def validate_event(self) -> "FeedbackEvent":
        self.effective_at = _aware(self.effective_at, "effective_at")
        self.recorded_at = _aware(self.recorded_at, "recorded_at")
        if self.recorded_at < self.effective_at:
            raise ValueError("recorded_at cannot predate effective_at")
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("quantity and unit must be supplied together")
        document_fields = (
            self.document_id,
            self.document_reference,
            self.document_sha256,
        )
        if any(value is not None for value in document_fields) and not all(
            value is not None for value in document_fields
        ):
            raise ValueError("document ID, reference, and hash must be supplied together")
        if self.reviewer_decision != ReviewDisposition.unreviewed or self.reviewed_at:
            raise ValueError("review decisions belong in append-only EvidenceReview records")
        allowed_event_types = {
            FeedbackEventType.user_override,
            FeedbackEventType.contractor_quote,
            FeedbackEventType.accepted_bid,
            FeedbackEventType.approved_contract,
            FeedbackEventType.approved_change_order,
            FeedbackEventType.invoice,
            FeedbackEventType.receipt_payment,
            FeedbackEventType.final_paid,
            FeedbackEventType.project_outcome,
        }
        if self.event_type not in allowed_event_types:
            raise ValueError("event type is not part of the governed feedback lifecycle")
        if self.event_type == FeedbackEventType.project_outcome:
            if self.amount is not None or self.amount_basis != FeedbackAmountBasis.status_only:
                raise ValueError("project outcomes are status-only events")
            if self.outcome_status is None:
                raise ValueError("project outcome requires an explicit outcome status")
        else:
            if self.amount is None:
                raise ValueError("financial lifecycle events require an amount")
            if (
                self.event_type != FeedbackEventType.approved_change_order
                and self.amount <= 0
            ):
                raise ValueError("financial lifecycle events require a positive amount")
            if self.outcome_status not in {None, FeedbackOutcomeStatus.completed}:
                raise ValueError("financial events cannot carry a censoring status")
        if self.event_type == FeedbackEventType.user_override:
            if not self.rationale:
                raise ValueError("user override requires a rationale")
        elif self.event_type != FeedbackEventType.project_outcome and not all(document_fields):
            raise ValueError("documented financial stages require complete document lineage")
        if self.event_type == FeedbackEventType.approved_change_order:
            nonzero_parts = sum(
                not math.isclose(value, 0.0, abs_tol=0.01)
                for value in (
                    self.original_scope_price_change_amount,
                    self.scope_growth_amount,
                    self.quantity_growth_amount,
                )
            )
            if nonzero_parts == 0:
                raise ValueError("change order requires at least one nonzero variance class")
            if not math.isclose(
                float(self.amount),
                self.original_scope_price_change_amount
                + self.scope_growth_amount
                + self.quantity_growth_amount,
                rel_tol=1e-9,
                abs_tol=0.01,
            ):
                raise ValueError("change-order amount must reconcile its three variance classes")
            expected_basis = (
                FeedbackAmountBasis.mixed_change
                if nonzero_parts > 1
                else FeedbackAmountBasis.scope_growth
                if self.scope_growth_amount > 0
                else FeedbackAmountBasis.quantity_growth
                if self.quantity_growth_amount > 0
                else FeedbackAmountBasis.original_scope_price_change
            )
            if self.amount_basis != expected_basis:
                raise ValueError(
                    "change-order amount basis must identify its governed variance class"
                )
        elif any(
            value != 0
            for value in (
                self.original_scope_price_change_amount,
                self.scope_growth_amount,
                self.quantity_growth_amount,
            )
        ):
            raise ValueError("variance-class amounts belong only to approved change orders")
        if self.event_type == FeedbackEventType.receipt_payment and self.amount_basis not in {
            FeedbackAmountBasis.incremental_payment,
            FeedbackAmountBasis.cumulative_payment,
        }:
            raise ValueError("receipt/payment requires an incremental or cumulative basis")
        original_scope_stages = {
            FeedbackEventType.user_override,
            FeedbackEventType.contractor_quote,
            FeedbackEventType.accepted_bid,
            FeedbackEventType.approved_contract,
            FeedbackEventType.invoice,
            FeedbackEventType.final_paid,
        }
        allowed_original_bases = {
            FeedbackAmountBasis.original_scope_line,
            FeedbackAmountBasis.original_scope_total,
        }
        if self.event_type in {
            FeedbackEventType.invoice,
            FeedbackEventType.final_paid,
        }:
            allowed_original_bases.add(FeedbackAmountBasis.reconciled_total)
        if (
            self.event_type in original_scope_stages
            and self.amount_basis not in allowed_original_bases
        ):
            raise ValueError("financial stage must retain an original-scope amount basis")
        if (
            self.event_type in original_scope_stages
            and self.amount_basis == FeedbackAmountBasis.original_scope_line
            and (self.quantity is None or self.unit is None)
        ):
            raise ValueError("original-scope line events require quantity and unit")
        total_basis = self.amount_basis in {
            FeedbackAmountBasis.original_scope_total,
            FeedbackAmountBasis.reconciled_total,
        }
        if total_basis:
            if not self.original_scope_allocations:
                raise ValueError(
                    "project-total events require original-scope line allocations"
                )
            allocation_ids = [
                allocation.line_id for allocation in self.original_scope_allocations
            ]
            if len(allocation_ids) != len(set(allocation_ids)):
                raise ValueError("original-scope allocation line IDs must be unique")
            allocation_total = sum(
                item.original_scope_amount
                for item in self.original_scope_allocations
            )
            if (
                self.amount_basis == FeedbackAmountBasis.original_scope_total
                and self.amount is not None
                and not math.isclose(
                    allocation_total,
                    self.amount,
                    rel_tol=1e-9,
                    abs_tol=0.01,
                )
            ):
                raise ValueError(
                    "original-scope allocations must reconcile the total amount"
                )
        elif self.original_scope_allocations:
            raise ValueError("line allocations belong only to project-total events")
        return self

    def canonical_event_bytes(self) -> bytes:
        return _canonical_json(self.model_dump(mode="json"))

    @property
    def payload_sha256(self) -> str:
        return sha256(self.canonical_event_bytes()).hexdigest()


class EvidenceReview(BaseModel):
    """Hash-bound append-only eligibility/anomaly decision."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    review_schema_version: Literal["operational-feedback.v1"] = FEEDBACK_SCHEMA_VERSION
    decision_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    estimate_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    account_id: str | None = Field(default=None, min_length=1)
    decision_version: int = Field(ge=1)
    disposition: ReviewDisposition
    reviewer_identity_token: str = Field(min_length=1)
    reviewed_at: datetime
    recorded_at: datetime
    rationale: str = Field(min_length=1, max_length=2000)
    event_payload_sha256: str = Field(pattern=_SHA256_PATTERN)
    evidence_sha256s: list[str]
    anomaly_decision: AnomalyReviewDecision
    authority_manifest_sha256: str = Field(pattern=_SHA256_PATTERN)
    anomaly_policy_version: Literal["scope-feedback-anomaly-review.v1"]
    scope_catalog_version: str = Field(min_length=1)
    scope_catalog_sha256: str = Field(pattern=_SHA256_PATTERN)
    mapping_version: str = Field(min_length=1)
    mapping_sha256: str = Field(pattern=_SHA256_PATTERN)
    normalization_version: str = Field(min_length=1)
    normalization_sha256: str = Field(pattern=_SHA256_PATTERN)
    supersedes_decision_id: str | None = Field(default=None, min_length=1)

    @field_validator("evidence_sha256s")
    @classmethod
    def validate_hashes(cls, values: list[str]) -> list[str]:
        normalized = sorted(value.casefold() for value in values)
        if len(normalized) != len(set(normalized)):
            raise ValueError("review evidence hashes must be unique")
        if any(
            len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in normalized
        ):
            raise ValueError("review evidence hashes must be SHA-256 values")
        return normalized

    @model_validator(mode="after")
    def validate_review(self) -> "EvidenceReview":
        self.reviewed_at = _aware(self.reviewed_at, "reviewed_at")
        self.recorded_at = _aware(self.recorded_at, "recorded_at")
        if self.recorded_at < self.reviewed_at:
            raise ValueError("review recorded_at cannot predate reviewed_at")
        expected = {
            ReviewDisposition.verified: AnomalyReviewDecision.verify,
            ReviewDisposition.rejected: AnomalyReviewDecision.reject,
            ReviewDisposition.corrected: AnomalyReviewDecision.correct,
            ReviewDisposition.deferred: AnomalyReviewDecision.defer,
        }
        if self.disposition == ReviewDisposition.unreviewed:
            raise ValueError("unreviewed is not an appendable review decision")
        if expected[self.disposition] != self.anomaly_decision:
            raise ValueError("review disposition and anomaly decision must agree")
        return self

    def canonical_review_bytes(self) -> bytes:
        return _canonical_json(self.model_dump(mode="json"))


@runtime_checkable
class OperationalFeedbackAdapter(Protocol):
    """UI-independent persistence boundary used by any caller."""

    writable: bool

    def append_estimate(
        self, binding: ImmutableEstimateBinding, *, expected_version: int
    ) -> ImmutableEstimateBinding: ...

    def append_event(
        self, event: FeedbackEvent, *, expected_version: int
    ) -> FeedbackEvent: ...

    def append_review(
        self, review: EvidenceReview, *, expected_version: int
    ) -> EvidenceReview: ...

    def get_estimate(self, estimate_id: str) -> ImmutableEstimateBinding: ...

    def list_events(self, estimate_id: str) -> list[FeedbackEvent]: ...

    def list_reviews(self, event_id: str) -> list[EvidenceReview]: ...

    def aggregate_report(self, *, as_of: date) -> dict[str, object]: ...


def _empty_aggregate_report(*, as_of: date) -> dict[str, object]:
    return {
        "report_version": FEEDBACK_REPORT_VERSION,
        "as_of": as_of.isoformat(),
        "status": "NOT_READY",
        "eligible_reviewed_final_paid": 0,
        "learning_weight_total": 0.0,
        "manual_override_preference_weight_total": 0.0,
        "by_truth_stage": {},
        "by_censoring_state": {},
        "by_compatibility": {"compatible": 0, "incompatible": 0},
        "by_review_state": {},
        "by_anomaly_disposition": {},
        "independent_support": {
            "properties": 0,
            "projects": 0,
            "scopes": 0,
            "markets": 0,
        },
        "date_coverage": {"first": None, "last": None, "calendar_days": 0},
        "date_coverage_suppressed": False,
        "financial_totals": {
            "original_scope_price_changes": 0.0,
            "approved_scope_growth": 0.0,
            "approved_quantity_growth": 0.0,
            "eligible_original_scope_final_paid": 0.0,
        },
        "financial_support": {
            "change_order_projects": 0,
            "eligible_final_paid_projects": 0,
        },
        "financial_totals_suppressed": False,
        "minimum_public_aggregate_cell_n": MIN_PUBLIC_AGGREGATE_CELL_N,
        "minimum_ready_outcomes": MIN_READY_OUTCOMES,
        "minimum_ready_properties": MIN_READY_PROPERTIES,
        "anomaly_policy_version": SCOPE_ANOMALY_POLICY_VERSION,
        "automatic_training_or_promotion": False,
        "private_identifiers_included": False,
    }


def validate_privacy_safe_aggregate(
    payload: dict[str, object], *, as_of: date
) -> dict[str, object]:
    """Fail closed unless a lifecycle aggregate uses only public count fields."""

    required = set(_empty_aggregate_report(as_of=as_of))
    extra = set(payload) - required
    missing = required - set(payload)
    if extra or missing:
        raise ValueError(
            "operational feedback aggregate violates the public allowlist: "
            f"missing={sorted(missing)}, extra={sorted(extra)}"
        )
    if payload.get("as_of") != as_of.isoformat():
        raise ValueError("operational feedback aggregate as_of does not match report")
    if payload.get("private_identifiers_included") is not False:
        raise ValueError("operational feedback aggregate cannot include private identifiers")
    if payload.get("automatic_training_or_promotion") is not False:
        raise ValueError("aggregate reporting cannot authorize training or promotion")
    if payload.get("report_version") != FEEDBACK_REPORT_VERSION:
        raise ValueError("operational feedback aggregate report version is invalid")
    if payload.get("anomaly_policy_version") != SCOPE_ANOMALY_POLICY_VERSION:
        raise ValueError("operational feedback anomaly policy is not governed")
    if payload.get("status") not in {"NOT_READY", "HUMAN_APPROVAL_REQUIRED"}:
        raise ValueError("operational feedback aggregate status is invalid")
    count_fields = (
        "eligible_reviewed_final_paid",
        "minimum_public_aggregate_cell_n",
        "minimum_ready_outcomes",
        "minimum_ready_properties",
    )
    if any(
        not isinstance(payload.get(field), int)
        or isinstance(payload.get(field), bool)
        or int(payload[field]) < 0
        for field in count_fields
    ):
        raise ValueError("aggregate count fields must be nonnegative integers")
    weight_fields = (
        "learning_weight_total",
        "manual_override_preference_weight_total",
    )
    if any(
        not isinstance(payload.get(field), (int, float))
        or isinstance(payload.get(field), bool)
        or not math.isfinite(float(payload[field]))
        or float(payload[field]) < 0
        for field in weight_fields
    ):
        raise ValueError("aggregate weights must be finite and nonnegative")
    controlled_keys = {
        "by_truth_stage": {item.value for item in FeedbackEventType},
        "by_censoring_state": {item.value for item in FeedbackOutcomeStatus},
        "by_compatibility": {"compatible", "incompatible"},
        "by_review_state": {item.value for item in ReviewDisposition},
        "by_anomaly_disposition": {
            "flagged_pending_review",
            "unreviewed",
            "verified",
            "rejected",
            "corrected",
            "deferred",
        },
    }
    for field, keys in controlled_keys.items():
        values = payload.get(field)
        if not isinstance(values, dict) or not set(values).issubset(keys):
            raise ValueError(f"{field} contains a non-allowlisted aggregate key")
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in values.values()
        ):
            raise ValueError(f"{field} values must be nonnegative integer counts")
    exact_nested = {
        "independent_support": {"properties", "projects", "scopes", "markets"},
        "date_coverage": {"first", "last", "calendar_days"},
        "financial_totals": {
            "original_scope_price_changes",
            "approved_scope_growth",
            "approved_quantity_growth",
            "eligible_original_scope_final_paid",
        },
        "financial_support": {
            "change_order_projects",
            "eligible_final_paid_projects",
        },
    }
    for field, keys in exact_nested.items():
        values = payload.get(field)
        if not isinstance(values, dict) or set(values) != keys:
            raise ValueError(f"{field} does not match the public aggregate contract")
    support = payload["independent_support"]
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 0
        for value in support.values()
    ):
        raise ValueError("independent support values must be nonnegative counts")
    financial_support = payload["financial_support"]
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 0
        for value in financial_support.values()
    ):
        raise ValueError("financial support values must be nonnegative counts")
    coverage = payload["date_coverage"]
    if (
        not isinstance(coverage["calendar_days"], int)
        or isinstance(coverage["calendar_days"], bool)
        or coverage["calendar_days"] < 0
    ):
        raise ValueError("calendar_days must be a nonnegative integer")
    for field in ("first", "last"):
        value = coverage[field]
        if value is not None:
            try:
                date.fromisoformat(str(value))
            except ValueError as exc:
                raise ValueError("date coverage values must be ISO dates") from exc
    totals = payload["financial_totals"]
    if any(
        value is not None
        and (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(float(value))
        )
        for value in totals.values()
    ):
        raise ValueError("financial totals must be suppressed or finite aggregates")
    nonnegative_total_fields = (
        "approved_scope_growth",
        "approved_quantity_growth",
        "eligible_original_scope_final_paid",
    )
    if any(
        totals[field] is not None and float(totals[field]) < 0
        for field in nonnegative_total_fields
    ):
        raise ValueError("growth and final-paid totals must be nonnegative")
    if not isinstance(payload.get("financial_totals_suppressed"), bool):
        raise ValueError("financial total suppression status must be boolean")
    if not isinstance(payload.get("date_coverage_suppressed"), bool):
        raise ValueError("date coverage suppression status must be boolean")
    totals_suppressed = bool(payload["financial_totals_suppressed"])
    if totals_suppressed != any(value is None for value in totals.values()):
        raise ValueError("financial total values do not match suppression status")
    if payload["minimum_public_aggregate_cell_n"] != MIN_PUBLIC_AGGREGATE_CELL_N:
        raise ValueError("public aggregate cell threshold is not governed")
    if (
        payload["minimum_ready_outcomes"] != MIN_READY_OUTCOMES
        or payload["minimum_ready_properties"] != MIN_READY_PROPERTIES
    ):
        raise ValueError("readiness thresholds are not governed")
    eligible_count = int(payload["eligible_reviewed_final_paid"])
    final_count = int(
        payload["by_truth_stage"].get(FeedbackEventType.final_paid.value, 0)
    )
    change_count = int(
        payload["by_truth_stage"].get(
            FeedbackEventType.approved_change_order.value, 0
        )
    )
    compatible_count = sum(int(value) for value in payload["by_compatibility"].values())
    if compatible_count != final_count:
        raise ValueError("compatibility counts must reconcile final-paid events")
    if sum(int(value) for value in payload["by_review_state"].values()) != final_count:
        raise ValueError("review counts must reconcile final-paid events")
    if (
        sum(int(value) for value in payload["by_anomaly_disposition"].values())
        != final_count
    ):
        raise ValueError("anomaly counts must reconcile final-paid events")
    if eligible_count > int(payload["by_compatibility"].get("compatible", 0)):
        raise ValueError("eligible truth cannot exceed compatible final-paid events")
    if eligible_count > int(
        payload["by_censoring_state"].get(
            FeedbackOutcomeStatus.completed.value, 0
        )
    ):
        raise ValueError("eligible truth requires explicit completed outcomes")
    if int(
        payload["by_censoring_state"].get(
            FeedbackOutcomeStatus.completed.value, 0
        )
    ) > int(
        payload["by_truth_stage"].get(
            FeedbackEventType.project_outcome.value, 0
        )
    ):
        raise ValueError("completed counts require explicit project-outcome events")
    if eligible_count > int(
        payload["by_review_state"].get(ReviewDisposition.verified.value, 0)
    ) or eligible_count > int(
        payload["by_anomaly_disposition"].get(
            ReviewDisposition.verified.value, 0
        )
    ):
        raise ValueError("eligible truth exceeds verified review counts")
    if (
        int(support["properties"]) > eligible_count
        or int(support["projects"]) > eligible_count
        or int(support["markets"]) > eligible_count
        or (
            eligible_count > 0
            and (
                int(support["projects"]) == 0
                or int(support["scopes"]) == 0
                or int(support["markets"]) == 0
            )
        )
        or (eligible_count == 0 and int(support["scopes"]) != 0)
    ):
        raise ValueError("independent support is inconsistent with eligible truth")
    if (
        int(financial_support["eligible_final_paid_projects"])
        != int(support["projects"])
        or int(financial_support["change_order_projects"]) > change_count
        or (
            change_count > 0
            and int(financial_support["change_order_projects"]) == 0
        )
    ):
        raise ValueError("financial cell support is inconsistent with event counts")
    if not math.isclose(
        float(payload["learning_weight_total"]),
        float(eligible_count),
        rel_tol=1e-9,
        abs_tol=1e-9,
    ):
        raise ValueError("learning weight must equal eligible reviewed truth")
    expected_status = (
        "HUMAN_APPROVAL_REQUIRED"
        if eligible_count >= MIN_READY_OUTCOMES
        and int(support["properties"]) >= MIN_READY_PROPERTIES
        else "NOT_READY"
    )
    if payload["status"] != expected_status:
        raise ValueError("aggregate status is inconsistent with readiness thresholds")
    expected_empty_coverage = {
        "first": None,
        "last": None,
        "calendar_days": 0,
    }
    if payload["date_coverage_suppressed"] and coverage != {
        "first": None,
        "last": None,
        "calendar_days": 0,
    }:
        raise ValueError("suppressed date coverage cannot contain date values")
    if eligible_count == 0 and coverage != expected_empty_coverage:
        raise ValueError("zero eligible outcomes cannot report date coverage")
    if eligible_count == 0 and totals["eligible_original_scope_final_paid"] != 0:
        raise ValueError("zero eligible outcomes cannot report a financial total")
    if (
        eligible_count > 0
        and totals["eligible_original_scope_final_paid"] is not None
        and float(totals["eligible_original_scope_final_paid"]) <= 0
    ):
        raise ValueError("exposed eligible final-paid total must be positive")
    if change_count == 0 and any(
        totals[field] != 0
        for field in (
            "original_scope_price_changes",
            "approved_scope_growth",
            "approved_quantity_growth",
        )
    ):
        raise ValueError("zero change-order cells cannot report financial totals")
    if eligible_count > 0 and not payload["date_coverage_suppressed"]:
        if coverage["first"] is None or coverage["last"] is None:
            raise ValueError("unsuppressed eligible outcomes require date coverage")
        expected_days = (
            date.fromisoformat(str(coverage["last"]))
            - date.fromisoformat(str(coverage["first"]))
        ).days + 1
        if coverage["calendar_days"] != expected_days or expected_days <= 0:
            raise ValueError("date coverage does not reconcile")
    if (
        int(financial_support["eligible_final_paid_projects"])
        < MIN_PUBLIC_AGGREGATE_CELL_N
    ):
        if eligible_count > 0:
            if (
                totals["eligible_original_scope_final_paid"] is not None
                or payload["date_coverage_suppressed"] is not True
                or coverage != expected_empty_coverage
            ):
                raise ValueError(
                    "small eligible cells must suppress financial and date coverage"
                )
    if (
        int(financial_support["change_order_projects"])
        < MIN_PUBLIC_AGGREGATE_CELL_N
        and change_count > 0
        and any(
            totals[field] is not None
            for field in (
                "original_scope_price_changes",
                "approved_scope_growth",
                "approved_quantity_growth",
            )
        )
    ):
        raise ValueError("small change-order cells must suppress financial totals")
    for field in ("first", "last"):
        if (
            coverage[field] is not None
            and date.fromisoformat(str(coverage[field])) > as_of
        ):
            raise ValueError("date coverage cannot exceed the report as_of date")
    return {key: payload[key] for key in sorted(payload)}


class ReadOnlyOperationalFeedbackAdapter:
    """Public/demo adapter whose type exposes no write-capable fallback."""

    writable = False

    @staticmethod
    def _deny() -> None:
        raise PermissionError("public/demo operational feedback is read-only")

    def append_estimate(
        self, binding: ImmutableEstimateBinding, *, expected_version: int
    ) -> ImmutableEstimateBinding:
        self._deny()

    def append_event(
        self, event: FeedbackEvent, *, expected_version: int
    ) -> FeedbackEvent:
        self._deny()

    def append_review(
        self, review: EvidenceReview, *, expected_version: int
    ) -> EvidenceReview:
        self._deny()

    def get_estimate(self, estimate_id: str) -> ImmutableEstimateBinding:
        raise KeyError(estimate_id)

    def list_events(self, estimate_id: str) -> list[FeedbackEvent]:
        return []

    def list_reviews(self, event_id: str) -> list[EvidenceReview]:
        return []

    def aggregate_report(self, *, as_of: date) -> dict[str, object]:
        return _empty_aggregate_report(as_of=as_of)


class LocalPrivateOperationalFeedbackAdapter:
    """Explicit local/private adapter sharing the v5 operational SQLite store."""

    writable = True

    def __init__(
        self,
        path: str | Path,
        *,
        tenant_id: str,
        account_id: str | None,
        authority: OperationalFeedbackAuthority | None = None,
    ) -> None:
        if not tenant_id.strip():
            raise ValueError("private adapter requires an authenticated tenant")
        if account_id is not None and not account_id.strip():
            raise ValueError("private adapter account context cannot be blank")
        accepted_authority = load_operational_feedback_authority()
        if authority is not None and authority != accepted_authority:
            raise ValueError("private adapter authority is not the accepted manifest")
        self.tenant_id = tenant_id
        self.account_id = account_id
        self.authority = accepted_authority
        self.path = Path(path)
        self._require_authorized_local_path(self.path)
        self._operations = OperationalLearningStore(self.path)
        with sqlite3.connect(self.path) as connection:
            existing_tables = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            required_feedback_tables = {
                "operational_feedback_migrations",
                "operational_feedback_authority",
                "operational_estimate_bindings",
                "operational_feedback_events",
                "operational_feedback_documents",
                "operational_feedback_reviews",
            }
            if "operational_feedback_migrations" in existing_tables:
                versions = {
                    str(row[0])
                    for row in connection.execute(
                        "SELECT version FROM operational_feedback_migrations"
                    ).fetchall()
                }
                if versions != {FEEDBACK_SCHEMA_VERSION}:
                    raise ValueError(
                        "operational feedback store cannot be silently upgraded: "
                        f"found versions {sorted(versions)}"
                    )
                missing = required_feedback_tables - existing_tables
                if missing:
                    raise ValueError(
                        "operational feedback store is missing governed tables: "
                        f"{sorted(missing)}"
                    )
                authority_row = connection.execute(
                    "SELECT tenant_id, account_id, manifest_sha256, payload_json "
                    "FROM operational_feedback_authority WHERE authority_id=1"
                ).fetchone()
                expected_payload = self.authority.model_dump(mode="json")
                if (
                    authority_row is None
                    or authority_row[0] != self.tenant_id
                    or authority_row[1] != self.account_id
                    or authority_row[2] != self.authority.manifest_sha256
                    or json.loads(authority_row[3]) != expected_payload
                ):
                    raise PermissionError(
                        "private store authority or tenant/account context does not match"
                    )
                return
            partial = (
                required_feedback_tables - {"operational_feedback_migrations"}
            ) & existing_tables
            if partial:
                raise ValueError(
                    "operational feedback tables have no migration record; use a new "
                    "store or an explicit reviewed migration"
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS operational_feedback_migrations(
                    version TEXT PRIMARY KEY, applied_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS operational_feedback_authority(
                    authority_id INTEGER PRIMARY KEY CHECK(authority_id = 1),
                    tenant_id TEXT NOT NULL,
                    account_id TEXT,
                    manifest_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS operational_estimate_bindings(
                    estimate_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    snapshot_sha256 TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    stream_version INTEGER NOT NULL CHECK(stream_version >= 0)
                );
                CREATE TABLE IF NOT EXISTS operational_feedback_events(
                    event_id TEXT PRIMARY KEY,
                    estimate_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    stream_version INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    UNIQUE(estimate_id, stream_version),
                    FOREIGN KEY(estimate_id) REFERENCES operational_estimate_bindings(estimate_id)
                );
                CREATE TABLE IF NOT EXISTS operational_feedback_documents(
                    document_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    document_sha256 TEXT NOT NULL,
                    document_reference TEXT NOT NULL,
                    UNIQUE(tenant_id, document_sha256)
                );
                CREATE TABLE IF NOT EXISTS operational_feedback_reviews(
                    decision_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    decision_version INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    UNIQUE(event_id, decision_version),
                    FOREIGN KEY(event_id) REFERENCES operational_feedback_events(event_id)
                );
                """
            )
            connection.execute(
                "INSERT OR IGNORE INTO operational_feedback_migrations VALUES (?, ?)",
                (FEEDBACK_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )
            connection.execute(
                "INSERT INTO operational_feedback_authority VALUES (1, ?, ?, ?, ?)",
                (
                    self.tenant_id,
                    self.account_id,
                    self.authority.manifest_sha256,
                    json.dumps(
                        self.authority.model_dump(mode="json"), sort_keys=True
                    ),
                ),
            )

    @staticmethod
    def _require_authorized_local_path(path: Path) -> None:
        resolved = path.resolve()
        temp_root = Path(tempfile.gettempdir()).resolve()
        private_output = (REPOSITORY_ROOT / "outputs").resolve()
        if not (
            resolved.is_relative_to(temp_root)
            or resolved.is_relative_to(private_output)
        ):
            raise ValueError(
                "private operational store must be an explicit temporary fixture "
                "or repository outputs/ path"
            )
        if path.suffix.casefold() not in {".sqlite", ".db"}:
            raise ValueError("private operational store must be a SQLite file")

    def append_estimate(
        self, binding: ImmutableEstimateBinding, *, expected_version: int
    ) -> ImmutableEstimateBinding:
        binding = ImmutableEstimateBinding.model_validate(binding.model_dump())
        if (
            binding.tenant_id != self.tenant_id
            or binding.account_id != self.account_id
            or binding.artifact_bindings != self.authority.artifact_bindings
        ):
            raise PermissionError(
                "estimate does not match adapter tenant/account/authority context"
            )
        if expected_version != 0:
            raise ValueError("new estimate expected_version must be zero")
        estimate_id = binding.estimate.operational_estimate_id
        try:
            existing = self.get_estimate(estimate_id)
        except KeyError:
            existing = None
        if existing is not None:
            if (
                existing.canonical_snapshot_bytes()
                == binding.canonical_snapshot_bytes()
            ):
                return existing
            raise ValueError("estimate ID retry has different immutable snapshot bytes")
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            operational_rows = connection.execute(
                "SELECT payload_json FROM operational_estimates"
            ).fetchall()
            existing_estimates = [
                ProspectiveEstimateRecord.model_validate(json.loads(row[0]))
                for row in operational_rows
            ]
            existing_binding_rows = connection.execute(
                "SELECT snapshot_json FROM operational_estimate_bindings"
            ).fetchall()
            existing_bindings = [
                ImmutableEstimateBinding.model_validate(json.loads(row[0]))
                for row in existing_binding_rows
            ]
            if any(
                item.request_id == binding.request_id
                or item.calculation_id == binding.calculation_id
                for item in existing_bindings
            ):
                raise ValueError(
                    "request and calculation IDs must be unique within the private store"
                )
            if binding.estimate.eligible_for_prospective_gates and any(
                item.eligible_for_prospective_gates
                and (
                    (
                        item.property_id == binding.estimate.property_id
                        and item.project_id == binding.estimate.project_id
                    )
                    or item.property_estimate_id
                    == binding.estimate.property_estimate_id
                )
                for item in existing_estimates
            ):
                raise ValueError(
                    "an eligible prospective record already exists for this property/project"
                )
            connection.execute(
                "INSERT INTO operational_estimates VALUES (?, ?, ?, ?, ?)",
                (
                    estimate_id,
                    binding.estimate.project_id,
                    binding.estimate.property_id,
                    binding.estimate.recorded_at.isoformat(),
                    json.dumps(
                        binding.estimate.model_dump(mode="json"), sort_keys=True
                    ),
                ),
            )
            connection.execute(
                "INSERT INTO operational_estimate_bindings VALUES (?, ?, ?, ?, 0)",
                (
                    estimate_id,
                    binding.tenant_id,
                    binding.fingerprint_sha256,
                    binding.canonical_snapshot_bytes().decode("utf-8"),
                ),
            )
        return binding

    def append_event(
        self, event: FeedbackEvent, *, expected_version: int
    ) -> FeedbackEvent:
        event = FeedbackEvent.model_validate(event.model_dump())
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            existing_row = connection.execute(
                "SELECT payload_json FROM operational_feedback_events WHERE event_id=?",
                (event.event_id,),
            ).fetchone()
            if existing_row is not None:
                existing = FeedbackEvent.model_validate(json.loads(existing_row[0]))
                if existing.canonical_event_bytes() == event.canonical_event_bytes():
                    return existing
                raise ValueError("event ID retry has different payload")
            binding = self.get_estimate(event.estimate_id)
            self._validate_event_boundary(event, binding)
            stream_row = connection.execute(
                "SELECT stream_version FROM operational_estimate_bindings WHERE estimate_id=?",
                (event.estimate_id,),
            ).fetchone()
            if stream_row is None:
                raise ValueError("event estimate does not exist")
            current_version = int(stream_row[0])
            if expected_version != current_version:
                raise ValueError(
                    "optimistic version conflict: "
                    f"expected {expected_version}, current {current_version}"
                )
            if event.stream_version != current_version + 1:
                raise ValueError("event stream_version must increment by exactly one")
            existing_events = self.list_events(event.estimate_id)
            self._validate_supersession(event, existing_events)
            self._validate_transition(event, existing_events)
            self._register_document(connection, event)
            payload = event.canonical_event_bytes().decode("utf-8")
            connection.execute(
                "INSERT INTO operational_feedback_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event.event_id,
                    event.estimate_id,
                    event.tenant_id,
                    event.stream_version,
                    event.event_type.value,
                    event.recorded_at.isoformat(),
                    event.payload_sha256,
                    payload,
                ),
            )
            updated = connection.execute(
                "UPDATE operational_estimate_bindings SET stream_version=? "
                "WHERE estimate_id=? AND stream_version=?",
                (event.stream_version, event.estimate_id, current_version),
            )
            if updated.rowcount != 1:
                raise ValueError("optimistic version conflict during event append")
        return event

    def append_review(
        self, review: EvidenceReview, *, expected_version: int
    ) -> EvidenceReview:
        review = EvidenceReview.model_validate(review.model_dump())
        if (
            review.tenant_id != self.tenant_id
            or review.account_id != self.account_id
        ):
            raise PermissionError(
                "review does not match adapter tenant/account context"
            )
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            existing_row = connection.execute(
                "SELECT payload_json FROM operational_feedback_reviews WHERE decision_id=?",
                (review.decision_id,),
            ).fetchone()
            if existing_row is not None:
                existing = EvidenceReview.model_validate(json.loads(existing_row[0]))
                if existing.canonical_review_bytes() == review.canonical_review_bytes():
                    return existing
                raise ValueError("decision ID retry has different payload")
            event_row = connection.execute(
                "SELECT payload_json FROM operational_feedback_events WHERE event_id=?",
                (review.event_id,),
            ).fetchone()
            if event_row is None:
                raise ValueError("review event does not exist")
            event = FeedbackEvent.model_validate(json.loads(event_row[0]))
            if (
                review.estimate_id != event.estimate_id
                or review.tenant_id != event.tenant_id
                or review.account_id != event.account_id
            ):
                raise ValueError(
                    "review tenant/account/estimate boundary does not match event"
                )
            binding = self.get_estimate(event.estimate_id)
            expected_interpretation = review_interpretation_fields(
                binding, self.authority
            )
            if any(
                getattr(review, name) != value
                for name, value in expected_interpretation.items()
            ):
                raise ValueError(
                    "review interpretation does not match the accepted authority"
                )
            if review.event_payload_sha256 != event.payload_sha256:
                raise ValueError("review event payload hash does not match immutable event")
            expected_evidence = [event.document_sha256] if event.document_sha256 else []
            if review.evidence_sha256s != expected_evidence:
                raise ValueError("review evidence hashes do not match event documents")
            if review.reviewed_at < event.recorded_at:
                raise ValueError("review cannot predate the event")
            if any(
                item.supersedes_event_id == event.event_id
                for item in self.list_events(event.estimate_id)
            ):
                raise ValueError("superseded event cannot receive a new review")
            current_reviews = self.list_reviews(event.event_id)
            current_version = max(
                (item.decision_version for item in current_reviews), default=0
            )
            if expected_version != current_version:
                raise ValueError(
                    "optimistic version conflict: "
                    f"expected {expected_version}, current {current_version}"
                )
            if review.decision_version != current_version + 1:
                raise ValueError("decision_version must increment by exactly one")
            if current_version == 0 and review.supersedes_decision_id is not None:
                raise ValueError("first review cannot supersede another decision")
            if current_version > 0:
                latest = current_reviews[-1]
                if review.supersedes_decision_id != latest.decision_id:
                    raise ValueError("new review must supersede the latest decision")
                if (
                    review.reviewed_at < latest.reviewed_at
                    or review.recorded_at < latest.recorded_at
                ):
                    raise ValueError("review decision chronology must be monotonic")
            payload = review.canonical_review_bytes().decode("utf-8")
            connection.execute(
                "INSERT INTO operational_feedback_reviews VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    review.decision_id,
                    review.event_id,
                    review.tenant_id,
                    review.decision_version,
                    review.recorded_at.isoformat(),
                    sha256(review.canonical_review_bytes()).hexdigest(),
                    payload,
                ),
            )
        return review

    def get_estimate(self, estimate_id: str) -> ImmutableEstimateBinding:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT tenant_id, snapshot_sha256, snapshot_json "
                "FROM operational_estimate_bindings "
                "WHERE estimate_id=?",
                (estimate_id,),
            ).fetchone()
        if row is None:
            raise KeyError("operational estimate not found")
        payload = json.loads(row[2])
        payload["fingerprint_sha256"] = row[1]
        binding = ImmutableEstimateBinding.model_validate(payload)
        if binding.tenant_id != row[0] or binding.fingerprint_sha256 != row[1]:
            raise ValueError("stored estimate fingerprint mismatch")
        if (
            binding.tenant_id != self.tenant_id
            or binding.account_id != self.account_id
        ):
            raise PermissionError(
                "estimate is outside the adapter tenant/account context"
            )
        return binding

    def list_events(self, estimate_id: str) -> list[FeedbackEvent]:
        self.get_estimate(estimate_id)
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT tenant_id, stream_version, event_type, payload_sha256, "
                "payload_json FROM operational_feedback_events "
                "WHERE estimate_id=? ORDER BY stream_version",
                (estimate_id,),
            ).fetchall()
        events: list[FeedbackEvent] = []
        for row in rows:
            event = FeedbackEvent.model_validate(json.loads(row[4]))
            if (
                event.estimate_id != estimate_id
                or event.tenant_id != row[0]
                or event.stream_version != row[1]
                or event.event_type.value != row[2]
                or event.payload_sha256 != row[3]
            ):
                raise ValueError("stored event metadata or payload hash mismatch")
            events.append(event)
        return events

    def list_reviews(self, event_id: str) -> list[EvidenceReview]:
        with sqlite3.connect(self.path) as connection:
            event_row = connection.execute(
                "SELECT payload_json FROM operational_feedback_events WHERE event_id=?",
                (event_id,),
            ).fetchone()
            if event_row is None:
                raise KeyError("operational feedback event not found")
            event = FeedbackEvent.model_validate(json.loads(event_row[0]))
            if (
                event.tenant_id != self.tenant_id
                or event.account_id != self.account_id
            ):
                raise PermissionError(
                    "event is outside the adapter tenant/account context"
                )
            rows = connection.execute(
                "SELECT tenant_id, decision_version, payload_sha256, payload_json "
                "FROM operational_feedback_reviews "
                "WHERE event_id=? ORDER BY decision_version",
                (event_id,),
            ).fetchall()
        reviews: list[EvidenceReview] = []
        for row in rows:
            review = EvidenceReview.model_validate(json.loads(row[3]))
            if (
                review.event_id != event_id
                or review.tenant_id != row[0]
                or review.decision_version != row[1]
                or sha256(review.canonical_review_bytes()).hexdigest() != row[2]
            ):
                raise ValueError("stored review metadata or payload hash mismatch")
            reviews.append(review)
        return reviews

    @staticmethod
    def _validate_event_boundary(
        event: FeedbackEvent, binding: ImmutableEstimateBinding
    ) -> None:
        boundary = {
            "tenant": (event.tenant_id, binding.tenant_id),
            "account": (event.account_id, binding.account_id),
            "property": (event.property_id, binding.estimate.property_id),
            "project": (event.project_id, binding.estimate.project_id),
            "calculation": (event.calculation_id, binding.calculation_id),
            "snapshot version": (
                event.estimate_snapshot_version,
                binding.snapshot_version,
            ),
            "fingerprint": (event.estimate_fingerprint, binding.fingerprint_sha256),
            "currency": (event.currency, binding.currency),
            "market basis": (event.market_basis_id, binding.market_basis_id),
            "time normalization basis": (
                event.time_normalization_basis,
                binding.time_normalization_basis,
            ),
        }
        for label, (observed, expected) in boundary.items():
            if observed != expected:
                raise ValueError(f"event {label} does not match immutable estimate")
        if event.effective_at < binding.estimate.recorded_at:
            raise ValueError("event effective time predates immutable estimate capture")
        scopes = {scope.line_id: scope for scope in binding.scopes}
        scope = scopes.get(event.line_id)
        if scope is None:
            raise ValueError("event line does not belong to immutable estimate scope")
        scope_boundary = {
            "scope": (event.scope_id, scope.scope_id),
            "variant": (event.variant, scope.variant),
            "action": (event.action, scope.action),
            "grain": (event.grain, scope.grain),
            "component": (event.component, scope.component),
            "unit": (event.unit, scope.unit),
        }
        for label, (observed, expected) in scope_boundary.items():
            if observed != expected:
                raise ValueError(f"event {label} does not match immutable estimate scope")
        multi_line_total_stages = {
            FeedbackEventType.accepted_bid,
            FeedbackEventType.approved_contract,
            FeedbackEventType.invoice,
            FeedbackEventType.final_paid,
        }
        if (
            len(scopes) > 1
            and event.event_type in multi_line_total_stages
            and event.amount_basis == FeedbackAmountBasis.original_scope_line
        ):
            raise ValueError(
                "multi-line financial completion requires project-total allocations"
            )
        quantity_changed = event.quantity is not None and not math.isclose(
            event.quantity, scope.quantity, rel_tol=1e-9, abs_tol=1e-9
        )
        if quantity_changed:
            if event.event_type != FeedbackEventType.approved_change_order:
                raise ValueError("event quantity does not match immutable estimate scope")
            if event.quantity_growth_amount <= 0:
                raise ValueError(
                    "change-order quantity mismatch requires quantity-growth classification"
                )
        elif (
            event.event_type == FeedbackEventType.approved_change_order
            and event.quantity_growth_amount > 0
        ):
            raise ValueError(
                "quantity-growth classification requires a changed quantity"
            )
        if event.original_scope_allocations:
            allocation_ids = [
                allocation.line_id
                for allocation in event.original_scope_allocations
            ]
            allocations = {
                allocation.line_id: allocation
                for allocation in event.original_scope_allocations
            }
            if set(allocations) != set(scopes):
                raise ValueError(
                    "project-total allocations must cover every immutable scope line"
                )
            if allocation_ids != list(scopes):
                raise ValueError(
                    "project-total allocations must preserve immutable line order"
                )
            for line_id, allocation in allocations.items():
                expected_scope = scopes[line_id]
                if (
                    allocation.scope_id != expected_scope.scope_id
                    or allocation.variant != expected_scope.variant
                    or allocation.action != expected_scope.action
                    or allocation.grain != expected_scope.grain
                    or allocation.component != expected_scope.component
                    or allocation.unit != expected_scope.unit
                    or not math.isclose(
                        allocation.quantity,
                        expected_scope.quantity,
                        rel_tol=1e-9,
                        abs_tol=1e-9,
                    )
                ):
                    raise ValueError(
                        "project-total allocation does not match immutable scope"
                    )

    @staticmethod
    def _active_events(events: list[FeedbackEvent]) -> list[FeedbackEvent]:
        superseded = {
            event.supersedes_event_id
            for event in events
            if event.supersedes_event_id is not None
        }
        return [event for event in events if event.event_id not in superseded]

    @classmethod
    def _validate_supersession(
        cls, event: FeedbackEvent, existing: list[FeedbackEvent]
    ) -> None:
        if event.supersedes_event_id is None:
            return
        by_id = {item.event_id: item for item in existing}
        target = by_id.get(event.supersedes_event_id)
        if target is None:
            raise ValueError("supersession target does not exist")
        if target.event_type != event.event_type:
            raise ValueError("corrections may supersede only the same event type")
        if any(item.supersedes_event_id == target.event_id for item in existing):
            raise ValueError("event has already been superseded")
        active = cls._active_events(existing)
        if any(item.related_event_id == target.event_id for item in active):
            raise ValueError(
                "event with active dependent stages cannot be superseded"
            )
        if event.effective_at < target.effective_at:
            raise ValueError("corrected event cannot predate its superseded event")

    @classmethod
    def _validate_transition(
        cls, event: FeedbackEvent, existing: list[FeedbackEvent]
    ) -> None:
        if existing and event.recorded_at < existing[-1].recorded_at:
            raise ValueError("event stream recorded_at must be monotonic")
        active = [
            item
            for item in cls._active_events(existing)
            if item.event_id != event.supersedes_event_id
        ]
        by_id = {item.event_id: item for item in active}
        terminal = [
            item
            for item in active
            if item.event_type == FeedbackEventType.project_outcome
            and item.outcome_status
            not in {FeedbackOutcomeStatus.open, FeedbackOutcomeStatus.unknown}
        ]
        is_correction = event.supersedes_event_id is not None
        if (
            terminal
            and event.event_type != FeedbackEventType.project_outcome
            and not is_correction
        ):
            raise ValueError("financial event cannot follow a terminal outcome")
        if any(
            item.event_type == FeedbackEventType.final_paid for item in active
        ) and event.event_type != FeedbackEventType.project_outcome and not is_correction:
            raise ValueError("financial event cannot follow final paid")
        unique_active_stages = {
            FeedbackEventType.user_override,
            FeedbackEventType.accepted_bid,
            FeedbackEventType.approved_contract,
            FeedbackEventType.invoice,
            FeedbackEventType.final_paid,
            FeedbackEventType.project_outcome,
        }
        if event.event_type in unique_active_stages and any(
            item.event_type == event.event_type for item in active
        ):
            raise ValueError(
                f"active {event.event_type.value} already exists; append a superseding correction"
            )
        if event.event_type == FeedbackEventType.contractor_quote and any(
            item.event_type
            in {
                FeedbackEventType.accepted_bid,
                FeedbackEventType.approved_contract,
                FeedbackEventType.invoice,
                FeedbackEventType.final_paid,
            }
            for item in active
        ):
            raise ValueError("contractor quote cannot be appended after bid acceptance")

        def require_related(stage: FeedbackEventType, label: str) -> FeedbackEvent:
            related = by_id.get(event.related_event_id or "")
            if related is None or related.event_type != stage:
                raise ValueError(f"{event.event_type.value} requires a linked {label}")
            if related.recorded_at > event.effective_at:
                raise ValueError(f"{event.event_type.value} predates its {label}")
            return related

        def payment_balance(payments: list[FeedbackEvent]) -> float:
            balance = 0.0
            for payment in sorted(payments, key=lambda item: item.stream_version):
                amount = float(payment.amount or 0)
                if payment.amount_basis == FeedbackAmountBasis.incremental_payment:
                    balance += amount
                else:
                    if amount + 0.01 < balance:
                        raise ValueError("cumulative payment balance cannot decrease")
                    balance = amount
            return balance

        if event.event_type == FeedbackEventType.accepted_bid:
            quote = require_related(
                FeedbackEventType.contractor_quote, "contractor quote"
            )
            if any(
                value != expected
                for value, expected in (
                    (event.amount, quote.amount),
                    (event.currency, quote.currency),
                    (event.amount_basis, quote.amount_basis),
                    (
                        event.original_scope_allocations,
                        quote.original_scope_allocations,
                    ),
                    (event.line_id, quote.line_id),
                    (event.scope_id, quote.scope_id),
                )
            ):
                raise ValueError(
                    "accepted bid must preserve its contractor quote terms"
                )
        elif event.event_type == FeedbackEventType.approved_contract:
            bid = require_related(FeedbackEventType.accepted_bid, "accepted bid")
            if (
                event.line_id != bid.line_id
                or event.scope_id != bid.scope_id
                or event.amount_basis != bid.amount_basis
            ):
                raise ValueError(
                    "approved contract must preserve accepted-bid scope and basis"
                )
        elif event.event_type == FeedbackEventType.approved_change_order:
            contract = require_related(
                FeedbackEventType.approved_contract, "approved contract"
            )
            if (
                event.amount_basis
                == FeedbackAmountBasis.original_scope_price_change
                and contract.amount_basis
                == FeedbackAmountBasis.original_scope_line
                and (
                    event.line_id != contract.line_id
                    or event.scope_id != contract.scope_id
                )
            ):
                raise ValueError(
                    "original price change must preserve approved-contract scope"
                )
            if any(
                item.event_type
                in {
                    FeedbackEventType.invoice,
                    FeedbackEventType.receipt_payment,
                    FeedbackEventType.final_paid,
                }
                for item in active
            ):
                raise ValueError("approved change order must predate invoice and payment")
        elif event.event_type == FeedbackEventType.invoice:
            contract = require_related(
                FeedbackEventType.approved_contract, "approved contract"
            )
            if (
                event.line_id != contract.line_id
                or event.scope_id != contract.scope_id
            ):
                raise ValueError("invoice must preserve approved-contract scope")
            change_orders = [
                item
                for item in active
                if item.event_type == FeedbackEventType.approved_change_order
                and item.related_event_id == contract.event_id
            ]
            expected_original_scope = float(contract.amount or 0) + sum(
                item.original_scope_price_change_amount for item in change_orders
            )
            contract_allocations = (
                {
                    item.line_id: item.original_scope_amount
                    for item in contract.original_scope_allocations
                }
                if contract.original_scope_allocations
                else {contract.line_id: float(contract.amount or 0)}
            )
            expected_line_allocations = dict(contract_allocations)
            for change in change_orders:
                expected_line_allocations[change.line_id] = (
                    expected_line_allocations.get(change.line_id, 0.0)
                    + change.original_scope_price_change_amount
                )
            expected_total = expected_original_scope + sum(
                item.scope_growth_amount + item.quantity_growth_amount
                for item in change_orders
            )
            if event.amount is None or not math.isclose(
                event.amount, expected_total, rel_tol=1e-9, abs_tol=0.01
            ):
                raise ValueError(
                    "invoice must reconcile contract and all approved change classes"
                )
            has_nonpricing_growth = any(
                item.scope_growth_amount > 0 or item.quantity_growth_amount > 0
                for item in change_orders
            )
            if has_nonpricing_growth:
                if event.amount_basis != FeedbackAmountBasis.reconciled_total:
                    raise ValueError(
                        "invoice with scope/quantity growth requires reconciled_total"
                    )
                allocated = sum(
                    item.original_scope_amount
                    for item in event.original_scope_allocations
                )
                if not math.isclose(
                    allocated,
                    expected_original_scope,
                    rel_tol=1e-9,
                    abs_tol=0.01,
                ):
                    raise ValueError(
                        "invoice allocations must isolate reconciled original scope"
                    )
            elif event.amount_basis == FeedbackAmountBasis.reconciled_total:
                raise ValueError(
                    "reconciled_total is reserved for scope or quantity growth"
                )
            if event.original_scope_allocations:
                invoice_allocations = {
                    item.line_id: item.original_scope_amount
                    for item in event.original_scope_allocations
                }
                if set(invoice_allocations) != set(expected_line_allocations) or any(
                    not math.isclose(
                        invoice_allocations[line_id],
                        expected_amount,
                        rel_tol=1e-9,
                        abs_tol=0.01,
                    )
                    for line_id, expected_amount in expected_line_allocations.items()
                ):
                    raise ValueError(
                        "invoice line allocations do not reconcile contract and changes"
                    )
        elif event.event_type == FeedbackEventType.receipt_payment:
            invoice = require_related(FeedbackEventType.invoice, "invoice")
            if (
                event.line_id != invoice.line_id
                or event.scope_id != invoice.scope_id
            ):
                raise ValueError("receipt/payment must preserve invoice scope")
            payments = [
                item
                for item in active
                if item.event_type == FeedbackEventType.receipt_payment
                and item.related_event_id == invoice.event_id
            ]
            paid = payment_balance([*payments, event])
            if invoice.amount is not None and paid > invoice.amount + 0.01:
                raise ValueError("receipt/payment exceeds its linked invoice")
        elif event.event_type == FeedbackEventType.final_paid:
            invoice = require_related(FeedbackEventType.invoice, "invoice")
            if (
                event.line_id != invoice.line_id
                or event.scope_id != invoice.scope_id
            ):
                raise ValueError("final paid must preserve invoice scope")
            payments = [
                item
                for item in active
                if item.event_type == FeedbackEventType.receipt_payment
                and item.related_event_id == invoice.event_id
            ]
            paid = payment_balance(payments)
            if not payments or not math.isclose(
                paid, float(event.amount), rel_tol=1e-9, abs_tol=0.01
            ):
                raise ValueError("final paid must reconcile linked receipt/payment events")
            if invoice.amount is None or not math.isclose(
                float(invoice.amount), float(event.amount), rel_tol=1e-9, abs_tol=0.01
            ):
                raise ValueError("final paid must reconcile the linked invoice")
            if (
                event.amount_basis != invoice.amount_basis
                or event.original_scope_allocations
                != invoice.original_scope_allocations
            ):
                raise ValueError(
                    "final paid must preserve invoice basis and original-scope allocations"
                )
        elif event.event_type == FeedbackEventType.project_outcome:
            if event.outcome_status == FeedbackOutcomeStatus.completed and not any(
                item.event_type == FeedbackEventType.final_paid for item in active
            ):
                raise ValueError("completed outcome requires a final-paid event")

    @staticmethod
    def _register_document(
        connection: sqlite3.Connection, event: FeedbackEvent
    ) -> None:
        if event.document_id is None:
            return
        existing = connection.execute(
            "SELECT tenant_id, document_sha256, document_reference "
            "FROM operational_feedback_documents WHERE document_id=?",
            (event.document_id,),
        ).fetchone()
        document = (
            event.tenant_id,
            event.document_sha256,
            event.document_reference,
        )
        if existing is None:
            duplicate_hash = connection.execute(
                "SELECT document_id FROM operational_feedback_documents "
                "WHERE tenant_id=? AND document_sha256=?",
                (event.tenant_id, event.document_sha256),
            ).fetchone()
            if duplicate_hash is not None:
                raise ValueError(
                    "duplicate document bytes must reuse the stable document ID"
                )
            connection.execute(
                "INSERT INTO operational_feedback_documents VALUES (?, ?, ?, ?)",
                (event.document_id, *document),
            )
        elif tuple(existing) != document:
            raise ValueError("document ID is already bound to different document bytes")

    def _all_bindings(self) -> list[ImmutableEstimateBinding]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT estimate_id FROM operational_estimate_bindings ORDER BY estimate_id"
            ).fetchall()
        return [self.get_estimate(str(row[0])) for row in rows]

    def _latest_reviews(self, *, as_of: date) -> dict[str, EvidenceReview]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT DISTINCT event_id FROM operational_feedback_reviews "
                "ORDER BY event_id"
            ).fetchall()
        latest: dict[str, EvidenceReview] = {}
        for row in rows:
            reviews = [
                review
                for review in self.list_reviews(str(row[0]))
                if review.reviewed_at.date() <= as_of
                and review.recorded_at.date() <= as_of
            ]
            if reviews:
                latest[str(row[0])] = reviews[-1]
        return latest

    @staticmethod
    def _feedback_observations(
        event: FeedbackEvent,
        binding: ImmutableEstimateBinding,
        review: EvidenceReview | None,
        catalog: ScopeCatalog,
    ) -> list[ScopeFeedbackObservation]:
        allocations = event.original_scope_allocations or [
            FeedbackLineAllocation(
                line_id=event.line_id,
                scope_id=event.scope_id,
                variant=event.variant,
                action=event.action,
                grain="scope_line",
                component=event.component,
                quantity=float(event.quantity or 0),
                unit=str(event.unit or ""),
                original_scope_amount=float(event.amount or 0),
            )
        ]
        frame = pd.DataFrame(
            [
                {
                    "estimate_request_id": f"{event.event_id}:{allocation.line_id}",
                    "scope_id": allocation.scope_id,
                    "geography_profile_id": event.market_basis_id,
                    "actual_amount": allocation.original_scope_amount,
                    "actual_amount_type": "final_paid_amount",
                    "outcome_status": "completed",
                    "quantity": allocation.quantity,
                    "unit": allocation.unit,
                    "review_status": (
                        "verified"
                        if review is not None
                        and review.disposition == ReviewDisposition.verified
                        else "rejected"
                        if review is not None
                        and review.disposition == ReviewDisposition.rejected
                        else "unreviewed"
                    ),
                    "property_id": binding.estimate.property_id,
                    "project_id": binding.estimate.project_id,
                    "record_origin": "live_request",
                    "is_fixture": False,
                    "is_synthetic": event.is_synthetic,
                    "is_backfilled_prediction": False,
                }
                for allocation in allocations
            ]
        )
        return build_scope_feedback_observations(frame, catalog)

    def aggregate_report(self, *, as_of: date) -> dict[str, object]:
        """Build an allowlisted aggregate; no private identities leave the store."""

        bindings = {
            item.estimate.operational_estimate_id: item
            for item in self._all_bindings()
        }
        all_events = [
            event
            for estimate_id in bindings
            for event in self.list_events(estimate_id)
        ]
        all_events = [
            event
            for event in all_events
            if event.effective_at.date() <= as_of
            and event.recorded_at.date() <= as_of
        ]
        active = self._active_events(all_events)
        latest_reviews = self._latest_reviews(as_of=as_of)
        catalog = load_scope_catalog()
        stage_counts = Counter(event.event_type.value for event in active)
        censor_counts: Counter[str] = Counter()
        for estimate_id in bindings:
            estimate_events = [
                event for event in active if event.estimate_id == estimate_id
            ]
            status_events = [
                event
                for event in estimate_events
                if event.event_type == FeedbackEventType.project_outcome
                and event.outcome_status is not None
            ]
            if status_events:
                censor_counts[str(status_events[-1].outcome_status.value)] += 1
            else:
                censor_counts[FeedbackOutcomeStatus.unknown.value] += 1
        final_events = [
            event for event in active if event.event_type == FeedbackEventType.final_paid
        ]
        review_counts: Counter[str] = Counter()
        anomaly_counts: Counter[str] = Counter()
        eligible: list[tuple[FeedbackEvent, ImmutableEstimateBinding]] = []
        compatible_count = 0
        incompatible_count = 0
        for event in final_events:
            binding = bindings[event.estimate_id]
            estimate_events = [
                item for item in active if item.estimate_id == event.estimate_id
            ]
            current_outcomes = [
                item
                for item in estimate_events
                if item.event_type == FeedbackEventType.project_outcome
            ]
            current_outcome = current_outcomes[-1] if current_outcomes else None
            nonpricing_changes = [
                item
                for item in estimate_events
                if item.event_type == FeedbackEventType.approved_change_order
                and (item.scope_growth_amount > 0 or item.quantity_growth_amount > 0)
            ]
            try:
                self._validate_event_boundary(event, binding)
                compatible = (
                    not event.is_synthetic
                    and not any(item.is_synthetic for item in estimate_events)
                    and binding.estimate.record_origin.value == "prospective_live"
                    and binding.estimate.eligible_for_prospective_gates
                    and current_outcome is not None
                    and current_outcome.outcome_status
                    == FeedbackOutcomeStatus.completed
                    and not nonpricing_changes
                    and event.amount_basis
                    in {
                        FeedbackAmountBasis.original_scope_line,
                        FeedbackAmountBasis.original_scope_total,
                        FeedbackAmountBasis.reconciled_total,
                    }
                )
            except ValueError:
                compatible = False
            compatible_count += int(compatible)
            incompatible_count += int(not compatible)
            review = latest_reviews.get(event.event_id)
            interpretation = review_interpretation_fields(
                binding,
                getattr(self, "authority", None),
            )
            if review is not None and (
                review.tenant_id != event.tenant_id
                or review.account_id != event.account_id
                or review.estimate_id != event.estimate_id
                or review.event_payload_sha256 != event.payload_sha256
                or review.evidence_sha256s
                != ([event.document_sha256] if event.document_sha256 else [])
                or any(
                    getattr(review, name) != value
                    for name, value in interpretation.items()
                )
            ):
                raise ValueError("stored review no longer matches immutable event evidence")
            review_state = (
                review.disposition.value if review else ReviewDisposition.unreviewed.value
            )
            review_counts[review_state] += 1
            observations = self._feedback_observations(
                event, binding, review, catalog
            )
            flagged = any(item.review_required for item in observations)
            if review is None:
                anomaly_state = "flagged_pending_review" if flagged else "unreviewed"
            elif review.disposition == ReviewDisposition.verified:
                anomaly_state = "verified"
            else:
                anomaly_state = review.disposition.value
            anomaly_counts[anomaly_state] += 1
            if (
                compatible
                and review is not None
                and review.disposition == ReviewDisposition.verified
                and review.anomaly_decision == AnomalyReviewDecision.verify
                and observations
                and len(observations)
                == len(event.original_scope_allocations or [event.line_id])
                and all(item.included for item in observations)
            ):
                eligible.append((event, binding))

        properties = {binding.estimate.property_id for _, binding in eligible}
        projects = {binding.estimate.project_id for _, binding in eligible}
        scopes = {
            scope_id
            for event, _ in eligible
            for scope_id in (
                [
                    allocation.scope_id
                    for allocation in event.original_scope_allocations
                ]
                or [event.scope_id]
            )
        }
        markets = {event.market_basis_id for event, _ in eligible}
        eligible_count = len(eligible)
        status = (
            "HUMAN_APPROVAL_REQUIRED"
            if eligible_count >= MIN_READY_OUTCOMES
            and len(properties) >= MIN_READY_PROPERTIES
            else "NOT_READY"
        )
        change_orders = [
            event
            for event in active
            if event.event_type == FeedbackEventType.approved_change_order
        ]
        change_projects = {
            bindings[event.estimate_id].estimate.project_id
            for event in change_orders
        }
        suppress_changes = bool(change_orders) and (
            len(change_projects) < MIN_PUBLIC_AGGREGATE_CELL_N
        )
        suppress_eligible_amounts = bool(eligible) and (
            len(projects) < MIN_PUBLIC_AGGREGATE_CELL_N
        )
        suppress_dates = bool(eligible) and (
            len(projects) < MIN_PUBLIC_AGGREGATE_CELL_N
        )
        dates = (
            sorted(event.effective_at.date() for event, _ in eligible)
            if not suppress_dates
            else []
        )
        report = _empty_aggregate_report(as_of=as_of)
        report.update(
            {
                "status": status,
                "eligible_reviewed_final_paid": eligible_count,
                "learning_weight_total": float(eligible_count),
                "manual_override_preference_weight_total": float(
                    sum(
                        OVERRIDE_PREFERENCE_WEIGHT
                        for event in active
                        if event.event_type == FeedbackEventType.user_override
                        and not event.is_synthetic
                    )
                ),
                "by_truth_stage": dict(sorted(stage_counts.items())),
                "by_censoring_state": dict(sorted(censor_counts.items())),
                "by_compatibility": {
                    "compatible": compatible_count,
                    "incompatible": incompatible_count,
                },
                "by_review_state": dict(sorted(review_counts.items())),
                "by_anomaly_disposition": dict(sorted(anomaly_counts.items())),
                "independent_support": {
                    "properties": len(properties),
                    "projects": len(projects),
                    "scopes": len(scopes),
                    "markets": len(markets),
                },
                "date_coverage": {
                    "first": dates[0].isoformat() if dates else None,
                    "last": dates[-1].isoformat() if dates else None,
                    "calendar_days": (
                        (dates[-1] - dates[0]).days + 1 if dates else 0
                    ),
                },
                "date_coverage_suppressed": suppress_dates,
                "financial_totals": {
                    "original_scope_price_changes": (
                        None
                        if suppress_changes
                        else sum(
                            event.original_scope_price_change_amount
                            for event in change_orders
                        )
                    ),
                    "approved_scope_growth": (
                        None
                        if suppress_changes
                        else sum(event.scope_growth_amount for event in change_orders)
                    ),
                    "approved_quantity_growth": (
                        None
                        if suppress_changes
                        else sum(event.quantity_growth_amount for event in change_orders)
                    ),
                    "eligible_original_scope_final_paid": (
                        None
                        if suppress_eligible_amounts
                        else sum(float(event.amount or 0) for event, _ in eligible)
                    ),
                },
                "financial_support": {
                    "change_order_projects": len(change_projects),
                    "eligible_final_paid_projects": len(projects),
                },
                "financial_totals_suppressed": (
                    suppress_changes or suppress_eligible_amounts
                ),
                "anomaly_policy_version": SCOPE_ANOMALY_POLICY_VERSION,
            }
        )
        return report


def select_operational_feedback_adapter(
    mode: AdapterMode | str,
    *,
    private_store_path: str | Path | None = None,
    tenant_id: str | None = None,
    account_id: str | None = None,
    authority: OperationalFeedbackAuthority | None = None,
) -> OperationalFeedbackAdapter:
    """Select an adapter from explicit arguments only; environment is ignored."""

    selected = AdapterMode(mode)
    if selected == AdapterMode.public_demo:
        if any(
            value is not None
            for value in (private_store_path, tenant_id, account_id, authority)
        ):
            raise ValueError("public/demo mode cannot receive private adapter context")
        return ReadOnlyOperationalFeedbackAdapter()
    if private_store_path is None or tenant_id is None:
        raise ValueError(
            "private_research mode requires explicit store and tenant context"
        )
    return LocalPrivateOperationalFeedbackAdapter(
        private_store_path,
        tenant_id=tenant_id,
        account_id=account_id,
        authority=authority,
    )


class _LoadedOperationalFeedbackReader(LocalPrivateOperationalFeedbackAdapter):
    """In-memory view populated by the read-only SQLite entry point."""

    writable = False

    def __init__(
        self,
        bindings: list[ImmutableEstimateBinding],
        events: list[FeedbackEvent],
        reviews: list[EvidenceReview],
        authority: OperationalFeedbackAuthority,
    ) -> None:
        self._loaded_bindings = bindings
        self._loaded_events = events
        self._loaded_reviews = reviews
        self.authority = authority

    def _all_bindings(self) -> list[ImmutableEstimateBinding]:
        return list(self._loaded_bindings)

    def list_events(self, estimate_id: str) -> list[FeedbackEvent]:
        return [
            event
            for event in self._loaded_events
            if event.estimate_id == estimate_id
        ]

    def _latest_reviews(self, *, as_of: date) -> dict[str, EvidenceReview]:
        latest: dict[str, EvidenceReview] = {}
        for review in self._loaded_reviews:
            if (
                review.reviewed_at.date() <= as_of
                and review.recorded_at.date() <= as_of
            ):
                latest[review.event_id] = review
        return latest


def read_operational_feedback_aggregate(
    path: str | Path,
    *,
    as_of: date,
) -> dict[str, object]:
    """Read and aggregate an existing governed store without writing to it."""

    store_path = Path(path)
    LocalPrivateOperationalFeedbackAdapter._require_authorized_local_path(store_path)
    if not store_path.is_file():
        raise FileNotFoundError("authorized lifecycle store was not found")
    uri = f"file:{store_path.resolve()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        connection.execute("PRAGMA query_only = ON")
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required = set(OperationalLearningStore._tables.values()) | {
            "operational_schema_migrations",
            "operational_feedback_migrations",
            "operational_feedback_authority",
            "operational_estimate_bindings",
            "operational_feedback_events",
            "operational_feedback_documents",
            "operational_feedback_reviews",
        }
        missing = required - tables
        if missing:
            raise ValueError(
                f"operational feedback store is missing governed tables: {sorted(missing)}"
            )
        base_version = connection.execute(
            "SELECT MAX(version) FROM operational_schema_migrations"
        ).fetchone()[0]
        feedback_versions = {
            str(row[0])
            for row in connection.execute(
                "SELECT version FROM operational_feedback_migrations"
            ).fetchall()
        }
        if base_version != OPERATIONAL_SCHEMA_VERSION:
            raise ValueError("operational feedback store base schema version is invalid")
        if feedback_versions != {FEEDBACK_SCHEMA_VERSION}:
            raise ValueError("operational feedback store lifecycle version is invalid")
        accepted_authority = load_operational_feedback_authority()
        authority_row = connection.execute(
            "SELECT tenant_id, account_id, manifest_sha256, payload_json "
            "FROM operational_feedback_authority WHERE authority_id=1"
        ).fetchone()
        if (
            authority_row is None
            or authority_row[2] != accepted_authority.manifest_sha256
            or json.loads(authority_row[3])
            != accepted_authority.model_dump(mode="json")
        ):
            raise ValueError("operational feedback store authority is invalid")
        store_tenant_id = str(authority_row[0])
        store_account_id = (
            str(authority_row[1]) if authority_row[1] is not None else None
        )

        base_rows = {
            str(row[0]): ProspectiveEstimateRecord.model_validate(json.loads(row[1]))
            for row in connection.execute(
                "SELECT record_id, payload_json FROM operational_estimates"
            ).fetchall()
        }
        bindings: list[ImmutableEstimateBinding] = []
        stream_versions: dict[str, int] = {}
        binding_rows = connection.execute(
            "SELECT estimate_id, tenant_id, snapshot_sha256, snapshot_json, "
            "stream_version FROM operational_estimate_bindings ORDER BY estimate_id"
        ).fetchall()
        for (
            estimate_id,
            tenant_id,
            fingerprint,
            snapshot_json,
            stream_version,
        ) in binding_rows:
            payload = json.loads(snapshot_json)
            payload["fingerprint_sha256"] = fingerprint
            binding = ImmutableEstimateBinding.model_validate(payload)
            base = base_rows.get(str(estimate_id))
            if (
                binding.estimate.operational_estimate_id != estimate_id
                or binding.tenant_id != tenant_id
                or binding.tenant_id != store_tenant_id
                or binding.account_id != store_account_id
                or base is None
                or base.model_dump(mode="json")
                != binding.estimate.model_dump(mode="json")
            ):
                raise ValueError("estimate binding does not match the immutable v5 record")
            bindings.append(binding)
            stream_versions[str(estimate_id)] = int(stream_version)

        events: list[FeedbackEvent] = []
        for row in connection.execute(
            "SELECT event_id, estimate_id, tenant_id, stream_version, event_type, "
            "payload_sha256, payload_json FROM operational_feedback_events "
            "ORDER BY estimate_id, stream_version"
        ).fetchall():
            event = FeedbackEvent.model_validate(json.loads(row[6]))
            if (
                event.event_id != row[0]
                or event.estimate_id != row[1]
                or event.tenant_id != row[2]
                or event.stream_version != row[3]
                or event.event_type.value != row[4]
                or event.payload_sha256 != row[5]
                or event.tenant_id != store_tenant_id
                or event.account_id != store_account_id
            ):
                raise ValueError("event row metadata or payload hash mismatch")
            events.append(event)

        documents = {
            str(row[0]): (str(row[1]), str(row[2]), str(row[3]))
            for row in connection.execute(
                "SELECT document_id, tenant_id, document_sha256, "
                "document_reference FROM operational_feedback_documents"
            ).fetchall()
        }
        referenced_documents: set[str] = set()
        for event in events:
            if event.document_id is None:
                continue
            expected_document = (
                event.tenant_id,
                str(event.document_sha256),
                str(event.document_reference),
            )
            if documents.get(event.document_id) != expected_document:
                raise ValueError("event document lineage does not match document store")
            referenced_documents.add(event.document_id)
        if referenced_documents != set(documents):
            raise ValueError("operational feedback store contains orphan documents")

        reviews: list[EvidenceReview] = []
        for row in connection.execute(
            "SELECT decision_id, event_id, tenant_id, decision_version, "
            "payload_sha256, payload_json FROM operational_feedback_reviews "
            "ORDER BY event_id, decision_version"
        ).fetchall():
            review = EvidenceReview.model_validate(json.loads(row[5]))
            if (
                review.decision_id != row[0]
                or review.event_id != row[1]
                or review.tenant_id != row[2]
                or review.decision_version != row[3]
                or sha256(review.canonical_review_bytes()).hexdigest() != row[4]
                or review.tenant_id != store_tenant_id
                or review.account_id != store_account_id
            ):
                raise ValueError("review row metadata or payload hash mismatch")
            reviews.append(review)

    bindings_by_id = {
        binding.estimate.operational_estimate_id: binding for binding in bindings
    }
    events_by_id = {event.event_id: event for event in events}
    for estimate_id, binding in bindings_by_id.items():
        estimate_events = [
            event for event in events if event.estimate_id == estimate_id
        ]
        if stream_versions[estimate_id] != len(estimate_events):
            raise ValueError("event stream version does not match stored event count")
        prior: list[FeedbackEvent] = []
        for expected_version, event in enumerate(estimate_events, start=1):
            if event.stream_version != expected_version:
                raise ValueError("event stream versions must be contiguous")
            LocalPrivateOperationalFeedbackAdapter._validate_event_boundary(
                event, binding
            )
            LocalPrivateOperationalFeedbackAdapter._validate_supersession(
                event, prior
            )
            LocalPrivateOperationalFeedbackAdapter._validate_transition(event, prior)
            prior.append(event)
    reviews_by_event: dict[str, list[EvidenceReview]] = {}
    for review in reviews:
        event = events_by_id.get(review.event_id)
        if event is None:
            raise ValueError("review references an unknown event")
        expected_evidence = [event.document_sha256] if event.document_sha256 else []
        if (
            review.estimate_id != event.estimate_id
            or review.tenant_id != event.tenant_id
            or review.account_id != event.account_id
            or review.event_payload_sha256 != event.payload_sha256
            or review.evidence_sha256s != expected_evidence
            or review.reviewed_at < event.recorded_at
            or any(
                getattr(review, name) != value
                for name, value in review_interpretation_fields(
                    bindings_by_id[event.estimate_id], accepted_authority
                ).items()
            )
        ):
            raise ValueError("review does not match immutable event evidence")
        history = reviews_by_event.setdefault(review.event_id, [])
        expected_version = len(history) + 1
        if review.decision_version != expected_version:
            raise ValueError("review decision versions must be contiguous")
        if expected_version == 1 and review.supersedes_decision_id is not None:
            raise ValueError("first review cannot supersede another decision")
        if expected_version > 1 and review.supersedes_decision_id != history[-1].decision_id:
            raise ValueError("review must supersede the prior event decision")
        if expected_version > 1 and (
            review.reviewed_at < history[-1].reviewed_at
            or review.recorded_at < history[-1].recorded_at
        ):
            raise ValueError("review decision chronology must be monotonic")
        history.append(review)

    reader = _LoadedOperationalFeedbackReader(
        bindings, events, reviews, accepted_authority
    )
    return reader.aggregate_report(as_of=as_of)


__all__ = [
    "AdapterMode",
    "AnomalyReviewDecision",
    "EvidenceReview",
    "FeedbackAmountBasis",
    "FeedbackEvent",
    "FeedbackEventType",
    "FeedbackLineAllocation",
    "FeedbackOutcomeStatus",
    "FeedbackScopeBinding",
    "FinancialComponent",
    "ImmutableEstimateBinding",
    "LocalPrivateOperationalFeedbackAdapter",
    "OperationalArtifactBindings",
    "OperationalFeedbackAuthority",
    "OperationalFeedbackAdapter",
    "ReadOnlyOperationalFeedbackAdapter",
    "ReviewDisposition",
    "select_operational_feedback_adapter",
    "frozen_request_inputs",
    "load_operational_feedback_authority",
    "review_interpretation_fields",
    "read_operational_feedback_aggregate",
    "validate_privacy_safe_aggregate",
]

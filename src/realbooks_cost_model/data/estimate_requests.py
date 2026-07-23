"""Phase-7 estimate-request capture (promotion & provenance loop).

Every product estimate request becomes a structured record so the model can
outgrow the 2023 Sarasota accounting book:

    estimate -> human correction -> actual cost -> receipt -> model table.

Records persist to ``outputs/estimate_requests/estimate_requests.csv``
(same private outputs lane as ``outputs/canonical_expenses/*``), under the
repo's standard stack: Pydantic at the record boundary, Pandera at the
frame level, pytest for the guardrails. ``purchase_channel`` /
``purchase_channel_source`` are preserved on every captured actual so the
Phase-5 provenance split stays computable as data accumulates.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Optional

import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.transaction_schema import (
    PurchaseChannel,
    PurchaseChannelSource,
    VALID_FINISH_LEVELS,
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
)

DEFAULT_STORE_PATH = Path("outputs/estimate_requests/estimate_requests.csv")

VALID_CONFIDENCE_LEVELS = frozenset({"high", "medium", "low", "low-medium", "none"})
VALID_COST_COMPOSITIONS = frozenset(
    {
        "material_only",
        "labor_only",
        "labor_and_material",
        "subcontracted_full_scope",
        "other",
        "unknown",
        "not_applicable",
    }
)
VALID_PRODUCT_STATUSES = frozenset(
    {
        "PLANNING_ESTIMATE_AVAILABLE",
        "LOW_CONFIDENCE_PLANNING_ESTIMATE",
        "CATEGORY_LEVEL_PLANNING_ESTIMATE",
        "ABSTAIN_INSUFFICIENT_EVIDENCE",
        "ABSTAIN_UNVALIDATED_GRAIN",
    }
)
VALID_INTERVAL_SEVERITIES = frozenset(
    {"NORMAL", "BROAD", "VERY_BROAD", "NOT_AVAILABLE"}
)


class ActualSource(StrEnum):
    """Controlled evidence types accepted by the outcome-feedback loop."""

    receipt = "receipt"
    invoice = "invoice"
    contractor_quote = "contractor_quote"
    approved_estimate = "approved_estimate"
    final_paid_amount = "final_paid_amount"
    user_entered_actual = "user_entered_actual"
    other_documented_source = "other_documented_source"
    manual_confirmation = "manual_confirmation"


class OutcomeStatus(StrEnum):
    """Censoring-aware state of an estimate's later real-world outcome."""

    open = "open"
    completed = "completed"
    canceled = "canceled"
    not_performed = "not_performed"
    lost_to_follow_up = "lost_to_follow_up"
    unknown = "unknown"


class OutcomeProvenance(StrEnum):
    """Operational evidence provenance, separate from workflow state."""

    quote = "quote"
    approved_estimate = "approved_estimate"
    invoice = "invoice"
    receipt = "receipt"
    final_paid = "final_paid"
    user_entered = "user_entered"
    other_documented = "other_documented"


class CensoringReason(StrEnum):
    canceled = "canceled"
    not_performed = "not_performed"
    lost_to_follow_up = "lost_to_follow_up"
    still_open = "still_open"
    completed = "completed"
    unknown = "unknown"


class ReviewStatus(StrEnum):
    unreviewed = "unreviewed"
    pending = "pending"
    verified = "verified"
    rejected = "rejected"


class DecisionStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    declined = "declined"
    deferred = "deferred"
    unknown = "unknown"


class OutcomeAmountType(StrEnum):
    contractor_quote = "contractor_quote"
    approved_estimate = "approved_estimate"
    invoice = "invoice"
    receipt = "receipt"
    final_paid_amount = "final_paid_amount"
    user_entered_actual = "user_entered_actual"
    other_documented_source = "other_documented_source"


PRE_COMPLETION_AMOUNT_TYPES = frozenset(
    {
        OutcomeAmountType.contractor_quote,
        OutcomeAmountType.approved_estimate,
    }
)
SOURCE_TO_AMOUNT_TYPE = {
    ActualSource.receipt: OutcomeAmountType.receipt,
    ActualSource.invoice: OutcomeAmountType.invoice,
    ActualSource.contractor_quote: OutcomeAmountType.contractor_quote,
    ActualSource.approved_estimate: OutcomeAmountType.approved_estimate,
    ActualSource.final_paid_amount: OutcomeAmountType.final_paid_amount,
    ActualSource.user_entered_actual: OutcomeAmountType.user_entered_actual,
    ActualSource.other_documented_source: OutcomeAmountType.other_documented_source,
    ActualSource.manual_confirmation: OutcomeAmountType.user_entered_actual,
}
SOURCE_TO_PROVENANCE = {
    ActualSource.receipt: OutcomeProvenance.receipt,
    ActualSource.invoice: OutcomeProvenance.invoice,
    ActualSource.contractor_quote: OutcomeProvenance.quote,
    ActualSource.approved_estimate: OutcomeProvenance.approved_estimate,
    ActualSource.final_paid_amount: OutcomeProvenance.final_paid,
    ActualSource.user_entered_actual: OutcomeProvenance.user_entered,
    ActualSource.other_documented_source: OutcomeProvenance.other_documented,
    ActualSource.manual_confirmation: OutcomeProvenance.user_entered,
}


class EstimateOutcomeUpdate(BaseModel):
    """Validated, partial enrichment of one existing estimate request."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    estimate_request_id: str = Field(min_length=4, max_length=64)
    human_override: Optional[float] = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    actual_amount: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    actual_invoice_amount: Optional[float] = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    actual_source: Optional[ActualSource] = None
    actual_amount_type: Optional[OutcomeAmountType] = None
    outcome_provenance: Optional[OutcomeProvenance] = None
    outcome_source_reference: Optional[str] = Field(default=None, max_length=2048)
    receipt_link: Optional[str] = Field(default=None, max_length=2048)
    project_id: Optional[str] = Field(default=None, max_length=128)
    property_id: Optional[str] = Field(default=None, max_length=128)
    property_linkage_method: Optional[str] = Field(default=None, max_length=64)
    property_linkage_confidence: Optional[str] = Field(default=None, max_length=32)
    property_linkage_review_status: Optional[str] = Field(default=None, max_length=32)
    project_linkage_method: Optional[str] = Field(default=None, max_length=64)
    project_linkage_confidence: Optional[str] = Field(default=None, max_length=32)
    project_linkage_review_status: Optional[str] = Field(default=None, max_length=32)
    final_outcome_date: Optional[date] = None
    work_started_at: Optional[datetime] = None
    work_completed_at: Optional[datetime] = None
    expected_completion_at: Optional[datetime] = None
    finalized_at: Optional[datetime] = None
    outcome_status: Optional[OutcomeStatus] = None
    censoring_status: Optional[OutcomeStatus] = None
    censoring_reason: Optional[CensoringReason] = None
    decision_status: Optional[DecisionStatus] = None
    recorded_by: Optional[str] = Field(default=None, max_length=128)
    review_status: Optional[ReviewStatus] = None
    reviewed_at: Optional[datetime] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    outcome_update_id: Optional[str] = Field(default=None, min_length=8, max_length=128)
    linked_transaction_id: Optional[str] = Field(default=None, max_length=128)
    linked_job_id: Optional[str] = Field(default=None, max_length=128)
    quantity: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Optional[str] = Field(default=None, max_length=64)
    room: Optional[str] = Field(default=None, max_length=128)
    building_system: Optional[str] = Field(default=None, max_length=128)
    finish_quality_tier: Optional[str] = Field(default=None, max_length=64)
    work_action: Optional[str] = Field(default=None, max_length=64)
    cost_composition: Optional[str] = Field(default=None, max_length=64)
    correction_reason: Optional[str] = Field(default=None, max_length=2000)

    @field_validator(
        "work_started_at",
        "work_completed_at",
        "expected_completion_at",
        "finalized_at",
        "reviewed_at",
    )
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("operational timestamps must be timezone-aware")
        return value.astimezone(timezone.utc)

    @field_validator("unit", mode="before")
    @classmethod
    def validate_unit(cls, value: object) -> str | None:
        return _normalize_controlled_optional("unit", value, VALID_SCOPE_UNITS)

    @field_validator("finish_quality_tier", mode="before")
    @classmethod
    def validate_finish(cls, value: object) -> str | None:
        return _normalize_controlled_optional(
            "finish_quality_tier", value, VALID_FINISH_LEVELS
        )

    @field_validator("work_action", mode="before")
    @classmethod
    def validate_action(cls, value: object) -> str | None:
        return _normalize_controlled_optional(
            "work_action", value, VALID_REPAIR_OR_REPLACE
        )

    @field_validator("cost_composition", mode="before")
    @classmethod
    def validate_composition(cls, value: object) -> str | None:
        return _normalize_controlled_optional(
            "cost_composition", value, VALID_COST_COMPOSITIONS
        )

    @model_validator(mode="after")
    def validate_outcome(self) -> "EstimateOutcomeUpdate":
        outcome_fields = (
            self.human_override,
            self.actual_amount,
            self.actual_invoice_amount,
            self.actual_source,
            self.actual_amount_type,
            self.outcome_provenance,
            self.outcome_source_reference,
            self.receipt_link,
            self.project_id,
            self.property_id,
            self.property_linkage_method,
            self.property_linkage_confidence,
            self.property_linkage_review_status,
            self.project_linkage_method,
            self.project_linkage_confidence,
            self.project_linkage_review_status,
            self.final_outcome_date,
            self.work_started_at,
            self.work_completed_at,
            self.expected_completion_at,
            self.finalized_at,
            self.outcome_status,
            self.censoring_status,
            self.censoring_reason,
            self.decision_status,
            self.recorded_by,
            self.review_status,
            self.reviewed_at,
            self.notes,
            self.linked_transaction_id,
            self.linked_job_id,
            self.quantity,
            self.unit,
            self.room,
            self.building_system,
            self.finish_quality_tier,
            self.work_action,
            self.cost_composition,
            self.correction_reason,
        )
        if all(value is None for value in outcome_fields):
            raise ValueError("at least one outcome field must be supplied")
        if self.actual_amount is None and self.actual_invoice_amount is not None:
            self.actual_amount = self.actual_invoice_amount
        if self.actual_invoice_amount is None and self.actual_amount is not None:
            self.actual_invoice_amount = self.actual_amount
        if self.actual_amount is not None and self.actual_source is None:
            raise ValueError("actual_source is required with an actual amount")
        if self.actual_amount is not None:
            expected_type = SOURCE_TO_AMOUNT_TYPE[self.actual_source]
            if self.actual_amount_type is None:
                self.actual_amount_type = expected_type
            elif self.actual_amount_type != expected_type:
                raise ValueError(
                    "actual_amount_type must match the selected actual_source"
                )
            expected_provenance = SOURCE_TO_PROVENANCE[self.actual_source]
            if self.outcome_provenance is None:
                self.outcome_provenance = expected_provenance
            elif self.outcome_provenance != expected_provenance:
                raise ValueError(
                    "outcome_provenance must match the selected actual_source"
                )
        is_final_actual = (
            self.actual_amount is not None
            and self.actual_amount_type not in PRE_COMPLETION_AMOUNT_TYPES
        )
        if is_final_actual:
            if self.outcome_status is None:
                self.outcome_status = OutcomeStatus.completed
            elif self.outcome_status != OutcomeStatus.completed:
                raise ValueError(
                    "an invoice, receipt, paid, or confirmed actual requires "
                    "outcome_status=completed"
                )
        elif self.actual_amount is not None and self.outcome_status is None:
            self.outcome_status = OutcomeStatus.open
        if self.outcome_status == OutcomeStatus.canceled and is_final_actual:
            raise ValueError("a canceled request cannot contain a final actual amount")
        if self.outcome_status in {
            OutcomeStatus.not_performed,
            OutcomeStatus.lost_to_follow_up,
        } and is_final_actual:
            raise ValueError(
                "not-performed or lost-to-follow-up requests cannot contain a final actual"
            )
        if self.censoring_status is None and self.outcome_status is not None:
            self.censoring_status = self.outcome_status
        if (
            self.outcome_status is not None
            and self.censoring_status is not None
            and self.outcome_status != self.censoring_status
        ):
            raise ValueError("outcome_status and censoring_status must agree")
        terminal_reason = {
            OutcomeStatus.completed: CensoringReason.completed,
            OutcomeStatus.canceled: CensoringReason.canceled,
            OutcomeStatus.not_performed: CensoringReason.not_performed,
            OutcomeStatus.lost_to_follow_up: CensoringReason.lost_to_follow_up,
            OutcomeStatus.open: CensoringReason.still_open,
            OutcomeStatus.unknown: CensoringReason.unknown,
        }
        if self.outcome_status is not None:
            expected_reason = terminal_reason[self.outcome_status]
            if self.censoring_reason is None:
                self.censoring_reason = expected_reason
            elif self.censoring_reason != expected_reason:
                raise ValueError(
                    "censoring_reason must agree with outcome_status"
                )
        if self.quantity is not None and self.unit in {None, "unknown", "not_applicable"}:
            raise ValueError("a confirmed quantity requires an applicable unit")
        if self.quantity is None and self.unit not in {None, "unknown", "not_applicable"}:
            raise ValueError("a confirmed measurable unit requires quantity")
        if (
            self.work_started_at is not None
            and self.work_completed_at is not None
            and self.work_started_at > self.work_completed_at
        ):
            raise ValueError("work_started_at cannot follow work_completed_at")
        if self.review_status == ReviewStatus.verified and self.reviewed_at is None:
            raise ValueError("verified outcomes require reviewed_at")
        if self.property_id is not None:
            self.property_linkage_method = (
                self.property_linkage_method or "operator_entered"
            )
            self.property_linkage_confidence = (
                self.property_linkage_confidence or "unknown"
            )
            self.property_linkage_review_status = (
                self.property_linkage_review_status or "pending"
            )
        if self.project_id is not None:
            self.project_linkage_method = (
                self.project_linkage_method or "operator_entered"
            )
            self.project_linkage_confidence = (
                self.project_linkage_confidence or "unknown"
            )
            self.project_linkage_review_status = (
                self.project_linkage_review_status or "pending"
            )
        return self


def _normalize_controlled_optional(
    field_name: str,
    value: object,
    vocabulary: frozenset[str],
) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text not in vocabulary:
        raise ValueError(
            f"{field_name}={text!r} is not controlled; expected one of "
            f"{sorted(vocabulary)}"
        )
    return text


class EstimateRequestRecord(BaseModel):
    """One captured estimate request + (eventually) its real-world outcome.

    **Data contract status: PROVISIONAL** — routed to Olga for sign-off
    (docs/data_contracts/estimate_request_log_contract.md). Until signed,
    fields may be extended additively only.

    Timestamp discipline: ``ts_request`` is the TRUE event time of the
    estimate request (when the user asked), never the store-write time —
    the known batch-entry-timestamp defect class is exactly what this
    distinction prevents. ``request_date`` is derived from it for grouping.
    """

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    estimate_request_id: str = Field(default_factory=lambda: f"er_{uuid.uuid4().hex[:12]}")
    request_date: date
    ts_request: Optional[datetime] = None  # true event time (see docstring)
    record_origin: str = "live_request"
    is_fixture: bool = False
    is_synthetic: bool = False
    is_backfilled_prediction: bool = False

    # input scope fields (JSON-encoded dict: service_category, sub_category,
    # purchase_channel, quantity, unit, finish_level, zip_code, ...)
    input_scope_fields: str

    # what the product returned
    estimate_returned: Optional[float] = Field(default=None, ge=0)
    estimate_low: Optional[float] = Field(default=None, ge=0)
    estimate_high: Optional[float] = Field(default=None, ge=0)
    confidence: str = "none"
    fallback_level: Optional[str] = None
    evidence_tier: Optional[str] = None
    estimate_available: Optional[bool] = None
    product_status: Optional[str] = None
    interval_severity: Optional[str] = None
    interval_warning_status: Optional[bool] = None
    manual_review_recommended: bool = False
    estimate_grain: str = "individual_expense"
    service_category: Optional[str] = None
    sub_category: Optional[str] = None
    quantity: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    unit: Optional[str] = None
    quantity_status: Optional[str] = None
    quantity_raw: Optional[str] = None
    unit_raw: Optional[str] = None
    quantity_conversion_method: Optional[str] = None
    quantity_conversion_version: Optional[str] = None
    room_or_system: Optional[str] = None
    property_type: Optional[str] = None
    model_version: Optional[str] = None
    calibration_version: Optional[str] = None
    validation_version: Optional[str] = None
    response_schema_version: Optional[str] = None
    serving_policy_version: Optional[str] = None
    evidence_policy_version: Optional[str] = None
    feature_contract_version: Optional[str] = None
    interval_policy_version: Optional[str] = None
    pilot_baseline_id: Optional[str] = None
    artifact_id: Optional[str] = None
    subcategory_support_n: Optional[int] = Field(default=None, ge=0)
    category_support_n: Optional[int] = Field(default=None, ge=0)
    pooling_weight: Optional[float] = Field(default=None, ge=0, le=1)
    production_geography_weight: float = Field(default=0.0, ge=0, le=0)
    decision_status: DecisionStatus = DecisionStatus.unknown
    estimate_use_tier: Optional[str] = None
    room: Optional[str] = None
    building_system: Optional[str] = None
    finish_quality_tier: Optional[str] = None
    work_action: Optional[str] = None
    cost_composition: Optional[str] = None

    # full served response + serve-time provenance (JSON-encoded; G4)
    output_payload: Optional[str] = None
    provenance: Optional[str] = None

    # the collection loop: human correction and observed outcome
    human_override: Optional[float] = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    actual_invoice_amount: Optional[float] = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    actual_amount: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    actual_source: Optional[str] = None  # how the actual was obtained
    actual_amount_type: Optional[str] = None
    outcome_provenance: Optional[str] = None
    outcome_source_reference: Optional[str] = None
    receipt_link: Optional[str] = None
    project_id: Optional[str] = None
    property_id: Optional[str] = None
    request_project_id: Optional[str] = None
    request_property_id: Optional[str] = None
    property_linkage_method: Optional[str] = None
    property_linkage_confidence: Optional[str] = None
    property_linkage_review_status: Optional[str] = None
    project_linkage_method: Optional[str] = None
    project_linkage_confidence: Optional[str] = None
    project_linkage_review_status: Optional[str] = None
    final_outcome_date: Optional[date] = None
    work_started_at: Optional[datetime] = None
    work_completed_at: Optional[datetime] = None
    expected_completion_at: Optional[datetime] = None
    finalized_at: Optional[datetime] = None
    outcome_status: OutcomeStatus = OutcomeStatus.open
    censoring_status: OutcomeStatus = OutcomeStatus.open
    censoring_reason: CensoringReason = CensoringReason.still_open
    recorded_by: Optional[str] = None
    review_status: ReviewStatus = ReviewStatus.unreviewed
    reviewed_at: Optional[datetime] = None
    notes: Optional[str] = None
    outcome_id: Optional[str] = None
    outcome_update_id: Optional[str] = None
    outcome_update_version: int = Field(default=0, ge=0)
    linked_transaction_id: Optional[str] = None
    linked_job_id: Optional[str] = None
    outcome_updated_at: Optional[datetime] = None
    outcome_created_at: Optional[datetime] = None
    record_created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    correction_reason: Optional[str] = None

    # Later-confirmed scope is deliberately separate from immutable request-time
    # scope. It cannot be backfilled as knowledge available to the prediction.
    outcome_quantity: Optional[float] = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    outcome_unit: Optional[str] = None
    outcome_room: Optional[str] = None
    outcome_building_system: Optional[str] = None
    outcome_finish_quality_tier: Optional[str] = None
    reviewed_work_action: Optional[str] = None
    reviewed_cost_composition: Optional[str] = None

    # provenance, preserved so the Phase-5 split stays computable
    purchase_channel: PurchaseChannel = PurchaseChannel.unknown
    purchase_channel_source: PurchaseChannelSource = PurchaseChannelSource.operator_entered

    @field_validator("confidence", mode="before")
    @classmethod
    def validate_confidence(cls, value: object) -> str:
        text = str(value).strip().lower() if value is not None else "none"
        if text not in VALID_CONFIDENCE_LEVELS:
            raise ValueError(f"confidence={text!r} not in {sorted(VALID_CONFIDENCE_LEVELS)}")
        return text

    @field_validator("input_scope_fields")
    @classmethod
    def validate_scope_json(cls, value: str) -> str:
        parsed = json.loads(value)  # raises on malformed JSON
        if not isinstance(parsed, dict):
            raise ValueError("input_scope_fields must be a JSON object")
        return value

    @field_validator("output_payload", "provenance")
    @classmethod
    def validate_optional_json(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(json.loads(value), dict):
            raise ValueError("must be a JSON object")
        return value


def estimate_requests_frame_schema() -> DataFrameSchema:
    return DataFrameSchema(
        columns={
            "estimate_request_id": Column(str, nullable=False),
            "request_date": Column(nullable=False, coerce=True),
            "input_scope_fields": Column(str, nullable=False),
            "estimate_returned": Column(float, Check.ge(0), nullable=True, coerce=True),
            "estimate_low": Column(float, Check.ge(0), nullable=True, coerce=True),
            "estimate_high": Column(float, Check.ge(0), nullable=True, coerce=True),
            "confidence": Column(str, Check.isin(sorted(VALID_CONFIDENCE_LEVELS))),
            "manual_review_recommended": Column(bool, coerce=True),
            "human_override": Column(float, Check.ge(0), nullable=True, coerce=True),
            "actual_invoice_amount": Column(float, Check.ge(0), nullable=True, coerce=True),
            "actual_amount": Column(float, Check.ge(0), nullable=True, coerce=True, required=False),
            "purchase_channel": Column(str, Check.isin([c.value for c in PurchaseChannel])),
            "purchase_channel_source": Column(
                str, Check.isin([s.value for s in PurchaseChannelSource])
            ),
            # Stage-4 capture fields (provisional contract, pending Olga):
            "ts_request": Column(nullable=True, required=False),
            "record_origin": Column(str, nullable=True, required=False),
            "is_fixture": Column(bool, nullable=True, coerce=True, required=False),
            "is_synthetic": Column(bool, nullable=True, coerce=True, required=False),
            "is_backfilled_prediction": Column(
                bool, nullable=True, coerce=True, required=False
            ),
            "output_payload": Column(str, nullable=True, required=False),
            "provenance": Column(str, nullable=True, required=False),
            "actual_source": Column(
                str,
                Check.isin([source.value for source in ActualSource]),
                nullable=True,
                required=False,
            ),
            "receipt_link": Column(str, nullable=True, required=False),
            "project_id": Column(str, nullable=True, required=False),
            "property_id": Column(str, nullable=True, required=False),
            "request_project_id": Column(str, nullable=True, required=False),
            "request_property_id": Column(str, nullable=True, required=False),
            "property_linkage_method": Column(str, nullable=True, required=False),
            "property_linkage_confidence": Column(str, nullable=True, required=False),
            "property_linkage_review_status": Column(str, nullable=True, required=False),
            "project_linkage_method": Column(str, nullable=True, required=False),
            "project_linkage_confidence": Column(str, nullable=True, required=False),
            "project_linkage_review_status": Column(str, nullable=True, required=False),
            "final_outcome_date": Column(nullable=True, required=False),
            "estimate_grain": Column(str, nullable=False, required=False),
            "service_category": Column(str, nullable=True, required=False),
            "sub_category": Column(str, nullable=True, required=False),
            "quantity": Column(float, Check.ge(0), nullable=True, coerce=True, required=False),
            "unit": Column(str, nullable=True, required=False),
            "room_or_system": Column(str, nullable=True, required=False),
            "property_type": Column(str, nullable=True, required=False),
            "model_version": Column(str, nullable=True, required=False),
            "calibration_version": Column(str, nullable=True, required=False),
            "validation_version": Column(str, nullable=True, required=False),
            "response_schema_version": Column(str, nullable=True, required=False),
            "serving_policy_version": Column(str, nullable=True, required=False),
            "evidence_policy_version": Column(str, nullable=True, required=False),
            "feature_contract_version": Column(str, nullable=True, required=False),
            "interval_policy_version": Column(str, nullable=True, required=False),
            "pilot_baseline_id": Column(str, nullable=True, required=False),
            "artifact_id": Column(str, nullable=True, required=False),
            "evidence_tier": Column(str, nullable=True, required=False),
            "estimate_available": Column(bool, nullable=True, coerce=True, required=False),
            "product_status": Column(
                str,
                Check.isin(sorted(VALID_PRODUCT_STATUSES)),
                nullable=True,
                required=False,
            ),
            "interval_severity": Column(
                str,
                Check.isin(sorted(VALID_INTERVAL_SEVERITIES)),
                nullable=True,
                required=False,
            ),
            "interval_warning_status": Column(
                bool, nullable=True, coerce=True, required=False
            ),
            "decision_status": Column(
                str,
                Check.isin([status.value for status in DecisionStatus]),
                nullable=True,
                required=False,
            ),
            "estimate_use_tier": Column(str, nullable=True, required=False),
            "room": Column(str, nullable=True, required=False),
            "building_system": Column(str, nullable=True, required=False),
            "finish_quality_tier": Column(str, nullable=True, required=False),
            "work_action": Column(str, nullable=True, required=False),
            "cost_composition": Column(str, nullable=True, required=False),
            "quantity_status": Column(str, nullable=True, required=False),
            "quantity_raw": Column(str, nullable=True, required=False),
            "unit_raw": Column(str, nullable=True, required=False),
            "quantity_conversion_method": Column(str, nullable=True, required=False),
            "quantity_conversion_version": Column(str, nullable=True, required=False),
            "subcategory_support_n": Column(
                float, Check.ge(0), nullable=True, coerce=True, required=False
            ),
            "category_support_n": Column(
                float, Check.ge(0), nullable=True, coerce=True, required=False
            ),
            "pooling_weight": Column(
                float,
                [Check.ge(0), Check.le(1)],
                nullable=True,
                coerce=True,
                required=False,
            ),
            "production_geography_weight": Column(
                float,
                [Check.ge(0), Check.le(0)],
                nullable=True,
                coerce=True,
                required=False,
            ),
            "outcome_status": Column(
                str,
                Check.isin([status.value for status in OutcomeStatus]),
                nullable=True,
                required=False,
            ),
            "censoring_status": Column(
                str,
                Check.isin([status.value for status in OutcomeStatus]),
                nullable=True,
                required=False,
            ),
            "actual_amount_type": Column(
                str,
                Check.isin([kind.value for kind in OutcomeAmountType]),
                nullable=True,
                required=False,
            ),
            "outcome_provenance": Column(
                str,
                Check.isin([kind.value for kind in OutcomeProvenance]),
                nullable=True,
                required=False,
            ),
            "outcome_source_reference": Column(str, nullable=True, required=False),
            "work_started_at": Column(nullable=True, required=False),
            "work_completed_at": Column(nullable=True, required=False),
            "expected_completion_at": Column(nullable=True, required=False),
            "finalized_at": Column(nullable=True, required=False),
            "censoring_reason": Column(
                str,
                Check.isin([reason.value for reason in CensoringReason]),
                nullable=True,
                required=False,
            ),
            "recorded_by": Column(str, nullable=True, required=False),
            "review_status": Column(
                str,
                Check.isin([status.value for status in ReviewStatus]),
                nullable=True,
                required=False,
            ),
            "reviewed_at": Column(nullable=True, required=False),
            "notes": Column(str, nullable=True, required=False),
            "outcome_id": Column(str, nullable=True, required=False),
            "outcome_update_id": Column(str, nullable=True, required=False),
            "outcome_update_version": Column(
                int, Check.ge(0), nullable=True, coerce=True, required=False
            ),
            "outcome_quantity": Column(
                float, Check.gt(0), nullable=True, coerce=True, required=False
            ),
            "outcome_unit": Column(str, nullable=True, required=False),
            "outcome_room": Column(str, nullable=True, required=False),
            "outcome_building_system": Column(str, nullable=True, required=False),
            "outcome_finish_quality_tier": Column(str, nullable=True, required=False),
            "reviewed_work_action": Column(str, nullable=True, required=False),
            "reviewed_cost_composition": Column(str, nullable=True, required=False),
            "linked_transaction_id": Column(str, nullable=True, required=False),
            "linked_job_id": Column(str, nullable=True, required=False),
            "outcome_updated_at": Column(nullable=True, required=False),
            "outcome_created_at": Column(nullable=True, required=False),
            "record_created_at": Column(nullable=True, required=False),
            "correction_reason": Column(str, nullable=True, required=False),
        },
        checks=[
            Check(
                lambda df: df["estimate_request_id"].is_unique,
                error="estimate_request_id must be unique",
            )
        ],
        strict=False,
        coerce=True,
        name="estimate_requests_v1",
    )


def record_from_product_estimate(payload: dict[str, Any], request_date: date,
                                 **outcome_fields: Any) -> EstimateRequestRecord:
    """Build a capture record from a pricing.product_contract payload."""
    scope = payload.get("scope_echo") or {}
    est = payload.get("estimate") or {}
    return EstimateRequestRecord(
        request_date=request_date,
        input_scope_fields=json.dumps(scope, sort_keys=True),
        estimate_returned=est.get("point_estimate"),
        estimate_low=est.get("low"),
        estimate_high=est.get("high"),
        confidence=(payload.get("confidence") or {}).get("level", "none"),
        fallback_level=payload.get("fallback_level"),
        manual_review_recommended=bool(payload.get("manual_review_recommended")),
        purchase_channel=scope.get("purchase_channel") or PurchaseChannel.unknown,
        **outcome_fields,
    )


def _atomic_write_csv(frame: pd.DataFrame, path: Path) -> None:
    """Atomically replace one validated CSV without exposing a partial write."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            prefix=f".{path.stem}.",
            dir=path.parent,
            delete=False,
            encoding="utf-8",
        ) as tmp:
            temp_path = Path(tmp.name)
            frame.to_csv(tmp, index=False)
        temp_path.replace(path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


_OUTCOME_AUDIT_FIELDS = frozenset(
    {
        "human_override",
        "actual_amount",
        "actual_invoice_amount",
        "actual_source",
        "actual_amount_type",
        "outcome_provenance",
        "outcome_source_reference",
        "receipt_link",
        "project_id",
        "property_id",
        "property_linkage_method",
        "property_linkage_confidence",
        "property_linkage_review_status",
        "project_linkage_method",
        "project_linkage_confidence",
        "project_linkage_review_status",
        "final_outcome_date",
        "work_started_at",
        "work_completed_at",
        "expected_completion_at",
        "finalized_at",
        "outcome_status",
        "censoring_status",
        "censoring_reason",
        "decision_status",
        "recorded_by",
        "review_status",
        "reviewed_at",
        "notes",
        "linked_transaction_id",
        "linked_job_id",
        "outcome_quantity",
        "outcome_unit",
        "outcome_room",
        "outcome_building_system",
        "outcome_finish_quality_tier",
        "reviewed_work_action",
        "reviewed_cost_composition",
        "correction_reason",
        "outcome_id",
        "outcome_update_id",
        "outcome_update_version",
        "outcome_created_at",
        "outcome_updated_at",
    }
)


def _audit_projection(values: dict[str, Any]) -> dict[str, Any]:
    """Serialize only mutable outcome state; prediction lineage is excluded."""

    projected: dict[str, Any] = {}
    for key in sorted(_OUTCOME_AUDIT_FIELDS):
        value = values.get(key)
        if pd.isna(value):
            value = None
        elif isinstance(value, (date, datetime)):
            value = value.isoformat()
        elif isinstance(value, StrEnum):
            value = value.value
        projected[key] = value
    return projected


class EstimateRequestStore:
    """Validated request log with append-on-serve and keyed outcome updates."""

    def __init__(self, path: str | Path = DEFAULT_STORE_PATH) -> None:
        self.path = Path(path)
        self.audit_path = self.path.with_name(
            f"{self.path.stem}_outcome_updates.csv"
        )

    def append(self, record: EstimateRequestRecord) -> None:
        if (
            self.path.resolve() == DEFAULT_STORE_PATH.resolve()
            and (
                record.record_origin != "live_request"
                or record.is_fixture
                or record.is_synthetic
                or record.is_backfilled_prediction
            )
        ):
            raise ValueError(
                "fixtures, synthetic rows, and backfilled predictions cannot "
                "enter the real estimate-request store"
            )
        row = record.model_dump()
        row["purchase_channel"] = record.purchase_channel.value
        row["purchase_channel_source"] = record.purchase_channel_source.value
        row["outcome_status"] = record.outcome_status.value
        row["censoring_status"] = record.censoring_status.value
        row["censoring_reason"] = record.censoring_reason.value
        row["review_status"] = record.review_status.value
        row["decision_status"] = record.decision_status.value
        frame = pd.DataFrame([row])
        if self.path.exists():
            frame = pd.concat([pd.read_csv(self.path), frame], ignore_index=True)
        validated = estimate_requests_frame_schema().validate(frame)
        _atomic_write_csv(validated, self.path)

    def update_outcome(self, update: EstimateOutcomeUpdate) -> dict[str, Any]:
        """Update exactly one request in place and return its enriched row.

        The operation never appends. The whole frame is revalidated and then
        atomically replaces the previous CSV, preventing an invoice from
        becoming an unrelated second request.
        """

        if not self.path.exists():
            raise FileNotFoundError(f"estimate request store does not exist: {self.path}")
        frame = pd.read_csv(self.path, dtype={"estimate_request_id": "object"})
        matches = frame.index[
            frame["estimate_request_id"].astype(str) == update.estimate_request_id
        ].tolist()
        if not matches:
            raise KeyError(f"unknown estimate_request_id: {update.estimate_request_id}")
        if len(matches) != 1:
            raise ValueError(
                f"estimate_request_id is not unique: {update.estimate_request_id}"
            )

        values = update.model_dump(
            exclude={"estimate_request_id", "outcome_update_id"},
            exclude_none=True,
        )
        update_payload = json.dumps(
            {
                key: (
                    value.value
                    if isinstance(value, StrEnum)
                    else value.isoformat()
                    if isinstance(value, (date, datetime))
                    else value
                )
                for key, value in sorted(values.items())
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        update_id = update.outcome_update_id or (
            "ou_" + sha256(
                f"{update.estimate_request_id}:{update_payload}".encode("utf-8")
            ).hexdigest()[:20]
        )
        if self.audit_path.exists():
            audit = pd.read_csv(self.audit_path, dtype=str).fillna("")
            prior = audit[audit["outcome_update_id"].eq(update_id)]
            if not prior.empty:
                if not prior["update_payload"].eq(update_payload).all():
                    raise ValueError(
                        "outcome_update_id was already used for a different payload"
                    )
                current = frame.loc[matches[0]].where(
                    pd.notna(frame.loc[matches[0]]), None
                )
                return current.to_dict()
        original = frame.loc[matches[0]].copy()
        target_columns = {
            "quantity": "outcome_quantity",
            "unit": "outcome_unit",
            "room": "outcome_room",
            "building_system": "outcome_building_system",
            "finish_quality_tier": "outcome_finish_quality_tier",
            "work_action": "reviewed_work_action",
            "cost_composition": "reviewed_cost_composition",
        }
        for column, value in values.items():
            column = target_columns.get(column, column)
            if column not in frame.columns:
                frame[column] = None
            if isinstance(value, StrEnum):
                value = value.value
            if isinstance(value, date):
                value = value.isoformat()
            if isinstance(value, str):
                # Optional text/date columns are often inferred as float when
                # every existing cell is blank. Make the intended dtype
                # explicit before assigning the first real outcome value.
                frame[column] = frame[column].astype("object")
            frame.loc[matches[0], column] = value

        if values:
            timestamp = datetime.now(timezone.utc).isoformat()
            frame["outcome_updated_at"] = frame.get(
                "outcome_updated_at", pd.Series(index=frame.index, dtype="object")
            ).astype("object")
            frame.loc[matches[0], "outcome_updated_at"] = timestamp
            has_actual = values.get("actual_amount") is not None
            if has_actual:
                frame["outcome_created_at"] = frame.get(
                    "outcome_created_at", pd.Series(index=frame.index, dtype="object")
                ).astype("object")
                if pd.isna(original.get("outcome_created_at")):
                    frame.loc[matches[0], "outcome_created_at"] = timestamp
            frame["outcome_id"] = frame.get(
                "outcome_id", pd.Series(index=frame.index, dtype="object")
            ).astype("object")
            if pd.isna(original.get("outcome_id")):
                frame.loc[matches[0], "outcome_id"] = (
                    f"out_{update.estimate_request_id.removeprefix('er_')}"
                )
            current_version = pd.to_numeric(
                original.get("outcome_update_version"), errors="coerce"
            )
            next_version = 1 if pd.isna(current_version) else int(current_version) + 1
            frame["outcome_update_version"] = pd.to_numeric(
                frame.get(
                    "outcome_update_version",
                    pd.Series(0, index=frame.index, dtype="int64"),
                ),
                errors="coerce",
            ).fillna(0)
            frame.loc[matches[0], "outcome_update_version"] = next_version
            frame["outcome_update_id"] = frame.get(
                "outcome_update_id", pd.Series(index=frame.index, dtype="object")
            ).astype("object")
            frame.loc[matches[0], "outcome_update_id"] = update_id
            if (
                values.get("actual_amount") is not None
                and values.get("actual_amount_type") not in PRE_COMPLETION_AMOUNT_TYPES
            ):
                frame["finalized_at"] = frame.get(
                    "finalized_at", pd.Series(index=frame.index, dtype="object")
                ).astype("object")
                if pd.isna(frame.loc[matches[0], "finalized_at"]):
                    frame.loc[matches[0], "finalized_at"] = timestamp

        validated = estimate_requests_frame_schema().validate(frame)
        before_payload = _audit_projection(original.to_dict())
        after_row = validated.loc[matches[0]]
        audit_row = pd.DataFrame(
            [
                {
                    "outcome_update_id": update_id,
                    "estimate_request_id": update.estimate_request_id,
                    "outcome_update_version": int(
                        after_row.get("outcome_update_version", 1)
                    ),
                    "recorded_at": timestamp,
                    "update_payload": update_payload,
                    "before_state": json.dumps(before_payload, sort_keys=True),
                    "after_state": json.dumps(
                        _audit_projection(after_row.to_dict()), sort_keys=True
                    ),
                }
            ]
        )
        if self.audit_path.exists():
            audit_row = pd.concat(
                [pd.read_csv(self.audit_path, dtype=str), audit_row],
                ignore_index=True,
            )
        _atomic_write_csv(validated, self.path)
        _atomic_write_csv(audit_row, self.audit_path)
        row = validated.loc[matches[0]].where(pd.notna(validated.loc[matches[0]]), None)
        return row.to_dict()

    def load_outcome_audit(self) -> pd.DataFrame:
        """Return the append-only correction ledger for this private store."""

        if not self.audit_path.exists():
            return pd.DataFrame(
                columns=[
                    "outcome_update_id",
                    "estimate_request_id",
                    "outcome_update_version",
                    "recorded_at",
                    "update_payload",
                    "before_state",
                    "after_state",
                ]
            )
        return pd.read_csv(self.audit_path, dtype=str)

    def load(self) -> pd.DataFrame:
        if not self.path.exists():
            return pd.DataFrame()
        return estimate_requests_frame_schema().validate(pd.read_csv(self.path))

    def outcome_status_summary(self) -> dict[str, int | float]:
        """Return current-state feedback-loop counts without mutating the store."""

        frame = self.load()
        total = int(len(frame))
        if frame.empty:
            return {
                "total_requests": 0,
                "requests_with_actuals": 0,
                "requests_awaiting_outcomes": 0,
                "open_requests": 0,
                "completed_requests": 0,
                "canceled_requests": 0,
                "unknown_status_requests": 0,
                "outcome_completion_rate": 0.0,
            }
        actual_column = "actual_amount" if "actual_amount" in frame else "actual_invoice_amount"
        documented_amount = frame.get(
            actual_column, pd.Series(index=frame.index, dtype=float)
        ).notna()
        amount_type = frame.get(
            "actual_amount_type", pd.Series("", index=frame.index, dtype=str)
        ).fillna("").astype(str)
        amount_source = frame.get(
            "actual_source", pd.Series("", index=frame.index, dtype=str)
        ).fillna("").astype(str)
        pre_completion_values = {kind.value for kind in PRE_COMPLETION_AMOUNT_TYPES}
        final_actual = documented_amount & ~(
            amount_type.isin(pre_completion_values)
            | ((amount_type == "") & amount_source.isin(pre_completion_values))
        )
        actuals = int(final_actual.sum())
        status = frame.get(
            "outcome_status", pd.Series("unknown", index=frame.index)
        ).fillna("unknown").astype(str)
        return {
            "total_requests": total,
            "requests_with_actuals": actuals,
            "requests_awaiting_outcomes": total - actuals,
            "open_requests": int((status == OutcomeStatus.open.value).sum()),
            "completed_requests": int((status == OutcomeStatus.completed.value).sum()),
            "canceled_requests": int((status == OutcomeStatus.canceled.value).sum()),
            "unknown_status_requests": int((status == OutcomeStatus.unknown.value).sum()),
            "outcome_completion_rate": float(actuals / total) if total else 0.0,
        }

    def outcome_backlog(self, *, as_of: date | None = None) -> pd.DataFrame:
        """Return the read-only prospective follow-up queue."""

        from realbooks_cost_model.evaluation.prospective_pilot import (
            build_outcome_backlog,
        )

        return build_outcome_backlog(self.load(), as_of=as_of)

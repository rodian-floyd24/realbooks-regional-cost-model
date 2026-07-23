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
    {"material_only", "labor_only", "labor_and_material", "other", "unknown"}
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
    unknown = "unknown"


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


class EstimateOutcomeUpdate(BaseModel):
    """Validated, partial enrichment of one existing estimate request."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    estimate_request_id: str = Field(min_length=4, max_length=64)
    human_override: Optional[float] = Field(default=None, ge=0)
    actual_amount: Optional[float] = Field(default=None, ge=0)
    actual_invoice_amount: Optional[float] = Field(default=None, ge=0)
    actual_source: Optional[ActualSource] = None
    actual_amount_type: Optional[OutcomeAmountType] = None
    receipt_link: Optional[str] = Field(default=None, max_length=2048)
    project_id: Optional[str] = Field(default=None, max_length=128)
    property_id: Optional[str] = Field(default=None, max_length=128)
    final_outcome_date: Optional[date] = None
    outcome_status: Optional[OutcomeStatus] = None
    censoring_status: Optional[OutcomeStatus] = None
    decision_status: Optional[DecisionStatus] = None
    linked_transaction_id: Optional[str] = Field(default=None, max_length=128)
    linked_job_id: Optional[str] = Field(default=None, max_length=128)
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = Field(default=None, max_length=64)
    room: Optional[str] = Field(default=None, max_length=128)
    building_system: Optional[str] = Field(default=None, max_length=128)
    finish_quality_tier: Optional[str] = Field(default=None, max_length=64)
    work_action: Optional[str] = Field(default=None, max_length=64)
    cost_composition: Optional[str] = Field(default=None, max_length=64)
    correction_reason: Optional[str] = Field(default=None, max_length=2000)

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
            self.receipt_link,
            self.project_id,
            self.property_id,
            self.final_outcome_date,
            self.outcome_status,
            self.censoring_status,
            self.decision_status,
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
        if self.censoring_status is None and self.outcome_status is not None:
            self.censoring_status = self.outcome_status
        if (
            self.outcome_status is not None
            and self.censoring_status is not None
            and self.outcome_status != self.censoring_status
        ):
            raise ValueError("outcome_status and censoring_status must agree")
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

    model_config = ConfigDict(str_strip_whitespace=True)

    estimate_request_id: str = Field(default_factory=lambda: f"er_{uuid.uuid4().hex[:12]}")
    request_date: date
    ts_request: Optional[datetime] = None  # true event time (see docstring)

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
    manual_review_recommended: bool = False
    estimate_grain: str = "individual_expense"
    service_category: Optional[str] = None
    sub_category: Optional[str] = None
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = None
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
    human_override: Optional[float] = Field(default=None, ge=0)
    actual_invoice_amount: Optional[float] = Field(default=None, ge=0)
    actual_amount: Optional[float] = Field(default=None, ge=0)
    actual_source: Optional[str] = None  # how the actual was obtained
    actual_amount_type: Optional[str] = None
    receipt_link: Optional[str] = None
    project_id: Optional[str] = None
    property_id: Optional[str] = None
    final_outcome_date: Optional[date] = None
    outcome_status: OutcomeStatus = OutcomeStatus.open
    censoring_status: OutcomeStatus = OutcomeStatus.open
    linked_transaction_id: Optional[str] = None
    linked_job_id: Optional[str] = None
    outcome_updated_at: Optional[datetime] = None
    outcome_created_at: Optional[datetime] = None
    record_created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    correction_reason: Optional[str] = None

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


class EstimateRequestStore:
    """Validated request log with append-on-serve and keyed outcome updates."""

    def __init__(self, path: str | Path = DEFAULT_STORE_PATH) -> None:
        self.path = Path(path)

    def append(self, record: EstimateRequestRecord) -> None:
        row = record.model_dump()
        row["purchase_channel"] = record.purchase_channel.value
        row["purchase_channel_source"] = record.purchase_channel_source.value
        row["outcome_status"] = record.outcome_status.value
        row["censoring_status"] = record.censoring_status.value
        row["decision_status"] = record.decision_status.value
        frame = pd.DataFrame([row])
        if self.path.exists():
            frame = pd.concat([pd.read_csv(self.path), frame], ignore_index=True)
        estimate_requests_frame_schema().validate(frame)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(self.path, index=False)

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

        values = update.model_dump(exclude={"estimate_request_id"}, exclude_none=True)
        original = frame.loc[matches[0]].copy()
        for column, value in values.items():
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

        validated = estimate_requests_frame_schema().validate(frame)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            prefix=f".{self.path.stem}.",
            dir=self.path.parent,
            delete=False,
            encoding="utf-8",
        ) as tmp:
            temp_path = Path(tmp.name)
            validated.to_csv(tmp, index=False)
        temp_path.replace(self.path)
        row = validated.loc[matches[0]].where(pd.notna(validated.loc[matches[0]]), None)
        return row.to_dict()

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

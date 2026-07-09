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
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema
from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.data.transaction_schema import (
    PurchaseChannel,
    PurchaseChannelSource,
)

DEFAULT_STORE_PATH = Path("outputs/estimate_requests/estimate_requests.csv")

VALID_CONFIDENCE_LEVELS = frozenset({"high", "medium", "low", "low-medium", "none"})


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
    manual_review_recommended: bool = False

    # full served response + serve-time provenance (JSON-encoded; G4)
    output_payload: Optional[str] = None
    provenance: Optional[str] = None

    # the collection loop: human correction and observed outcome
    human_override: Optional[float] = Field(default=None, ge=0)
    actual_invoice_amount: Optional[float] = Field(default=None, ge=0)
    actual_source: Optional[str] = None  # how the actual was obtained
    receipt_link: Optional[str] = None
    project_id: Optional[str] = None
    property_id: Optional[str] = None
    final_outcome_date: Optional[date] = None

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
            "purchase_channel": Column(str, Check.isin([c.value for c in PurchaseChannel])),
            "purchase_channel_source": Column(
                str, Check.isin([s.value for s in PurchaseChannelSource])
            ),
            # Stage-4 capture fields (provisional contract, pending Olga):
            "ts_request": Column(nullable=True, required=False),
            "output_payload": Column(str, nullable=True, required=False),
            "provenance": Column(str, nullable=True, required=False),
            "actual_source": Column(str, nullable=True, required=False),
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
    """Append-only CSV store, frame-validated on every write and load."""

    def __init__(self, path: str | Path = DEFAULT_STORE_PATH) -> None:
        self.path = Path(path)

    def append(self, record: EstimateRequestRecord) -> None:
        row = record.model_dump()
        row["purchase_channel"] = record.purchase_channel.value
        row["purchase_channel_source"] = record.purchase_channel_source.value
        frame = pd.DataFrame([row])
        if self.path.exists():
            frame = pd.concat([pd.read_csv(self.path), frame], ignore_index=True)
        estimate_requests_frame_schema().validate(frame)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(self.path, index=False)

    def load(self) -> pd.DataFrame:
        if not self.path.exists():
            return pd.DataFrame()
        return estimate_requests_frame_schema().validate(pd.read_csv(self.path))

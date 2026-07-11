"""Stage-2 callable estimator service (estimate-workflow shipping loop).

Exactly one stable callable — ``serve_estimate`` — plus a thin route
adapter (``estimate_route``: JSON dict in, JSON dict out) that any
transport can mount. The route adds ZERO modeling logic: it validates the
request contract and delegates. All estimation flows through
``pricing.resolve_price_for_location`` via ``pricing.product_contract`` —
there is no second estimation path in this module.

Contract honesty guards (G3/G4, "sourced-and-wired != informative"):
confidence and support are read from the resolver/product layer, never
fabricated; fallback and underpowered results surface in ``warnings`` and
``manual_review``; every response carries provenance (source_type ×
cost_role counts) and a ``fallback_level``.
"""

from __future__ import annotations

import re
from datetime import datetime  # noqa: F401 (serve_and_capture signature)
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore

import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema
from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.data.transaction_schema import PurchaseChannel
from realbooks_cost_model.pricing.product_contract import product_estimate

_ZIP_RE = re.compile(r"^\d{5}$")
_CITY_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,63}$")

GEOGRAPHY_FALLBACK_LEVELS = frozenset(
    {"nearest_zip", "zone", "county", "cbsa", "state"}
)


# ---------------------------------------------------------------------------
# Request contract (Pydantic v2 — G5 record boundary)
# ---------------------------------------------------------------------------
class JobContext(BaseModel):
    """Scope-first payload. All optional; never guessed."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    room_or_job_type: Optional[str] = None
    finish_tier: Optional[str] = None
    quantity: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = None
    property_type: Optional[str] = None


class EstimateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    location: str  # 5-digit ZIP or city name; validated, not free-text-trusted
    service_category: str = Field(min_length=2, max_length=64)
    sub_category: Optional[str] = Field(default=None, max_length=64)
    job_context: JobContext = Field(default_factory=JobContext)
    purchase_channel: PurchaseChannel = PurchaseChannel.unknown

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str) -> str:
        text = value.strip()
        if _ZIP_RE.match(text) or _CITY_RE.match(text):
            return text
        raise ValueError(
            "location must be a 5-digit ZIP or a plain city name "
            "(letters, spaces, . ' -)"
        )

    @property
    def zip_code(self) -> str:
        return self.location if _ZIP_RE.match(self.location) else ""


# ---------------------------------------------------------------------------
# Response contract (Pydantic v2 — G5 record boundary)
# ---------------------------------------------------------------------------
class EstimateRange(BaseModel):
    low: Optional[float] = None
    high: Optional[float] = None
    currency: str = "USD"


class Confidence(BaseModel):
    level: str
    reason: str


class Support(BaseModel):
    real_rows: int
    operator_entered: int
    vendor_class_backfill: int
    synthetic_rows_used_for_training: int
    geography_status: str


class Provenance(BaseModel):
    source_type_counts: dict[str, int]
    cost_role_counts: Optional[dict[str, int]] = None  # None: column absent upstream
    baseline_taxonomy_level: str
    baseline_reason: str
    selected_geo_level: Optional[str] = None


class EstimateResponse(BaseModel):
    predicted_cost: Optional[float] = None
    range: EstimateRange
    confidence: Confidence
    fallback_level: str
    support: Support
    provenance: Provenance
    warnings: list[str]
    manual_review: bool


# ---------------------------------------------------------------------------
# The one callable
# ---------------------------------------------------------------------------
def _fallback_level(product: dict[str, Any]) -> str:
    resolver = product.get("resolver") or {}
    level = resolver.get("selected_geo_level")
    if resolver.get("estimate_source") == "synthetic_scenario_prior":
        return "synthetic_scenario_prior"
    if level == "unresolved" or product["estimate"]["point_estimate"] is None:
        return "manual_review_required"
    if level in GEOGRAPHY_FALLBACK_LEVELS:
        return level
    if level == "zip":
        return "zip"
    # baseline tier: refined vs broad, per the promoted taxonomy
    return product.get("fallback_level", "service_category")


def _provenance_counts(transactions: pd.DataFrame, column: str) -> dict[str, int] | None:
    if column not in transactions.columns:
        return None
    counts = transactions[column].fillna("missing").astype(str).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


def serve_estimate(
    request: EstimateRequest,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    synthetic_scenario_priors: pd.DataFrame | None = None,
) -> EstimateResponse:
    product = product_estimate(
        request.service_category,
        request.zip_code,
        transactions,
        geo_reference,
        sub_category=request.sub_category,
        purchase_channel=request.purchase_channel.value,
        quantity=request.job_context.quantity,
        unit=request.job_context.unit,
        finish_level=request.job_context.finish_tier,
        synthetic_scenario_priors=synthetic_scenario_priors,
    )

    warnings = list(product["warnings"])
    if not request.zip_code:
        warnings.append(
            "city-level resolution not supported; provide a ZIP for geographic support"
        )
    level = _fallback_level(product)
    if level in GEOGRAPHY_FALLBACK_LEVELS:
        warnings.append(f"geography fallback (estimate served from the {level} tier)")

    return EstimateResponse(
        predicted_cost=product["estimate"]["point_estimate"],
        range=EstimateRange(
            low=product["estimate"]["low"],
            high=product["estimate"]["high"],
            currency=product["estimate"]["currency"],
        ),
        confidence=Confidence(**product["confidence"]),
        fallback_level=level,
        support=Support(**product["support"]),
        provenance=Provenance(
            source_type_counts=_provenance_counts(transactions, "source_type") or {},
            cost_role_counts=_provenance_counts(transactions, "cost_role"),
            baseline_taxonomy_level=product.get("baseline_taxonomy_level", "service_category"),
            baseline_reason=str(product.get("baseline_reason")),
            selected_geo_level=(product.get("resolver") or {}).get("selected_geo_level"),
        ),
        warnings=list(dict.fromkeys(warnings)),
        manual_review=bool(product["manual_review_recommended"])
        or level == "manual_review_required",
    )


# ---------------------------------------------------------------------------
# Thin route adapter: transport + validation ONLY (no modeling logic)
# ---------------------------------------------------------------------------
def estimate_route(
    payload: dict[str, Any],
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    synthetic_scenario_priors: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """JSON dict in -> JSON dict out. Raises pydantic.ValidationError on a
    malformed request; mounts unchanged on any HTTP framework."""
    request = EstimateRequest(**payload)
    response = serve_estimate(
        request, transactions, geo_reference, synthetic_scenario_priors
    )
    return response.model_dump()


# ---------------------------------------------------------------------------
# Stage-4 capture: EVERY served request produces exactly one validated log
# record (G2: actual request granularity only — the location is logged
# exactly as supplied, never expanded against any ZIP grid).
# ---------------------------------------------------------------------------
def serve_and_capture(
    request: EstimateRequest,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    store: "EstimateRequestStore",
    ts_request: "datetime",
    synthetic_scenario_priors: pd.DataFrame | None = None,
) -> EstimateResponse:
    """Serve one estimate and append exactly one capture record.

    ``ts_request`` is the true event time supplied by the caller (timestamp
    discipline: never substituted with the store-write time).
    """
    import json

    from realbooks_cost_model.data.estimate_requests import EstimateRequestRecord

    response = serve_estimate(
        request, transactions, geo_reference, synthetic_scenario_priors
    )
    record = EstimateRequestRecord(
        request_date=ts_request.date(),
        ts_request=ts_request,
        input_scope_fields=json.dumps(request.model_dump(mode="json"), sort_keys=True),
        estimate_returned=response.predicted_cost,
        estimate_low=response.range.low,
        estimate_high=response.range.high,
        confidence=response.confidence.level,
        fallback_level=response.fallback_level,
        manual_review_recommended=response.manual_review,
        output_payload=json.dumps(response.model_dump(mode="json"), sort_keys=True),
        provenance=json.dumps(response.provenance.model_dump(mode="json"), sort_keys=True),
        purchase_channel=request.purchase_channel,
    )
    store.append(record)
    return response


# ---------------------------------------------------------------------------
# Frame-level schema (Pandera — G5) for batches of serialized responses,
# shared with the Stage-4 capture path.
# ---------------------------------------------------------------------------
def responses_frame_schema() -> DataFrameSchema:
    return DataFrameSchema(
        columns={
            "predicted_cost": Column(float, Check.ge(0), nullable=True, coerce=True),
            "fallback_level": Column(str, nullable=False),
            "manual_review": Column(bool, coerce=True),
            "confidence_level": Column(str, nullable=False),
            "support_real_rows": Column(int, Check.ge(0), coerce=True),
        },
        strict=False,
        coerce=True,
        name="estimate_responses_v1",
    )

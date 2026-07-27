"""Stage-2 callable estimator service (estimate-workflow shipping loop).

Exactly one stable callable — ``serve_estimate`` — plus a thin route
adapter (``estimate_route``: JSON dict in, JSON dict out) that any
transport can mount. The route adds zero modeling logic: it validates the
request contract and delegates. Individual-expense estimates come from the
serialized positive-billing estimator and its paired calibrator. Geography
is returned as diagnostic context with a centrally fixed production weight
of zero.

Contract honesty guards (G3/G4, "sourced-and-wired != informative"):
confidence and support are read from the resolver/product layer, never
fabricated; fallback and underpowered results surface in ``warnings`` and
``manual_review``; every response carries provenance (source_type ×
cost_role counts) and a ``fallback_level``.
"""

from __future__ import annotations

import re
from datetime import datetime  # noqa: F401 (serve_and_capture signature)
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from realbooks_cost_model.data.estimate_requests import EstimateRequestStore

import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.transaction_schema import (
    PurchaseChannel,
    VALID_FINISH_LEVELS,
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
)
from realbooks_cost_model.governance import pilot_baseline as pilot
from realbooks_cost_model.geo.normalization import (
    normalize_florida_metro,
    normalize_geo_name,
    normalize_state,
)
from realbooks_cost_model.geo.zipcodes import normalize_zip_code
from realbooks_cost_model.pricing.product_contract import (
    job_grain_interval,
    recurring_cost_summary,
)
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import serving_policy as sp
from realbooks_cost_model.pricing.geographic_support import exclude_non_observed_sources

_ZIP_RE = re.compile(r"^\d{5}$")
_CITY_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,63}$")

GEOGRAPHY_FALLBACK_LEVELS = frozenset(
    {"nearest_zip", "zone", "county", "cbsa", "state"}
)

ESTIMATE_RESPONSE_SCHEMA_VERSION = "5.0.0"
LEGACY_ESTIMATE_RESPONSE_SCHEMA_VERSION = "4.0.0"
LINE_ITEM_MODEL_VERSION = pb.MODEL_VERSION
JOB_EPISODE_MODEL_VERSION = "descriptive-job-episode.v2"
RECURRING_MODEL_VERSION = "descriptive-recurring-billing.v2"
MIN_SUPPORT_FOR_UPPER_ALLOWANCE = 30
GEOGRAPHY_DIAGNOSTIC_VERSION = "geography-diagnostic-zero-weight.v1"


class EstimateGrain(StrEnum):
    """The economic object being estimated; never a cosmetic UI choice."""

    individual_expense = "individual_expense"
    project_task = "project_task"
    recurring_service = "recurring_service"


class EstimateUseTier(StrEnum):
    """Decision tier derived by the single precedence policy below."""

    manual_review = "manual_review"
    written_quote_required = "written_quote_required"
    planning_allowance = "planning_allowance"


class CostComposition(StrEnum):
    """User-declared composition; never inferred from vendor or amount."""

    material_only = "material_only"
    labor_only = "labor_only"
    labor_and_material = "labor_and_material"
    subcontracted_full_scope = "subcontracted_full_scope"
    other = "other"
    unknown = "unknown"
    not_applicable = "not_applicable"


class QuantityStatus(StrEnum):
    """Explicit request-time quantity missingness."""

    known = "known"
    unknown = "unknown"
    not_applicable = "not_applicable"


# ---------------------------------------------------------------------------
# Request contract (Pydantic v2 — G5 record boundary)
# ---------------------------------------------------------------------------
class JobContext(BaseModel):
    """Scope-first payload. All optional; never guessed."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    room_or_job_type: Optional[str] = None
    finish_tier: Optional[str] = None
    quantity: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Optional[str] = None
    quantity_status: QuantityStatus = QuantityStatus.unknown
    quantity_raw: Optional[str] = Field(default=None, max_length=128)
    unit_raw: Optional[str] = Field(default=None, max_length=128)
    quantity_conversion_method: Optional[str] = Field(default=None, max_length=64)
    quantity_conversion_version: Optional[str] = Field(default=None, max_length=64)
    property_type: Optional[str] = None
    room: Optional[str] = Field(default=None, max_length=128)
    building_system: Optional[str] = Field(default=None, max_length=128)
    finish_quality_tier: Optional[str] = None
    work_action: Optional[str] = None
    cost_composition: Optional[CostComposition] = None
    project_id: Optional[str] = Field(default=None, max_length=128)
    property_id: Optional[str] = Field(default=None, max_length=128)

    @model_validator(mode="before")
    @classmethod
    def preserve_raw_quantity_unit(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        if payload.get("quantity") is not None and payload.get("quantity_raw") is None:
            payload["quantity_raw"] = str(payload["quantity"])
        if payload.get("unit") is not None and payload.get("unit_raw") is None:
            payload["unit_raw"] = str(payload["unit"])
        return payload

    @field_validator("unit", mode="before")
    @classmethod
    def validate_unit(cls, value: object) -> str | None:
        return _controlled_optional("unit", value, VALID_SCOPE_UNITS)

    @field_validator("finish_quality_tier", mode="before")
    @classmethod
    def validate_finish(cls, value: object) -> str | None:
        return _controlled_optional(
            "finish_quality_tier", value, VALID_FINISH_LEVELS
        )

    @field_validator("work_action", mode="before")
    @classmethod
    def validate_work_action(cls, value: object) -> str | None:
        return _controlled_optional("work_action", value, VALID_REPAIR_OR_REPLACE)

    @field_validator(
        "room_or_job_type",
        "finish_tier",
        "property_type",
        "room",
        "building_system",
        "project_id",
        "property_id",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @model_validator(mode="after")
    def map_legacy_fields(self) -> "JobContext":
        """Preserve older payloads while exposing canonical intake names."""

        if self.room is None and self.room_or_job_type is not None:
            self.room = self.room_or_job_type
        if self.finish_quality_tier is None and self.finish_tier is not None:
            legacy = self.finish_tier.strip().lower()
            aliases = {"economy": "basic", "luxury": "premium"}
            legacy = aliases.get(legacy, legacy)
            if legacy not in VALID_FINISH_LEVELS:
                raise ValueError(
                    "finish_tier must map to the governed finish-quality vocabulary"
                )
            self.finish_quality_tier = legacy
        if self.quantity is not None:
            if self.unit in {None, "unknown", "not_applicable"}:
                raise ValueError(
                    "a positive quantity requires a controlled, applicable unit"
                )
            if self.quantity_status not in {
                QuantityStatus.unknown,
                QuantityStatus.known,
            }:
                raise ValueError(
                    "quantity_status must be known when quantity is supplied"
                )
            self.quantity_status = QuantityStatus.known
            if self.quantity_raw is None:
                self.quantity_raw = str(self.quantity)
            if self.unit_raw is None:
                self.unit_raw = self.unit
            self.quantity_conversion_method = (
                self.quantity_conversion_method or "identity"
            )
            self.quantity_conversion_version = (
                self.quantity_conversion_version or "scope-unit-normalization.v1"
            )
        elif self.unit not in {None, "unknown", "not_applicable"}:
            raise ValueError("quantity is required when a measurable unit is supplied")
        elif self.quantity_status == QuantityStatus.known:
            raise ValueError("quantity_status=known requires quantity and unit")
        if self.unit == "not_applicable" and self.quantity is None:
            self.quantity_status = QuantityStatus.not_applicable
        if self.quantity_status == QuantityStatus.not_applicable:
            if self.quantity is not None or self.unit not in {None, "not_applicable"}:
                raise ValueError(
                    "not_applicable quantity status cannot carry a measured quantity"
                )
            self.unit = "not_applicable"
        elif self.quantity_status == QuantityStatus.unknown and self.unit is None:
            self.unit = "unknown"
        return self


class EstimateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    location: str  # 5-digit ZIP or city name; validated, not free-text-trusted
    estimate_grain: EstimateGrain = EstimateGrain.individual_expense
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
    unique_properties: int = 0
    unique_vendors: int = 0
    largest_property_row_share: float = 1.0
    largest_vendor_row_share: float = 1.0
    largest_observation_dollar_share: float = 1.0
    time_span_days: int = 0


class Provenance(BaseModel):
    source_type_counts: dict[str, int]
    cost_role_counts: Optional[dict[str, int]] = None  # None: column absent upstream
    baseline_taxonomy_level: str
    baseline_reason: str
    selected_geo_level: Optional[str] = None


class FallbackTraceStep(BaseModel):
    """Compact, transport-safe projection of one resolver decision."""

    level: str
    decision: str
    reason: str
    support_count: int = 0
    identifier: Optional[str] = None


class DecisionGuidance(BaseModel):
    """One centrally governed next action for every interface."""

    code: str
    title: str
    body: str
    recommend_upper_allowance: bool = False


class ScopeInterpretation(BaseModel):
    """The controlled request-time scope read by the production model."""

    service_category: str
    sub_category: Optional[str] = None
    target_definition: str
    declared_scope: dict[str, Any] = Field(default_factory=dict)
    current_model_features: list[str] = Field(
        default_factory=lambda: list(pb.OFFICIAL_REQUEST_TIME_FEATURES)
    )
    unused_declared_fields: list[str] = Field(default_factory=list)


class IntervalUtilityDiagnostic(BaseModel):
    """Operational communication rule; never a calibration adjustment."""

    relative_interval_width: Optional[float] = None
    threshold: float
    threshold_version: str
    warning_status: bool
    warning_code: Optional[str] = None
    severity: str
    explanation: str
    next_action: str
    requested_next_information: list[str]
    broad_threshold: Optional[float] = None
    very_broad_threshold: Optional[float] = None


class HistoricalRangeEvidence(BaseModel):
    """Descriptive comparables; never the calibrated predictive interval."""

    low: float
    high: float
    n: int
    level: str
    method: str = "historical_p10_p90"


class DescriptiveReference(BaseModel):
    """A non-predictive benchmark that cannot populate estimate fields."""

    label: str = sp.DESCRIPTIVE_REFERENCE_LABEL
    value: Optional[float] = None
    low: Optional[float] = None
    high: Optional[float] = None
    n: int = 0
    basis: str


class GeographyDiagnostic(BaseModel):
    """Location evidence kept separate from the production estimator."""

    input_location: str
    normalized_zip: Optional[str] = None
    county: Optional[str] = None
    metro: Optional[str] = None
    state: Optional[str] = None
    geographic_precision: str
    category_zip_support: int = 0
    promotion_status: str = "not_promoted"
    production_weight: float = 0.0
    used_in_point_estimate: bool = False
    diagnostic_version: str = GEOGRAPHY_DIAGNOSTIC_VERSION
    statement: str = (
        "Geography is diagnostic only and has zero influence on the production point estimate."
    )


class EstimateResponse(BaseModel):
    estimate_request_id: Optional[str] = None
    estimate_grain: EstimateGrain
    interval_method: str
    estimate_available: bool = True
    product_status: sp.ProductStatus = sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE
    status_explanation: str = ""
    predicted_cost: Optional[float] = None
    range: EstimateRange
    historical_range: Optional[HistoricalRangeEvidence] = None
    descriptive_reference: Optional[DescriptiveReference] = None
    scope_interpretation: ScopeInterpretation
    geography_diagnostic: GeographyDiagnostic
    confidence: Confidence
    evidence_tier: Optional[pb.EvidenceTier] = None
    fallback_level: str
    fallback_reason: str
    estimate_basis: str
    subcategory_support_n: int = 0
    category_support_n: int = 0
    category_unique_properties: int = 0
    pooling_weight: float = 0.0
    interval_utility: IntervalUtilityDiagnostic
    support: Support
    provenance: Provenance
    warnings: list[str]
    manual_review: bool
    manual_review_reasons: list[str]
    fallback_trace: list[FallbackTraceStep]
    estimate_use_tier: EstimateUseTier
    decision_guidance: DecisionGuidance
    resolver_version: str
    schema_version: str = ESTIMATE_RESPONSE_SCHEMA_VERSION
    source_schema_version: Optional[str] = None
    serving_policy_version: str = sp.SERVING_POLICY_VERSION
    evidence_policy_version: str = sp.EVIDENCE_POLICY_VERSION
    feature_contract_version: str = sp.FEATURE_CONTRACT_VERSION
    interval_policy_version: str = iu.INTERVAL_UTILITY_POLICY_VERSION
    pilot_baseline_id: str = "not_pilot_baseline"
    model_version: str
    calibration_version: str
    validation_version: str
    artifact_id: str
    data_snapshot_date: str

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_response(cls, value: Any) -> Any:
        """Safely upgrade stored v4 responses, especially global fallbacks."""

        if not isinstance(value, dict) or value.get("schema_version") != (
            LEGACY_ESTIMATE_RESPONSE_SCHEMA_VERSION
        ):
            return value
        payload = dict(value)
        payload["source_schema_version"] = LEGACY_ESTIMATE_RESPONSE_SCHEMA_VERSION
        payload["schema_version"] = ESTIMATE_RESPONSE_SCHEMA_VERSION
        payload.setdefault("serving_policy_version", "legacy-response-migration.v1")
        payload.setdefault("evidence_policy_version", sp.EVIDENCE_POLICY_VERSION)
        payload.setdefault("feature_contract_version", sp.FEATURE_CONTRACT_VERSION)
        payload["pilot_baseline_id"] = "legacy_not_pilot"
        payload.setdefault(
            "interval_policy_version",
            (payload.get("interval_utility") or {}).get(
                "threshold_version", iu.LEGACY_INTERVAL_UTILITY_POLICY_VERSION
            ),
        )
        tier = payload.get("evidence_tier")
        status_by_tier = {
            pb.EvidenceTier.supported_subcategory.value:
                sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE.value,
            pb.EvidenceTier.partially_pooled_subcategory.value:
                sp.ProductStatus.LOW_CONFIDENCE_PLANNING_ESTIMATE.value,
            pb.EvidenceTier.parent_category_fallback.value:
                sp.ProductStatus.CATEGORY_LEVEL_PLANNING_ESTIMATE.value,
        }
        if tier == pb.EvidenceTier.global_fallback.value:
            old_point = payload.get("predicted_cost")
            historical = payload.get("historical_range") or {}
            old_utility = payload.get("interval_utility") or {}
            unavailable_utility = iu.unavailable_interval_utility(
                "Legacy global fallback migrated to governed abstention; "
                "interval severity is not applicable."
            ).to_dict()
            unavailable_utility["threshold"] = old_utility.get(
                "threshold", iu.LEGACY_INTERVAL_UTILITY_THRESHOLD
            )
            unavailable_utility["threshold_version"] = old_utility.get(
                "threshold_version", iu.LEGACY_INTERVAL_UTILITY_POLICY_VERSION
            )
            unavailable_utility["broad_threshold"] = None
            unavailable_utility["very_broad_threshold"] = None
            payload["descriptive_reference"] = {
                "value": old_point,
                "low": historical.get("low"),
                "high": historical.get("high"),
                "n": historical.get("n", 0),
                "basis": "migrated legacy global descriptive reference",
            }
            payload["predicted_cost"] = None
            payload["range"] = {"low": None, "high": None, "currency": "USD"}
            payload["historical_range"] = None
            payload["interval_utility"] = unavailable_utility
            payload["interval_method"] = "not_available_abstained"
            payload["estimate_available"] = False
            payload["product_status"] = (
                sp.ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE.value
            )
            payload["status_explanation"] = (
                "Legacy global fallback migrated to the governed abstention contract."
            )
        else:
            payload.setdefault("estimate_available", payload.get("predicted_cost") is not None)
            payload.setdefault(
                "product_status",
                status_by_tier.get(
                    tier, sp.ProductStatus.ABSTAIN_UNVALIDATED_GRAIN.value
                ),
            )
        return payload

    @model_validator(mode="after")
    def enforce_abstention_contract(self) -> "EstimateResponse":
        expected_status = {
            pb.EvidenceTier.supported_subcategory:
                sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE,
            pb.EvidenceTier.partially_pooled_subcategory:
                sp.ProductStatus.LOW_CONFIDENCE_PLANNING_ESTIMATE,
            pb.EvidenceTier.parent_category_fallback:
                sp.ProductStatus.CATEGORY_LEVEL_PLANNING_ESTIMATE,
            pb.EvidenceTier.global_fallback:
                sp.ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE,
        }
        if self.evidence_tier is not None:
            expected = expected_status[self.evidence_tier]
            if self.product_status != expected:
                raise ValueError(
                    f"{self.evidence_tier.value} requires product_status={expected.value}"
                )
        if self.product_status == sp.ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE:
            if self.estimate_available:
                raise ValueError("global abstention cannot mark an estimate available")
            if (
                self.predicted_cost is not None
                or self.range.low is not None
                or self.range.high is not None
            ):
                raise ValueError(
                    "global abstention cannot expose validated estimate fields"
                )
        elif self.evidence_tier is not None:
            if not self.estimate_available:
                raise ValueError(
                    "non-global positive-billing tiers must mark an estimate available"
                )
            if (
                self.predicted_cost is None
                or self.range.low is None
                or self.range.high is None
            ):
                raise ValueError(
                    "available positive-billing estimates require point and bounds"
                )
        return self


# ---------------------------------------------------------------------------
# The one callable
# ---------------------------------------------------------------------------
def _controlled_optional(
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


def _provenance_counts(transactions: pd.DataFrame, column: str) -> dict[str, int] | None:
    if column not in transactions.columns:
        return None
    counts = transactions[column].fillna("missing").astype(str).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


def _scope_interpretation(request: EstimateRequest) -> ScopeInterpretation:
    raw = request.job_context.model_dump(mode="json")
    legacy = {
        "room_or_job_type",
        "finish_tier",
        "quantity_status",
        "quantity_raw",
        "unit_raw",
        "quantity_conversion_method",
        "quantity_conversion_version",
    }
    declared = {
        name: value
        for name, value in raw.items()
        if value is not None and name not in legacy
    }
    unused = sorted(declared)
    if request.purchase_channel != PurchaseChannel.unknown:
        unused.append("purchase_channel")
    return ScopeInterpretation(
        service_category=pb.normalize_scope_token(request.service_category) or "unknown",
        sub_category=pb.normalize_scope_token(request.sub_category),
        target_definition=pb.TARGET_DEFINITION,
        declared_scope=declared,
        unused_declared_fields=unused,
    )


def _interval_diagnostic(
    point: float | None,
    low: float | None,
    high: float | None,
) -> IntervalUtilityDiagnostic:
    return IntervalUtilityDiagnostic(
        **iu.evaluate_interval_utility(point, low, high).to_dict()
    )


def _first_geo_value(row: pd.Series | None, names: tuple[str, ...]) -> Any:
    if row is None:
        return None
    for name in names:
        if name in row and pd.notna(row[name]):
            return row[name]
    return None


def _geography_diagnostic(
    request: EstimateRequest,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
) -> GeographyDiagnostic:
    """Resolve location metadata without allowing it to affect prediction."""

    normalized_zip: str | None = None
    if request.zip_code:
        try:
            normalized_zip = normalize_zip_code(request.zip_code)
        except ValueError:
            normalized_zip = None

    row: pd.Series | None = None
    if normalized_zip and not geo_reference.empty and "zip_code" in geo_reference:
        reference = geo_reference.copy()
        def safe_reference_zip(value: Any) -> str | None:
            try:
                return normalize_zip_code(value) if pd.notna(value) else None
            except (TypeError, ValueError):
                return None

        reference["_zip"] = reference["zip_code"].map(safe_reference_zip)
        matches = reference[reference["_zip"] == normalized_zip]
        if not matches.empty:
            row = matches.iloc[0]

    observed = exclude_non_observed_sources(transactions)
    support = 0
    if normalized_zip and {"service_category", "zip_code"}.issubset(observed.columns):
        category = pb.normalize_scope_token(request.service_category)

        def safe_zip(value: Any) -> str | None:
            try:
                return normalize_zip_code(value)
            except (TypeError, ValueError):
                return None

        support = int(
            (
                observed["service_category"].map(pb.normalize_scope_token).eq(category)
                & observed["zip_code"].map(safe_zip).eq(normalized_zip)
            ).sum()
        )

    county = normalize_geo_name(
        _first_geo_value(row, ("county_name", "county"))
    )
    metro = normalize_florida_metro(
        _first_geo_value(row, ("metro_area", "cbsa_name", "cbsa"))
    )
    state = normalize_state(_first_geo_value(row, ("state",)))
    precision = "zip_reference" if row is not None else (
        "zip_unresolved" if normalized_zip else "city_unresolved"
    )
    return GeographyDiagnostic(
        input_location=request.location,
        normalized_zip=normalized_zip,
        county=county,
        metro=metro,
        state=state,
        geographic_precision=precision,
        category_zip_support=support,
    )


def decide_next_action(
    *,
    predicted_cost: float | None,
    interval_low: float | None,
    interval_high: float | None,
    confidence_level: str,
    manual_review_reasons: list[str],
    support_count: int,
) -> tuple[EstimateUseTier, DecisionGuidance]:
    """Apply the interface-independent decision precedence contract.

    Precedence is intentionally strict: no estimate, low/none confidence,
    explicit review reasons, then medium-confidence planning.  An upper-bound
    allowance is recommended only when support and interval usability both
    clear conservative gates.
    """

    confidence = str(confidence_level).strip().lower()
    if predicted_cost is None:
        tier = EstimateUseTier.manual_review
        return tier, DecisionGuidance(
            code=tier.value,
            title="Manual review required",
            body="No defensible estimate is available for this request.",
        )
    if confidence in {"low", "none"}:
        tier = EstimateUseTier.written_quote_required
        return tier, DecisionGuidance(
            code=tier.value,
            title="Get a written quote before budgeting",
            body=(
                "The evidence is too limited or broad to use this range as a "
                "committed allowance."
            ),
        )
    if manual_review_reasons:
        tier = EstimateUseTier.manual_review
        return tier, DecisionGuidance(
            code=tier.value,
            title="Review this estimate before using it",
            body="The estimate triggered one or more governed review rules.",
        )

    interval_usable = (
        interval_low is not None
        and interval_high is not None
        and interval_low > 0
        and interval_high >= interval_low
        and interval_high / interval_low <= 25.0
    )
    adequately_supported = (
        confidence in {"medium", "high"}
        and support_count >= MIN_SUPPORT_FOR_UPPER_ALLOWANCE
        and interval_usable
    )
    tier = EstimateUseTier.planning_allowance
    if adequately_supported:
        return tier, DecisionGuidance(
            code=tier.value,
            title="Use the upper end as a planning allowance",
            body=(
                "The evidence is adequately supported for internal planning; "
                "replace the allowance with a written quote when scope is final."
            ),
            recommend_upper_allowance=True,
        )
    return tier, DecisionGuidance(
        code=tier.value,
        title="Use this range as a provisional planning allowance",
        body=(
            "The estimate may support early planning, but the upper end is not "
            "strong enough to recommend as a default allowance."
        ),
    )


def _job_grain_response(
    request: EstimateRequest,
    job_table: pd.DataFrame,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    *,
    data_snapshot_date: str,
) -> EstimateResponse:
    """Serve a project episode or recurring billing event, never both."""

    if request.estimate_grain == EstimateGrain.project_task:
        result = job_grain_interval(job_table, request.service_category)
        interval = result.get("planning_range")
        support_count = int(result.get("n_jobs", 0))
        status = str(result.get("status", "UNDERPOWERED"))
        confidence = str(result.get("confidence", "none"))
        model_version = JOB_EPISODE_MODEL_VERSION
        interval_method = "not_available_descriptive_only"
        fallback_level = "job_episode"
        taxonomy_level = "heuristic_job_episode"
        reason = (
            "Project work is estimated from derived 14-day job episodes; "
            "the episode boundary is heuristic."
        )
    else:
        result = recurring_cost_summary(job_table, request.service_category)
        interval = result.get("billing_range")
        support_count = int(result.get("n_billing_events", 0))
        status = str(result.get("status", "UNDERPOWERED"))
        confidence = str(result.get("confidence", "none"))
        model_version = RECURRING_MODEL_VERSION
        interval_method = "not_available_descriptive_only"
        fallback_level = "recurring_billing_event"
        taxonomy_level = "recurring_billing_summary"
        reason = "Recurring services are summarized as billing events, not projects."

    low = float(interval[0]) if interval else None
    high = float(interval[1]) if interval else None
    predicted = None
    review_reasons: list[str] = [
        "project/recurring route is descriptive only and has no validated predictive model"
    ]
    if status != "ok":
        needed = int(result.get("needed", 0))
        detail = f"; {needed} additional observations needed" if needed else ""
        review_reasons.append(f"{taxonomy_level} is underpowered{detail}")
    review_reasons.append("no predictive estimate available at the requested grain")

    decision_tier, decision = decide_next_action(
        predicted_cost=predicted,
        interval_low=low,
        interval_high=high,
        confidence_level=confidence,
        manual_review_reasons=review_reasons,
        support_count=support_count,
    )
    trace = [
        FallbackTraceStep(
            level=fallback_level,
            decision="descriptive_only",
            reason="not_validated_for_prediction",
            support_count=support_count,
            identifier=request.service_category,
        )
    ]
    warnings = [
        "This route is descriptive only; it is not a contractor quote or validated prediction.",
        reason,
    ]
    return EstimateResponse(
        estimate_grain=request.estimate_grain,
        interval_method=interval_method,
        estimate_available=False,
        product_status=sp.ProductStatus.ABSTAIN_UNVALIDATED_GRAIN,
        status_explanation=reason,
        predicted_cost=predicted,
        range=EstimateRange(),
        historical_range=(
            HistoricalRangeEvidence(
                low=low,
                high=high,
                n=support_count,
                level=fallback_level,
            )
            if low is not None and high is not None
            else None
        ),
        scope_interpretation=_scope_interpretation(request),
        geography_diagnostic=_geography_diagnostic(request, transactions, geo_reference),
        confidence=Confidence(level="none", reason=reason),
        evidence_tier=None,
        fallback_level="manual_review_required",
        fallback_reason="no validated predictive estimator exists at this grain",
        estimate_basis=taxonomy_level,
        interval_utility=_interval_diagnostic(None, None, None),
        support=Support(
            real_rows=support_count,
            operator_entered=support_count,
            vendor_class_backfill=0,
            synthetic_rows_used_for_training=0,
            geography_status="not_applicable",
        ),
        provenance=Provenance(
            source_type_counts={"realbooks_derived_job_table": support_count},
            baseline_taxonomy_level=taxonomy_level,
            baseline_reason=reason,
        ),
        warnings=warnings,
        manual_review=bool(review_reasons),
        manual_review_reasons=list(dict.fromkeys(review_reasons)),
        fallback_trace=trace,
        estimate_use_tier=decision_tier,
        decision_guidance=decision,
        resolver_version="descriptive-grain-router.v2",
        serving_policy_version=sp.SERVING_POLICY_VERSION,
        evidence_policy_version="not_applicable",
        feature_contract_version="not_applicable",
        interval_policy_version="not_applicable",
        pilot_baseline_id="not_applicable",
        model_version=model_version,
        calibration_version="not_applicable",
        validation_version="not_validated_for_prediction",
        artifact_id="not_applicable",
        data_snapshot_date=data_snapshot_date,
    )


def serve_estimate(
    request: EstimateRequest,
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    synthetic_scenario_priors: pd.DataFrame | None = None,
    *,
    job_table: pd.DataFrame | None = None,
    positive_billing_estimator: pb.PositiveBillingEstimator | None = None,
    data_snapshot_date: str = "unknown",
) -> EstimateResponse:
    if request.estimate_grain != EstimateGrain.individual_expense:
        if job_table is None:
            raise ValueError(
                f"job_table is required for estimate_grain={request.estimate_grain.value}"
            )
        return _job_grain_response(
            request,
            job_table,
            transactions,
            geo_reference,
            data_snapshot_date=data_snapshot_date,
        )

    observed = exclude_non_observed_sources(transactions)
    estimator = positive_billing_estimator or pb.fit_positive_billing_estimator(
        observed,
        data_snapshot_date=data_snapshot_date,
    )
    served_artifact_id = estimator.artifact_id or estimator.to_dict()["artifact_id"]
    served_pilot_baseline_id = (
        pilot.PILOT_BASELINE_ID
        if (
            served_artifact_id == pilot.FROZEN_ARTIFACT_ID
            and estimator.model_version == pilot.FROZEN_MODEL_VERSION
            and estimator.calibration_version == pilot.FROZEN_CALIBRATION_VERSION
            and estimator.validation_version == pilot.FROZEN_VALIDATION_VERSION
        )
        else "not_pilot_baseline"
    )
    prediction = estimator.predict(request.service_category, request.sub_category)
    policy = sp.apply_positive_billing_serving_policy(prediction)
    support = prediction.support
    support_count = support.n_events if support else 0
    warnings = (
        list(prediction.warnings) if policy.estimate_available else []
    ) + list(policy.warnings)
    warnings.append(
        (
            "This is an internal planning estimate, not a customer-facing quote engine."
            if policy.estimate_available
            else "This response records an abstention, not a customer-facing quote or validated estimate."
        )
    )
    warnings.append(
        "The target is conditional on a positive billing event; occurrence and full-project cost are not predicted."
    )
    if not request.zip_code:
        warnings.append(
            "City-only location is unresolved diagnostic metadata; provide a ZIP for geography evidence."
        )
    review_reasons: list[str] = list(policy.manual_review_reasons)
    if support is not None:
        if support.n_events < 25:
            review_reasons.append("fewer than 25 positive billing events support this scope")
        if support.n_properties <= 1 or support.largest_property_row_share > 0.50:
            review_reasons.append("scope evidence is concentrated in too few properties")
        if support.largest_observation_dollar_share > 0.50:
            review_reasons.append("one observation contributes more than half of scope dollars")
    interval_diagnostic = IntervalUtilityDiagnostic(**policy.interval_utility.to_dict())
    review_reasons = list(dict.fromkeys(review_reasons))
    decision_tier = EstimateUseTier(policy.estimate_use_tier)
    decision = DecisionGuidance(
        code=decision_tier.value,
        title=policy.next_action_title,
        body=policy.next_action_body,
    )

    historical = prediction.historical_range
    trace = [
        FallbackTraceStep(
            level=prediction.fallback_level,
            decision="accepted" if policy.estimate_available else "abstained",
            reason=prediction.fallback_reason,
            support_count=support_count,
            identifier=pb.normalize_scope_token(request.sub_category)
            or pb.normalize_scope_token(request.service_category),
        )
    ]

    return EstimateResponse(
        estimate_grain=request.estimate_grain,
        interval_method=policy.interval_method,
        estimate_available=policy.estimate_available,
        product_status=policy.product_status,
        status_explanation=policy.status_explanation,
        predicted_cost=policy.point_estimate,
        range=EstimateRange(
            low=policy.interval_low,
            high=policy.interval_high,
        ),
        historical_range=(
            HistoricalRangeEvidence(
                low=historical.low,
                high=historical.high,
                n=historical.n,
                level=historical.level,
            )
            if historical and policy.estimate_available
            else None
        ),
        descriptive_reference=(
            DescriptiveReference(
                value=policy.descriptive_reference_value,
                low=historical.low if historical else None,
                high=historical.high if historical else None,
                n=historical.n if historical else 0,
                basis=prediction.estimate_basis,
            )
            if not policy.estimate_available
            and policy.descriptive_reference_value is not None
            else None
        ),
        scope_interpretation=_scope_interpretation(request),
        geography_diagnostic=_geography_diagnostic(request, transactions, geo_reference),
        confidence=Confidence(
            level=policy.confidence_level,
            reason=(
                f"{support_count} events; calibration={prediction.calibration_level} "
                f"(n={prediction.calibration_n})"
            ),
        ),
        evidence_tier=prediction.evidence_tier,
        fallback_level=prediction.fallback_level,
        fallback_reason=prediction.fallback_reason,
        estimate_basis=prediction.estimate_basis,
        subcategory_support_n=prediction.subcategory_support_n,
        category_support_n=prediction.category_support_n,
        category_unique_properties=prediction.category_unique_properties,
        pooling_weight=prediction.subcategory_weight,
        interval_utility=interval_diagnostic,
        support=Support(
            real_rows=support_count,
            operator_entered=int(
                (_provenance_counts(observed, "source_type") or {}).get("internal_realbooks", 0)
            ),
            vendor_class_backfill=int(
                (_provenance_counts(observed, "source_type") or {}).get("vendor_class_backfill", 0)
            ),
            synthetic_rows_used_for_training=0,
            geography_status="diagnostic_only_zero_weight",
            unique_properties=support.n_properties if support else 0,
            unique_vendors=support.n_vendors if support else 0,
            largest_property_row_share=support.largest_property_row_share if support else 1.0,
            largest_vendor_row_share=support.largest_vendor_row_share if support else 1.0,
            largest_observation_dollar_share=(
                support.largest_observation_dollar_share if support else 1.0
            ),
            time_span_days=support.date_span_days if support else 0,
        ),
        provenance=Provenance(
            source_type_counts=_provenance_counts(observed, "source_type") or {},
            cost_role_counts=_provenance_counts(observed, "cost_role"),
            baseline_taxonomy_level=prediction.fallback_level,
            baseline_reason="governed category/subcategory partial pooling",
            selected_geo_level=None,
        ),
        warnings=list(dict.fromkeys(warnings)),
        manual_review=bool(review_reasons),
        manual_review_reasons=review_reasons,
        fallback_trace=trace,
        estimate_use_tier=decision_tier,
        decision_guidance=decision,
        resolver_version="positive-billing-scope-resolver.v1",
        schema_version=ESTIMATE_RESPONSE_SCHEMA_VERSION,
        serving_policy_version=sp.SERVING_POLICY_VERSION,
        evidence_policy_version=sp.EVIDENCE_POLICY_VERSION,
        feature_contract_version=sp.FEATURE_CONTRACT_VERSION,
        interval_policy_version=iu.INTERVAL_UTILITY_POLICY_VERSION,
        pilot_baseline_id=served_pilot_baseline_id,
        model_version=estimator.model_version,
        calibration_version=estimator.calibration_version,
        validation_version=estimator.validation_version,
        artifact_id=served_artifact_id,
        data_snapshot_date=estimator.data_snapshot_date,
    )


# ---------------------------------------------------------------------------
# Thin route adapter: transport + validation ONLY (no modeling logic)
# ---------------------------------------------------------------------------
def estimate_route(
    payload: dict[str, Any],
    transactions: pd.DataFrame,
    geo_reference: pd.DataFrame,
    synthetic_scenario_priors: pd.DataFrame | None = None,
    *,
    job_table: pd.DataFrame | None = None,
    positive_billing_estimator: pb.PositiveBillingEstimator | None = None,
    data_snapshot_date: str = "unknown",
) -> dict[str, Any]:
    """JSON dict in -> JSON dict out. Raises pydantic.ValidationError on a
    malformed request; mounts unchanged on any HTTP framework."""
    request = EstimateRequest(**payload)
    response = serve_estimate(
        request,
        transactions,
        geo_reference,
        synthetic_scenario_priors,
        job_table=job_table,
        positive_billing_estimator=positive_billing_estimator,
        data_snapshot_date=data_snapshot_date,
    )
    return response.model_dump(mode="json")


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
    *,
    job_table: pd.DataFrame | None = None,
    positive_billing_estimator: pb.PositiveBillingEstimator | None = None,
    data_snapshot_date: str = "unknown",
) -> EstimateResponse:
    """Serve one estimate and append exactly one capture record.

    ``ts_request`` is the true event time supplied by the caller (timestamp
    discipline: never substituted with the store-write time).
    """
    import json

    from realbooks_cost_model.data.estimate_requests import EstimateRequestRecord

    response = serve_estimate(
        request,
        transactions,
        geo_reference,
        synthetic_scenario_priors,
        job_table=job_table,
        positive_billing_estimator=positive_billing_estimator,
        data_snapshot_date=data_snapshot_date,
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
        evidence_tier=(
            response.evidence_tier.value if response.evidence_tier is not None else None
        ),
        estimate_available=response.estimate_available,
        product_status=response.product_status.value,
        interval_severity=response.interval_utility.severity,
        interval_warning_status=response.interval_utility.warning_status,
        manual_review_recommended=response.manual_review,
        estimate_grain=response.estimate_grain.value,
        service_category=request.service_category,
        sub_category=request.sub_category,
        quantity=request.job_context.quantity,
        unit=request.job_context.unit,
        quantity_status=request.job_context.quantity_status.value,
        quantity_raw=request.job_context.quantity_raw,
        unit_raw=request.job_context.unit_raw,
        quantity_conversion_method=request.job_context.quantity_conversion_method,
        quantity_conversion_version=request.job_context.quantity_conversion_version,
        room_or_system=request.job_context.room,
        room=request.job_context.room,
        building_system=request.job_context.building_system,
        finish_quality_tier=request.job_context.finish_quality_tier,
        work_action=request.job_context.work_action,
        cost_composition=(
            request.job_context.cost_composition.value
            if request.job_context.cost_composition is not None
            else None
        ),
        property_type=request.job_context.property_type,
        project_id=request.job_context.project_id,
        property_id=request.job_context.property_id,
        request_project_id=request.job_context.project_id,
        request_property_id=request.job_context.property_id,
        property_linkage_method=(
            "operator_entered" if request.job_context.property_id else None
        ),
        property_linkage_confidence=(
            "unknown" if request.job_context.property_id else None
        ),
        property_linkage_review_status=(
            "pending" if request.job_context.property_id else None
        ),
        project_linkage_method=(
            "operator_entered" if request.job_context.project_id else None
        ),
        project_linkage_confidence=(
            "unknown" if request.job_context.project_id else None
        ),
        project_linkage_review_status=(
            "pending" if request.job_context.project_id else None
        ),
        model_version=response.model_version,
        calibration_version=response.calibration_version,
        validation_version=response.validation_version,
        response_schema_version=response.schema_version,
        serving_policy_version=response.serving_policy_version,
        evidence_policy_version=response.evidence_policy_version,
        feature_contract_version=response.feature_contract_version,
        interval_policy_version=response.interval_policy_version,
        pilot_baseline_id=response.pilot_baseline_id,
        artifact_id=response.artifact_id,
        subcategory_support_n=response.subcategory_support_n,
        category_support_n=response.category_support_n,
        pooling_weight=response.pooling_weight,
        production_geography_weight=response.geography_diagnostic.production_weight,
        estimate_use_tier=response.estimate_use_tier.value,
        provenance=json.dumps(response.provenance.model_dump(mode="json"), sort_keys=True),
        purchase_channel=request.purchase_channel,
    )
    # The stable request identifier belongs to the served response as well as
    # the capture row so later invoices and receipts can enrich this exact
    # request instead of creating a disconnected duplicate.
    response.estimate_request_id = record.estimate_request_id
    record.output_payload = json.dumps(response.model_dump(mode="json"), sort_keys=True)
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

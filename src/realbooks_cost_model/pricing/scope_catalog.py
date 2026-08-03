"""Explainable predefined-scope pricing with governed operational feedback.

The Faster Freedom catalog is a static planning prior. Verified operational
outcomes can gradually earn weight through ``n_eff / (n_eff + k)``. Quotes and
manual adjustments are deliberately down-weighted, synthetic/fixture rows are
excluded, and anomalous evidence requires human review before it can influence
an estimate.

This module is separate from the frozen positive-billing pilot. Catalog
performance is not a claim of observed RealBooks accuracy.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.pricing.scope_evidence import (
    ScopeEvidenceSummary,
    select_scope_evidence,
)
from realbooks_cost_model.pricing.construction_taxonomy import (
    MedianPriceSummary,
    construction_family_for,
    construction_subcategory_for,
    geography_construction_rule,
    job_type_for,
    select_median_price,
)
from realbooks_cost_model.governance.median_artifact import VerifiedMedianArtifact


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCOPE_CATALOG_PATH = (
    REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
)

SCOPE_CATALOG_SCHEMA_VERSION = "scope-catalog.v2"
SCOPE_ESTIMATE_SCHEMA_VERSION = "scope-catalog-estimate.v2"
SCOPE_ESTIMATOR_VERSION = "static-geography-scope-credibility.v2"
SCOPE_FEEDBACK_POLICY_VERSION = "scope-market-feedback-weighting.v2"
SCOPE_ANOMALY_POLICY_VERSION = "scope-feedback-anomaly-review.v1"
SCOPE_GEOGRAPHY_POLICY_VERSION = "static-broad-geography-prior.v2"
SCOPE_INTERVAL_POLICY_VERSION = "descriptive-static-or-observed-range.v1"

DEFAULT_CREDIBILITY_K = 25.0
STATIC_RATIO_LOW = 0.25
STATIC_RATIO_HIGH = 4.0
ROBUST_Z_THRESHOLD = 3.5
MIN_ROBUST_PEERS = 5

REQUIRED_CATALOG_COLUMNS = frozenset(
    {
        "catalog_version",
        "scope_id",
        "category",
        "scope_name",
        "component",
        "operation",
        "work_action",
        "labor_trade",
        "material_class",
        "cost_composition",
        "finish_tier",
        "physical_scope",
        "basis_quantity",
        "unit",
        "static_unit_cost",
        "currency",
        "square_footage_role",
        "source_role",
        "source_name",
        "source_sheet",
        "source_cell",
        "source_snapshot_sha256",
        "active",
        "metadata_json",
    }
)


class EvidenceType(StrEnum):
    final_paid_amount = "final_paid_amount"
    invoice = "invoice"
    receipt = "receipt"
    user_entered_actual = "user_entered_actual"
    other_documented_source = "other_documented_source"
    contractor_quote = "contractor_quote"
    approved_estimate = "approved_estimate"
    manual_adjustment = "manual_adjustment"


EVIDENCE_WEIGHTS: dict[EvidenceType, float] = {
    EvidenceType.final_paid_amount: 1.0,
    EvidenceType.invoice: 1.0,
    EvidenceType.receipt: 0.9,
    EvidenceType.user_entered_actual: 0.5,
    EvidenceType.other_documented_source: 0.5,
    EvidenceType.contractor_quote: 0.25,
    EvidenceType.approved_estimate: 0.25,
    EvidenceType.manual_adjustment: 0.1,
}
FINALIZED_EVIDENCE = frozenset(
    {
        EvidenceType.final_paid_amount,
        EvidenceType.invoice,
        EvidenceType.receipt,
        EvidenceType.user_entered_actual,
        EvidenceType.other_documented_source,
    }
)
SUPPLEMENTARY_EVIDENCE = frozenset(
    {EvidenceType.contractor_quote, EvidenceType.approved_estimate}
)


def _optional_text(value: object) -> str | None:
    if value is None or (not isinstance(value, (dict, list)) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None


def _optional_float(value: object) -> float | None:
    if value is None or (not isinstance(value, bool) and pd.isna(value)):
        return None
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


class ScopeCatalogEntry(BaseModel):
    """One extensible predefined scope and its transparent static prior."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="allow")

    catalog_version: str
    effective_date: date | None = None
    scope_id: str = Field(min_length=3, max_length=160)
    category: str
    scope_name: str
    component: str
    operation: str
    work_action: str
    labor_trade: str
    material_class: str
    cost_composition: str
    finish_tier: str
    physical_scope: str
    basis_quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    static_unit_cost: float = Field(gt=0, allow_inf_nan=False)
    static_low_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    static_high_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    currency: str = "USD"
    square_footage_role: str
    source_role: str
    source_name: str
    source_sheet: str
    source_cell: str
    source_snapshot_sha256: str = Field(min_length=64, max_length=64)
    active: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_range(self) -> "ScopeCatalogEntry":
        if (
            self.static_low_cost is not None
            and self.static_high_cost is not None
            and self.static_low_cost > self.static_high_cost
        ):
            raise ValueError("static_low_cost cannot exceed static_high_cost")
        if self.source_role != "static_catalog_prior":
            raise ValueError("scope catalog rows must retain static_catalog_prior role")
        if self.square_footage_role == "direct_scope_quantity" and self.unit != "sqft":
            raise ValueError("direct square-footage roles must use unit=sqft")
        if self.unit != "sqft" and self.square_footage_role != "not_used":
            raise ValueError("non-square-foot scopes must not use square footage")
        return self


@dataclass(frozen=True)
class ScopeCatalog:
    """Validated catalog indexed by a stable scope identifier."""

    version: str
    entries: dict[str, ScopeCatalogEntry]
    source_path: Path

    def get(self, scope_id: str) -> ScopeCatalogEntry:
        try:
            entry = self.entries[scope_id]
        except KeyError as exc:
            raise KeyError(f"unknown scope_id: {scope_id}") from exc
        if not entry.active:
            raise ValueError(f"scope_id is inactive: {scope_id}")
        return entry

    def categories(self) -> list[str]:
        return list(dict.fromkeys(entry.category for entry in self.entries.values() if entry.active))

    def scopes_for_category(self, category: str) -> list[ScopeCatalogEntry]:
        return [
            entry
            for entry in self.entries.values()
            if entry.active and entry.category == category
        ]


def load_scope_catalog(
    path: str | Path = DEFAULT_SCOPE_CATALOG_PATH,
) -> ScopeCatalog:
    """Load and validate the checked-in predefined scope catalog."""

    source = Path(path)
    frame = pd.read_csv(source)
    missing = REQUIRED_CATALOG_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(f"scope catalog missing required columns: {sorted(missing)}")
    if frame.empty:
        raise ValueError("scope catalog cannot be empty")
    if frame["scope_id"].astype(str).duplicated().any():
        duplicates = sorted(
            frame.loc[frame["scope_id"].astype(str).duplicated(), "scope_id"]
            .astype(str)
            .unique()
        )
        raise ValueError(f"scope_id must be unique: {duplicates}")
    versions = sorted(frame["catalog_version"].dropna().astype(str).unique())
    if len(versions) != 1:
        raise ValueError(f"catalog must contain one version, found {versions}")

    entries: dict[str, ScopeCatalogEntry] = {}
    known_columns = REQUIRED_CATALOG_COLUMNS | {
        "effective_date",
        "static_low_cost",
        "static_high_cost",
    }
    for row in frame.to_dict(orient="records"):
        raw_metadata = _optional_text(row.pop("metadata_json", None))
        metadata = json.loads(raw_metadata) if raw_metadata else {}
        extras = {
            key: value
            for key, value in row.items()
            if key not in known_columns and _optional_text(value) is not None
        }
        metadata.update(extras)
        payload = {
            key: value
            for key, value in row.items()
            if key in known_columns and key != "metadata_json"
        }
        payload["static_low_cost"] = _optional_float(payload.get("static_low_cost"))
        payload["static_high_cost"] = _optional_float(payload.get("static_high_cost"))
        payload["active"] = _bool_value(payload.get("active"))
        payload["metadata"] = metadata
        entry = ScopeCatalogEntry(**payload)
        entries[entry.scope_id] = entry
    return ScopeCatalog(version=versions[0], entries=entries, source_path=source)


class GeographyAdjustment(BaseModel):
    """Broad-region static prior; nearby ZIP differences remain weight zero."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    multiplier: float = Field(default=1.0, ge=0.5, le=2.0, allow_inf_nan=False)
    status: str = "not_promoted"
    profile_id: str = "state:FL"
    profile_name: str = "Florida catalog anchor"
    geography_level: str = "state"
    state: str = Field(default="FL", pattern=r"^[A-Z]{2}$")
    metro_area: str | None = Field(default=None, max_length=160)
    source_role: str | None = Field(default=None, max_length=80)
    source_reference: str | None = Field(default=None, max_length=1000)
    state_multiplier: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    metro_labor_index: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    labor_share_prior: float = Field(default=0.5, ge=0, le=1)
    validation_reference: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_promotion(self) -> "GeographyAdjustment":
        if self.geography_level not in {"state", "metro"}:
            raise ValueError("geography_level must be state or metro")
        if self.status == "static_benchmark_prior":
            if self.source_role != "static_benchmark_geography_prior":
                raise ValueError(
                    "static benchmark geography requires "
                    "source_role=static_benchmark_geography_prior"
                )
            if not self.source_reference:
                raise ValueError(
                    "static benchmark geography requires a source reference"
                )
        elif not math.isclose(self.multiplier, 1.0):
            if self.status != "validated_broad_region":
                raise ValueError(
                    "a non-1.0 geography multiplier requires a governed static "
                    "benchmark prior or status=validated_broad_region"
                )
            if not self.validation_reference:
                raise ValueError(
                    "validated broad-region adjustments require a validation reference"
                )
        return self


class ScopeEstimateRequest(BaseModel):
    """Scope-first request. Square footage is accepted only for sqft scopes."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    scope_id: str
    construction_subcategory: str | None = None
    construction_confirmed: bool = False
    job_type: str | None = None
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    location: str | None = Field(default=None, max_length=128)
    project_id: str | None = Field(default=None, max_length=128)
    property_id: str | None = Field(default=None, max_length=128)
    geography: GeographyAdjustment = Field(default_factory=GeographyAdjustment)

    @field_validator("scope_id", "unit")
    @classmethod
    def require_text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("scope_id and unit cannot be blank")
        return text


@dataclass(frozen=True)
class ScopeFeedbackObservation:
    """One normalized request/outcome signal before credibility aggregation."""

    estimate_request_id: str
    scope_id: str
    geography_profile_id: str
    evidence_type: EvidenceType
    amount: float
    quantity: float
    unit: str
    normalized_unit_cost: float
    base_weight: float
    adjusted_weight: float
    finalized: bool
    manual_adjustment: bool
    review_status: str
    included: bool
    review_required: bool
    review_reasons: tuple[str, ...]
    static_ratio: float
    robust_z: float | None = None


class ScopeFeedbackSummary(BaseModel):
    finalized_outcomes: int
    supplementary_outcomes: int
    manual_adjustments: int
    included_observations: int
    excluded_observations: int
    pending_anomalies: int
    reviewed_anomalies: int
    effective_n: float
    documented_effective_n: float
    manual_effective_n: float
    manual_weight_cap: float
    observed_unit_cost: float | None = None


class ScopeCatalogEstimate(BaseModel):
    """Transport-safe output for the predefined-scope planning lane."""

    estimate_request_id: str | None = None
    schema_version: str = SCOPE_ESTIMATE_SCHEMA_VERSION
    catalog_schema_version: str = SCOPE_CATALOG_SCHEMA_VERSION
    catalog_version: str
    estimator_version: str = SCOPE_ESTIMATOR_VERSION
    feedback_policy_version: str = SCOPE_FEEDBACK_POLICY_VERSION
    anomaly_policy_version: str = SCOPE_ANOMALY_POLICY_VERSION
    geography_policy_version: str = SCOPE_GEOGRAPHY_POLICY_VERSION
    interval_policy_version: str = SCOPE_INTERVAL_POLICY_VERSION
    scope_id: str
    construction_family: str
    construction_subcategory: str | None
    construction_suggestion: str | None = None
    construction_confirmed: bool = False
    job_type: str | None
    starting_price_summary: MedianPriceSummary | None = None
    category: str
    scope_name: str
    component: str
    operation: str
    work_action: str
    labor_trade: str
    material_class: str
    cost_composition: str
    finish_tier: str
    physical_scope: str
    quantity: float
    unit: str
    static_unit_cost: float
    geographic_static_unit_cost: float
    base_static_total: float
    static_total: float
    observed_unit_cost: float | None = None
    credibility_weight: float
    static_weight: float
    estimated_unit_cost: float
    estimated_total: float
    planning_low: float | None = None
    planning_high: float | None = None
    interval_method: str
    square_footage_role: str
    geography_multiplier: float
    geography_status: str
    geography_used: bool
    geography_profile_id: str
    geography_profile_name: str
    geography_level: str
    geography_state: str
    geography_metro_area: str | None = None
    geography_source_role: str | None = None
    geography_source_reference: str | None = None
    realbooks_proxy: ScopeEvidenceSummary | None = None
    synthetic_scenario: ScopeEvidenceSummary | None = None
    feedback: ScopeFeedbackSummary
    manual_review_required: bool
    manual_review_reasons: list[str]
    explanation_steps: list[str]
    source_role: str
    source_name: str
    source_sheet: str
    source_cell: str
    source_snapshot_sha256: str
    data_role_statement: str = (
        "The catalog and broad-geography factor are static planning priors. "
        "Historical proxies and synthetic scenarios are descriptive only; only "
        "eligible direct operational feedback earns observed-data weight."
    )
    accuracy_statement: str = (
        "This output is not a customer quote or a claim of observed production accuracy."
    )


def _row_value(row: pd.Series, key: str) -> object:
    return row[key] if key in row.index else None


def _scope_id_from_row(row: pd.Series) -> str | None:
    direct = _optional_text(_row_value(row, "scope_id"))
    if direct:
        return direct
    raw = _optional_text(_row_value(row, "input_scope_fields"))
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return _optional_text(payload.get("scope_id"))


def _request_scope_payload(row: pd.Series) -> dict[str, Any]:
    raw = _optional_text(_row_value(row, "input_scope_fields"))
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _geography_profile_from_row(row: pd.Series) -> str:
    direct = _optional_text(_row_value(row, "geography_profile_id"))
    if direct:
        return direct
    payload = _request_scope_payload(row)
    geography = payload.get("geography")
    if isinstance(geography, dict):
        profile_id = _optional_text(geography.get("profile_id"))
        if profile_id:
            return profile_id
    return "unassigned"


def _served_static_unit_cost(row: pd.Series, fallback: float) -> float:
    raw = _optional_text(_row_value(row, "output_payload"))
    if not raw:
        return fallback
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return fallback
    if not isinstance(payload, dict):
        return fallback
    value = _optional_float(payload.get("geographic_static_unit_cost"))
    return value if value is not None and value > 0 else fallback


def _feedback_candidate(
    row: pd.Series,
    catalog: ScopeCatalog,
) -> ScopeFeedbackObservation | None:
    scope_id = _scope_id_from_row(row)
    if not scope_id or scope_id not in catalog.entries:
        return None
    entry = catalog.get(scope_id)
    request_id = _optional_text(_row_value(row, "estimate_request_id")) or "unknown"

    actual = _optional_float(_row_value(row, "actual_amount"))
    if actual is None:
        actual = _optional_float(_row_value(row, "actual_invoice_amount"))
    amount_type = _optional_text(_row_value(row, "actual_amount_type"))
    human_override = _optional_float(_row_value(row, "human_override"))
    if actual is not None and amount_type in {item.value for item in EvidenceType if item != EvidenceType.manual_adjustment}:
        evidence_type = EvidenceType(amount_type)
        amount = actual
    elif human_override is not None:
        evidence_type = EvidenceType.manual_adjustment
        amount = human_override
    else:
        return None

    outcome_quantity = _optional_float(_row_value(row, "outcome_quantity"))
    request_quantity = _optional_float(_row_value(row, "quantity"))
    quantity = outcome_quantity or request_quantity
    outcome_unit = _optional_text(_row_value(row, "outcome_unit"))
    request_unit = _optional_text(_row_value(row, "unit"))
    unit = outcome_unit or request_unit or ""
    review_status = (
        _optional_text(_row_value(row, "review_status")) or "unreviewed"
    ).lower()
    reasons: list[str] = []

    if quantity is None or quantity <= 0:
        reasons.append("missing_or_invalid_quantity")
    if unit != entry.unit:
        reasons.append("unit_mismatch")
    if amount <= 0:
        reasons.append("nonpositive_amount")
    if evidence_type in FINALIZED_EVIDENCE and (
        _optional_text(_row_value(row, "outcome_status")) != "completed"
    ):
        reasons.append("finalized_amount_without_completed_status")
    if evidence_type in FINALIZED_EVIDENCE:
        property_id = _optional_text(_row_value(row, "property_id")) or _optional_text(
            _row_value(row, "request_property_id")
        )
        project_id = _optional_text(_row_value(row, "project_id")) or _optional_text(
            _row_value(row, "request_project_id")
        )
        if property_id is None and project_id is None:
            reasons.append("missing_stable_property_or_project_linkage")
    if (
        _bool_value(_row_value(row, "is_fixture"))
        or _bool_value(_row_value(row, "is_synthetic"))
        or _bool_value(_row_value(row, "is_backfilled_prediction"))
        or (
            _optional_text(_row_value(row, "record_origin"))
            not in {None, "live_request"}
        )
    ):
        reasons.append("non_operational_record")

    safe_quantity = quantity if quantity is not None and quantity > 0 else 1.0
    normalized_unit_cost = amount * entry.basis_quantity / safe_quantity
    return ScopeFeedbackObservation(
        estimate_request_id=request_id,
        scope_id=scope_id,
        geography_profile_id=_geography_profile_from_row(row),
        evidence_type=evidence_type,
        amount=amount,
        quantity=safe_quantity,
        unit=unit,
        normalized_unit_cost=normalized_unit_cost,
        base_weight=EVIDENCE_WEIGHTS[evidence_type],
        adjusted_weight=0.0,
        finalized=evidence_type in FINALIZED_EVIDENCE,
        manual_adjustment=evidence_type == EvidenceType.manual_adjustment,
        review_status=review_status,
        included=False,
        review_required=bool(reasons),
        review_reasons=tuple(reasons),
        static_ratio=(
            normalized_unit_cost / _served_static_unit_cost(row, entry.static_unit_cost)
        ),
    )


def build_scope_feedback_observations(
    frame: pd.DataFrame | None,
    catalog: ScopeCatalog,
) -> list[ScopeFeedbackObservation]:
    """Normalize, anomaly-check, and gate operational feedback evidence."""

    if frame is None or frame.empty:
        return []
    candidates = [
        candidate
        for _, row in frame.iterrows()
        if (candidate := _feedback_candidate(row, catalog)) is not None
    ]
    by_scope: dict[tuple[str, str], list[ScopeFeedbackObservation]] = {}
    for candidate in candidates:
        by_scope.setdefault(
            (candidate.scope_id, candidate.geography_profile_id),
            [],
        ).append(candidate)

    result: list[ScopeFeedbackObservation] = []
    for _, observations in by_scope.items():
        peer_exclusions = {
            "non_operational_record",
            "finalized_amount_without_completed_status",
            "unit_mismatch",
            "missing_or_invalid_quantity",
            "nonpositive_amount",
            "missing_stable_property_or_project_linkage",
        }
        peer_logs = np.asarray(
            [
                math.log(obs.normalized_unit_cost)
                for obs in observations
                if obs.normalized_unit_cost > 0
                and not obs.manual_adjustment
                and not peer_exclusions.intersection(obs.review_reasons)
            ],
            dtype=float,
        )
        peer_median = float(np.median(peer_logs)) if len(peer_logs) else None
        peer_mad = (
            float(np.median(np.abs(peer_logs - peer_median)))
            if peer_median is not None
            else None
        )
        for observation in observations:
            reasons = list(observation.review_reasons)
            robust_z: float | None = None
            if (
                len(peer_logs) >= MIN_ROBUST_PEERS
                and peer_mad is not None
                and peer_mad > 0
                and observation.normalized_unit_cost > 0
            ):
                robust_z = (
                    0.6745
                    * (math.log(observation.normalized_unit_cost) - peer_median)
                    / peer_mad
                )
            if (
                observation.static_ratio < STATIC_RATIO_LOW
                or observation.static_ratio > STATIC_RATIO_HIGH
            ):
                reasons.append("extreme_static_prior_ratio")
            if robust_z is not None and abs(robust_z) > ROBUST_Z_THRESHOLD:
                reasons.append("robust_peer_outlier")

            anomaly_reasons = {
                "extreme_static_prior_ratio",
                "robust_peer_outlier",
                "unit_mismatch",
                "missing_or_invalid_quantity",
                "nonpositive_amount",
                "missing_stable_property_or_project_linkage",
            }
            requires_review = bool(anomaly_reasons.intersection(reasons))
            hard_exclusion = bool(
                {
                    "non_operational_record",
                    "finalized_amount_without_completed_status",
                    "unit_mismatch",
                    "missing_or_invalid_quantity",
                    "nonpositive_amount",
                    "missing_stable_property_or_project_linkage",
                }.intersection(reasons)
            )
            if observation.review_status == "rejected":
                included = False
            elif hard_exclusion:
                included = False
            elif requires_review and observation.review_status != "verified":
                included = False
            else:
                included = True
            result.append(
                replace(
                    observation,
                    adjusted_weight=observation.base_weight if included else 0.0,
                    included=included,
                    review_required=requires_review,
                    review_reasons=tuple(dict.fromkeys(reasons)),
                    robust_z=robust_z,
                )
            )
    return result


def build_scope_review_queue(
    frame: pd.DataFrame | None,
    catalog: ScopeCatalog,
) -> pd.DataFrame:
    """Return private anomaly-review work items; no evidence is auto-promoted."""

    rows = [
        {
            "estimate_request_id": observation.estimate_request_id,
            "scope_id": observation.scope_id,
            "geography_profile_id": observation.geography_profile_id,
            "evidence_type": observation.evidence_type.value,
            "static_ratio": observation.static_ratio,
            "robust_z": observation.robust_z,
            "review_status": observation.review_status,
            "review_reasons": "|".join(observation.review_reasons),
            "currently_included": observation.included,
        }
        for observation in build_scope_feedback_observations(frame, catalog)
        if observation.review_required
        and observation.review_status not in {"verified", "rejected"}
    ]
    return pd.DataFrame(rows)


def _weighted_quantile(
    values: Iterable[float],
    weights: Iterable[float],
    quantile: float,
) -> float:
    value_array = np.asarray(list(values), dtype=float)
    weight_array = np.asarray(list(weights), dtype=float)
    order = np.argsort(value_array)
    value_array = value_array[order]
    weight_array = weight_array[order]
    cumulative = np.cumsum(weight_array)
    threshold = quantile * float(weight_array.sum())
    return float(value_array[np.searchsorted(cumulative, threshold, side="left")])


def estimate_scope_cost(
    request: ScopeEstimateRequest,
    catalog: ScopeCatalog,
    feedback_frame: pd.DataFrame | None = None,
    *,
    credibility_k: float = DEFAULT_CREDIBILITY_K,
    realbooks_aggregates: pd.DataFrame | None = None,
    synthetic_aggregates: pd.DataFrame | None = None,
    median_price_table: VerifiedMedianArtifact | None = None,
) -> ScopeCatalogEstimate:
    """Blend a construction-aware starting median with direct outcomes."""

    if median_price_table is not None and not isinstance(median_price_table, VerifiedMedianArtifact):
        raise ValueError("median pricing requires a SHA-verified artifact wrapper")

    entry = catalog.get(request.scope_id)
    if request.unit != entry.unit:
        raise ValueError(
            f"scope {entry.scope_id} requires unit={entry.unit!r}, "
            f"received {request.unit!r}"
        )
    if credibility_k <= 0 or not math.isfinite(credibility_k):
        raise ValueError("credibility_k must be finite and positive")

    construction_family = construction_family_for(entry.category, entry.scope_name)
    catalog_subcategory = construction_subcategory_for(
        entry.material_class, entry.scope_id
    )
    construction_rule = geography_construction_rule(
        state=request.geography.state,
        construction_family=construction_family,
        catalog_subcategory=catalog_subcategory,
    )
    construction_subcategory = (
        request.construction_subcategory if request.construction_confirmed else None
    )
    if request.construction_confirmed and construction_subcategory is None:
        raise ValueError("construction_confirmed requires a construction subcategory")
    if construction_subcategory is not None and construction_subcategory not in construction_rule.applicable_subcategories:
        raise ValueError(
            f"construction subcategory {construction_subcategory!r} is not "
            f"applicable to {construction_family} in {request.geography.state}"
        )
    resolved_job_type = request.job_type
    starting_price_summary = select_median_price(
        median_price_table.frame if median_price_table is not None else None,
        scope_id=entry.scope_id,
        construction_subcategory=construction_subcategory,
        job_type=resolved_job_type,
    )
    starting_unit_cost = (
        starting_price_summary.median_unit_cost
        if starting_price_summary is not None
        else entry.static_unit_cost
    )

    observations = [
        observation
        for observation in build_scope_feedback_observations(feedback_frame, catalog)
        if observation.scope_id == entry.scope_id
        and observation.geography_profile_id == request.geography.profile_id
    ]
    included = [observation for observation in observations if observation.included]
    documented = [
        observation for observation in included if not observation.manual_adjustment
    ]
    manual = [observation for observation in included if observation.manual_adjustment]
    documented_effective_n = sum(item.base_weight for item in documented)
    manual_raw_weight = sum(item.base_weight for item in manual)
    manual_weight_cap = max(0.5, 0.25 * documented_effective_n)
    manual_effective_n = min(manual_raw_weight, manual_weight_cap)
    manual_scale = (
        manual_effective_n / manual_raw_weight if manual_raw_weight > 0 else 0.0
    )
    weighted_rows = [
        (item, item.base_weight)
        for item in documented
    ] + [
        (item, item.base_weight * manual_scale)
        for item in manual
    ]
    effective_n = sum(weight for _, weight in weighted_rows)
    observed_unit_cost = (
        sum(item.normalized_unit_cost * weight for item, weight in weighted_rows)
        / effective_n
        if effective_n > 0
        else None
    )
    credibility_weight = (
        effective_n / (effective_n + credibility_k) if effective_n > 0 else 0.0
    )
    static_weight = 1.0 - credibility_weight
    geography_multiplier = request.geography.multiplier
    geographic_static_unit_cost = starting_unit_cost * geography_multiplier
    estimated_unit_cost = (
        geographic_static_unit_cost
        if observed_unit_cost is None
        else static_weight * geographic_static_unit_cost
        + credibility_weight * observed_unit_cost
    )
    estimated_total = (
        estimated_unit_cost
        * request.quantity
        / entry.basis_quantity
    )
    base_static_total = (
        starting_unit_cost * request.quantity / entry.basis_quantity
    )
    static_total = base_static_total * geography_multiplier

    finalized = [item for item in included if item.finalized]
    planning_low: float | None = None
    planning_high: float | None = None
    interval_method = "not_available_static_point_only"
    if len(finalized) >= MIN_ROBUST_PEERS:
        final_values = [item.normalized_unit_cost for item in finalized]
        final_weights = [item.base_weight for item in finalized]
        observed_low = _weighted_quantile(final_values, final_weights, 0.10)
        observed_high = _weighted_quantile(final_values, final_weights, 0.90)
        static_low = (
            entry.static_low_cost or entry.static_unit_cost
        ) * geography_multiplier
        static_high = (
            entry.static_high_cost or entry.static_unit_cost
        ) * geography_multiplier
        planning_low = (
            static_weight * static_low + credibility_weight * observed_low
        ) * request.quantity / entry.basis_quantity
        planning_high = (
            static_weight * static_high + credibility_weight * observed_high
        ) * request.quantity / entry.basis_quantity
        interval_method = "descriptive_weighted_finalized_p10_p90"
    elif entry.static_low_cost is not None and entry.static_high_cost is not None:
        planning_low = (
            entry.static_low_cost
            * request.quantity
            / entry.basis_quantity
            * geography_multiplier
        )
        planning_high = (
            entry.static_high_cost
            * request.quantity
            / entry.basis_quantity
            * geography_multiplier
        )
        interval_method = "static_catalog_range"

    pending_anomalies = sum(
        item.review_required and item.review_status not in {"verified", "rejected"}
        for item in observations
    )
    reviewed_anomalies = sum(
        item.review_required and item.review_status == "verified"
        for item in observations
    )
    review_reasons: list[str] = []
    if not finalized:
        review_reasons.append(
            "No eligible finalized operational outcomes support this scope yet."
        )
    if pending_anomalies:
        review_reasons.append(
            f"{pending_anomalies} unusual feedback record(s) are excluded pending human review."
        )
    if planning_low is None or planning_high is None:
        review_reasons.append(
            "The source provides a static point, not a validated planning interval."
        )
    if entry.cost_composition == "unknown":
        review_reasons.append(
            "The source does not split labor and material costs; collect that composition."
        )

    realbooks_proxy = select_scope_evidence(
        realbooks_aggregates,
        scope_id=entry.scope_id,
        geography_profile_id=request.geography.profile_id,
        fallback_profile_id="all:realbooks",
    )
    synthetic_scenario = select_scope_evidence(
        synthetic_aggregates,
        scope_id=entry.scope_id,
        geography_profile_id=request.geography.profile_id,
    )

    explanation_steps = [
        (
            f"Starting {'aggregated median' if starting_price_summary else 'catalog fallback'}: "
            f"${starting_unit_cost:,.2f} per "
            f"{entry.basis_quantity:g} {entry.unit}."
        ),
        (
            f"Construction hierarchy: {construction_family} / "
            f"{construction_subcategory} / {resolved_job_type}; "
            f"fallback={starting_price_summary.fallback_level if starting_price_summary else 'static_catalog_prior'}."
        ),
        (
            f"Broad-geography static factor={geography_multiplier:.4f} for "
            f"{request.geography.profile_name}; geographic static unit cost="
            f"${geographic_static_unit_cost:,.2f}."
        ),
        (
            f"Eligible feedback effective n={effective_n:.3f}; credibility "
            f"weight={credibility_weight:.4f} using n_eff/(n_eff+{credibility_k:g})."
        ),
        (
            "Finalized paid/invoice evidence has the highest weight; quotes and "
            "manual adjustments are supplementary and down-weighted."
        ),
        (
            "ZIP-level differences have no price effect. The initial broad-market "
            "factor is a benchmark prior; only direct same-market finalized "
            "outcomes can gradually replace its weight."
        ),
    ]

    return ScopeCatalogEstimate(
        catalog_version=catalog.version,
        scope_id=entry.scope_id,
        construction_family=construction_family,
        construction_subcategory=construction_subcategory,
        construction_suggestion=construction_rule.default_subcategory,
        construction_confirmed=request.construction_confirmed,
        job_type=resolved_job_type,
        starting_price_summary=starting_price_summary,
        category=entry.category,
        scope_name=entry.scope_name,
        component=entry.component,
        operation=entry.operation,
        work_action=entry.work_action,
        labor_trade=entry.labor_trade,
        material_class=entry.material_class,
        cost_composition=entry.cost_composition,
        finish_tier=entry.finish_tier,
        physical_scope=entry.physical_scope,
        quantity=request.quantity,
        unit=request.unit,
        static_unit_cost=entry.static_unit_cost,
        geographic_static_unit_cost=geographic_static_unit_cost,
        base_static_total=base_static_total,
        static_total=static_total,
        observed_unit_cost=observed_unit_cost,
        credibility_weight=credibility_weight,
        static_weight=static_weight,
        estimated_unit_cost=estimated_unit_cost,
        estimated_total=estimated_total,
        planning_low=planning_low,
        planning_high=planning_high,
        interval_method=interval_method,
        square_footage_role=entry.square_footage_role,
        geography_multiplier=geography_multiplier,
        geography_status=request.geography.status,
        geography_used=not math.isclose(geography_multiplier, 1.0),
        geography_profile_id=request.geography.profile_id,
        geography_profile_name=request.geography.profile_name,
        geography_level=request.geography.geography_level,
        geography_state=request.geography.state,
        geography_metro_area=request.geography.metro_area,
        geography_source_role=request.geography.source_role,
        geography_source_reference=request.geography.source_reference,
        realbooks_proxy=realbooks_proxy,
        synthetic_scenario=synthetic_scenario,
        feedback=ScopeFeedbackSummary(
            finalized_outcomes=sum(item.finalized for item in included),
            supplementary_outcomes=sum(
                item.evidence_type in SUPPLEMENTARY_EVIDENCE for item in included
            ),
            manual_adjustments=len(manual),
            included_observations=len(included),
            excluded_observations=len(observations) - len(included),
            pending_anomalies=pending_anomalies,
            reviewed_anomalies=reviewed_anomalies,
            effective_n=effective_n,
            documented_effective_n=documented_effective_n,
            manual_effective_n=manual_effective_n,
            manual_weight_cap=manual_weight_cap,
            observed_unit_cost=observed_unit_cost,
        ),
        manual_review_required=bool(review_reasons),
        manual_review_reasons=review_reasons,
        explanation_steps=explanation_steps,
        source_role=entry.source_role,
        source_name=entry.source_name,
        source_sheet=entry.source_sheet,
        source_cell=entry.source_cell,
        source_snapshot_sha256=entry.source_snapshot_sha256,
    )


def build_scope_catalog_request_record(
    request: ScopeEstimateRequest,
    estimate: ScopeCatalogEstimate,
    *,
    request_time: datetime | None = None,
    record_origin: str = "live_request",
    is_fixture: bool = False,
) -> Any:
    """Project a catalog estimate into the existing immutable request store."""

    from realbooks_cost_model.data.estimate_requests import EstimateRequestRecord

    timestamp = request_time or datetime.now(timezone.utc)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("request_time must be timezone-aware")
    confidence = (
        "medium"
        if estimate.feedback.finalized_outcomes >= 10
        else "low"
    )
    payload = {
        "scope_id": request.scope_id,
        "construction_subcategory": request.construction_subcategory,
        "job_type": request.job_type,
        "quantity": request.quantity,
        "unit": request.unit,
        "location": request.location,
        "project_id": request.project_id,
        "property_id": request.property_id,
        "geography": request.geography.model_dump(),
    }
    return EstimateRequestRecord(
        request_date=timestamp.date(),
        ts_request=timestamp,
        record_origin=record_origin,
        is_fixture=is_fixture,
        input_scope_fields=json.dumps(payload, sort_keys=True),
        estimate_returned=estimate.estimated_total,
        estimate_low=estimate.planning_low,
        estimate_high=estimate.planning_high,
        confidence=confidence,
        fallback_level="predefined_scope_catalog",
        estimate_available=True,
        product_status="PLANNING_ESTIMATE_AVAILABLE",
        interval_severity=(
            "NOT_AVAILABLE"
            if estimate.planning_low is None
            else "BROAD"
        ),
        interval_warning_status=estimate.planning_low is None,
        manual_review_recommended=estimate.manual_review_required,
        estimate_grain="project_task",
        service_category=estimate.category.lower().replace(" ", "_"),
        sub_category=estimate.scope_id,
        quantity=request.quantity,
        unit=request.unit,
        quantity_status="known",
        quantity_raw=str(request.quantity),
        unit_raw=request.unit,
        quantity_conversion_method="identity",
        quantity_conversion_version="scope-unit-normalization.v1",
        model_version=SCOPE_ESTIMATOR_VERSION,
        calibration_version="not_calibrated_static_catalog",
        validation_version="simulation_and_feedback_only",
        response_schema_version=SCOPE_ESTIMATE_SCHEMA_VERSION,
        serving_policy_version=SCOPE_FEEDBACK_POLICY_VERSION,
        evidence_policy_version=SCOPE_ANOMALY_POLICY_VERSION,
        feature_contract_version=SCOPE_CATALOG_SCHEMA_VERSION,
        interval_policy_version=SCOPE_INTERVAL_POLICY_VERSION,
        pilot_baseline_id="not_positive_billing_pilot",
        artifact_id=estimate.source_snapshot_sha256[:16],
        subcategory_support_n=estimate.feedback.finalized_outcomes,
        category_support_n=estimate.feedback.included_observations,
        pooling_weight=estimate.credibility_weight,
        production_geography_weight=0.0,
        estimate_use_tier="written_quote_required",
        building_system=estimate.category,
        finish_quality_tier=(
            estimate.finish_tier if estimate.finish_tier != "unknown" else None
        ),
        work_action=estimate.work_action,
        cost_composition=estimate.cost_composition,
        output_payload=estimate.model_dump_json(),
        provenance=json.dumps(
            {
                "catalog_version": estimate.catalog_version,
                "source_role": estimate.source_role,
                "feedback_policy_version": estimate.feedback_policy_version,
                "geography_profile_id": estimate.geography_profile_id,
                "geography_policy_version": estimate.geography_policy_version,
                "static_geography_multiplier": estimate.geography_multiplier,
                "realbooks_proxy_dynamic_weight": 0.0,
                "synthetic_dynamic_weight": 0.0,
            },
            sort_keys=True,
        ),
        request_project_id=request.project_id,
        request_property_id=request.property_id,
    )

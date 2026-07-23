"""Prospective pilot evaluation kept separate from retrospective validation."""

from __future__ import annotations

from datetime import date
import json
import math
from typing import Any, Callable

import numpy as np
import pandas as pd

from realbooks_cost_model.data.estimate_requests import (
    ActualSource,
    OutcomeAmountType,
    OutcomeStatus,
    PRE_COMPLETION_AMOUNT_TYPES,
    SOURCE_TO_AMOUNT_TYPE,
)
from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID


NO_PROSPECTIVE_OUTCOMES_AVAILABLE = "NO_PROSPECTIVE_OUTCOMES_AVAILABLE"
PROSPECTIVE_RESULTS_AVAILABLE = "PROSPECTIVE_RESULTS_AVAILABLE"
DATA_INTEGRITY_MIN_OUTCOMES = 30
DATA_INTEGRITY_MIN_PROPERTIES = 10
PRELIMINARY_MIN_OUTCOMES = 100
PRELIMINARY_MIN_PROPERTIES = 20
PRELIMINARY_MIN_DAYS = 90
PRELIMINARY_MIN_TIER_OUTCOMES = 30
FINAL_AMOUNT_TYPES = frozenset(
    kind.value
    for kind in OutcomeAmountType
    if kind not in PRE_COMPLETION_AMOUNT_TYPES
)
PRIMARY_OUTCOME_HIERARCHY = (
    OutcomeAmountType.final_paid_amount.value,
    OutcomeAmountType.invoice.value,
    OutcomeAmountType.receipt.value,
    OutcomeAmountType.user_entered_actual.value,
    OutcomeAmountType.other_documented_source.value,
)
REQUIRED_PROSPECTIVE_VERSION_FIELDS = (
    "model_version",
    "calibration_version",
    "validation_version",
    "serving_policy_version",
    "evidence_policy_version",
    "interval_policy_version",
    "pilot_baseline_id",
)


def _series(frame: pd.DataFrame, name: str, default: Any = None) -> pd.Series:
    if name in frame:
        return frame[name]
    return pd.Series(default, index=frame.index)


def _nonblank(frame: pd.DataFrame, name: str) -> pd.Series:
    return _series(frame, name, "").fillna("").astype(str).str.strip().ne("")


def _finalized_amount_mask(frame: pd.DataFrame) -> pd.Series:
    amount = pd.to_numeric(_series(frame, "actual_amount"), errors="coerce")
    legacy_amount = pd.to_numeric(
        _series(frame, "actual_invoice_amount"), errors="coerce"
    )
    amount = amount.where(amount.notna(), legacy_amount)
    amount_type = _series(frame, "actual_amount_type", "").fillna("").astype(str)
    source = _series(frame, "actual_source", "").fillna("").astype(str)
    final_type = amount_type.isin(FINAL_AMOUNT_TYPES) | (
        amount_type.eq("") & source.isin(FINAL_AMOUNT_TYPES)
    )
    return amount.notna() & final_type


def _estimate_available(frame: pd.DataFrame) -> pd.Series:
    direct = _series(frame, "estimate_available")
    inferred = pd.to_numeric(
        _series(frame, "estimate_returned"), errors="coerce"
    ).notna()
    if direct.isna().all():
        return inferred
    normalized = direct.map(
        lambda value: (
            None
            if pd.isna(value)
            else str(value).strip().lower() in {"true", "1", "yes"}
        )
    )
    return normalized.where(normalized.notna(), inferred).astype(bool)


def _valid_outcome_provenance(frame: pd.DataFrame) -> pd.Series:
    """Require a controlled source and a compatible amount-type declaration."""

    source = _series(frame, "actual_source", "").fillna("").astype(str)
    amount_type = _series(frame, "actual_amount_type", "").fillna("").astype(str)
    valid = source.isin([item.value for item in ActualSource])
    for source_kind, expected_type in SOURCE_TO_AMOUNT_TYPE.items():
        source_rows = source.eq(source_kind.value)
        valid &= ~source_rows | amount_type.isin({"", expected_type.value})
    return valid


def _scope_label(row: pd.Series) -> str:
    category = row.get("service_category")
    subcategory = row.get("sub_category")
    if pd.notna(category):
        return " → ".join(
            str(value)
            for value in (category, subcategory)
            if pd.notna(value) and str(value).strip()
        )
    try:
        payload = json.loads(str(row.get("input_scope_fields") or "{}"))
    except json.JSONDecodeError:
        return "unknown"
    return str(payload.get("service_category") or "unknown")


def build_outcome_backlog(
    frame: pd.DataFrame,
    *,
    as_of: date | None = None,
) -> pd.DataFrame:
    """Return a read-only follow-up view; never infer missing production IDs."""

    columns = [
        "estimate_request_id",
        "request_date",
        "scope",
        "evidence_tier",
        "estimate_available",
        "model_version",
        "decision_status",
        "censoring_status",
        "outcome_provenance",
        "days_awaiting_outcome",
        "follow_up_needed",
    ]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    today = pd.Timestamp(as_of or date.today())
    request_date = pd.to_datetime(_series(frame, "request_date"), errors="coerce")
    final_date = pd.to_datetime(_series(frame, "final_outcome_date"), errors="coerce")
    completed = (
        _finalized_amount_mask(frame)
        & _valid_outcome_provenance(frame)
        & _series(frame, "outcome_status", OutcomeStatus.unknown.value)
        .fillna(OutcomeStatus.unknown.value)
        .astype(str)
        .eq(OutcomeStatus.completed.value)
        & _series(frame, "censoring_status", OutcomeStatus.unknown.value)
        .fillna(OutcomeStatus.unknown.value)
        .astype(str)
        .eq(OutcomeStatus.completed.value)
    )
    canceled = _series(frame, "outcome_status", "").fillna("").astype(str).eq(
        OutcomeStatus.canceled.value
    )
    stop_date = final_date.where(completed, today)
    days = (stop_date - request_date).dt.days.clip(lower=0)
    return pd.DataFrame(
        {
            "estimate_request_id": _series(frame, "estimate_request_id", "").astype(str),
            "request_date": request_date.dt.date,
            "scope": frame.apply(_scope_label, axis=1),
            "evidence_tier": _series(frame, "evidence_tier", "legacy_unknown")
            .fillna("legacy_unknown")
            .astype(str),
            "estimate_available": _estimate_available(frame),
            "model_version": _series(frame, "model_version", "legacy_unknown")
            .fillna("legacy_unknown")
            .astype(str),
            "decision_status": _series(frame, "decision_status", "unknown")
            .fillna("unknown")
            .astype(str),
            "censoring_status": _series(frame, "censoring_status", "unknown")
            .fillna("unknown")
            .astype(str),
            "outcome_provenance": _series(frame, "actual_source", "")
            .fillna("")
            .astype(str),
            "days_awaiting_outcome": days.astype("Int64"),
            "follow_up_needed": ~(completed | canceled),
        }
    )[columns].sort_values(
        ["follow_up_needed", "days_awaiting_outcome"],
        ascending=[False, False],
        kind="stable",
    )


def prospective_eligibility(frame: pd.DataFrame) -> pd.Series:
    """Identify finalized outcomes eligible for immutable prospective scoring."""

    if frame.empty:
        return pd.Series(dtype=bool)
    request_date = pd.to_datetime(_series(frame, "request_date"), errors="coerce")
    outcome_date = pd.to_datetime(_series(frame, "final_outcome_date"), errors="coerce")
    status = _series(frame, "outcome_status", "").fillna("").astype(str)
    censoring = _series(frame, "censoring_status", "").fillna("").astype(str)
    required_versions = pd.Series(True, index=frame.index)
    for field in REQUIRED_PROSPECTIVE_VERSION_FIELDS:
        required_versions &= _nonblank(frame, field)
    predictions_complete = (
        pd.to_numeric(_series(frame, "estimate_returned"), errors="coerce").notna()
        & pd.to_numeric(_series(frame, "estimate_low"), errors="coerce").notna()
        & pd.to_numeric(_series(frame, "estimate_high"), errors="coerce").notna()
    )
    return (
        _finalized_amount_mask(frame)
        & status.eq(OutcomeStatus.completed.value)
        & censoring.eq(OutcomeStatus.completed.value)
        & _nonblank(frame, "estimate_request_id")
        & _valid_outcome_provenance(frame)
        & _estimate_available(frame)
        & predictions_complete
        & required_versions
        & request_date.notna()
        & outcome_date.notna()
        & request_date.lt(outcome_date)
    )


def _bootstrap_interval(
    values: np.ndarray,
    statistic: Callable[[np.ndarray], float],
    *,
    seed: int = 42,
    iterations: int = 1000,
) -> list[float] | None:
    if not len(values):
        return None
    rng = np.random.default_rng(seed)
    draws = [
        statistic(values[rng.integers(0, len(values), len(values))])
        for _ in range(iterations)
    ]
    return [float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))]


def _wilson_interval(successes: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n <= 0:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denominator
    return [float(max(0.0, center - margin)), float(min(1.0, center + margin))]


def _metric_block(frame: pd.DataFrame) -> dict[str, Any]:
    actual = pd.to_numeric(frame["actual_amount"], errors="coerce").to_numpy(float)
    point = pd.to_numeric(frame["estimate_returned"], errors="coerce").to_numpy(float)
    low = pd.to_numeric(frame["estimate_low"], errors="coerce").to_numpy(float)
    high = pd.to_numeric(frame["estimate_high"], errors="coerce").to_numpy(float)
    error = point - actual
    absolute = np.abs(error)
    coverage = (actual >= low) & (actual <= high)
    under = point < actual
    tail_threshold = float(np.quantile(actual, 0.90))
    tail = actual >= tail_threshold
    relative_width = (high - low) / np.maximum(np.abs(point), 1e-9)
    return {
        "n": int(len(frame)),
        "mae": float(np.mean(absolute)),
        "mae_bootstrap_95": _bootstrap_interval(absolute, np.mean),
        "median_absolute_error": float(np.median(absolute)),
        "median_absolute_error_bootstrap_95": _bootstrap_interval(
            absolute, np.median
        ),
        "mean_signed_error": float(np.mean(error)),
        "underestimation_rate": float(np.mean(under)),
        "underestimation_wilson_95": _wilson_interval(int(under.sum()), len(under)),
        "high_cost_tail_miss_rate": float(np.mean(under[tail])) if tail.any() else None,
        "interval_coverage": float(np.mean(coverage)),
        "coverage_wilson_95": _wilson_interval(int(coverage.sum()), len(coverage)),
        "mean_interval_width": float(np.mean(high - low)),
        "median_interval_width": float(np.median(high - low)),
        "mean_relative_interval_width": float(np.mean(relative_width)),
        "median_relative_interval_width": float(np.median(relative_width)),
    }


def evaluate_prospective_pilot(
    frame: pd.DataFrame,
    *,
    as_of: date | None = None,
    pilot_baseline_id: str = PILOT_BASELINE_ID,
) -> dict[str, Any]:
    """Evaluate only eligible prospective outcomes; zero outcomes are valid."""

    as_of_date = as_of or date.today()
    total = int(len(frame))
    available = _estimate_available(frame) if total else pd.Series(dtype=bool)
    completed = (
        _series(frame, "outcome_status", "").fillna("").astype(str).eq(
            OutcomeStatus.completed.value
        )
        if total
        else pd.Series(dtype=bool)
    )
    finalized = (
        _finalized_amount_mask(frame) & completed & _valid_outcome_provenance(frame)
        if total
        else pd.Series(dtype=bool)
    )
    eligible_mask = prospective_eligibility(frame)
    eligible = frame.loc[eligible_mask].copy()
    if "actual_invoice_amount" in eligible:
        if "actual_amount" not in eligible:
            eligible["actual_amount"] = eligible["actual_invoice_amount"]
        else:
            eligible["actual_amount"] = eligible["actual_amount"].where(
                eligible["actual_amount"].notna(),
                eligible["actual_invoice_amount"],
            )
    properties = int(
        _series(eligible, "property_id").dropna().astype(str).replace("", np.nan).nunique()
    )
    projects = int(
        _series(eligible, "project_id").dropna().astype(str).replace("", np.nan).nunique()
    )
    request_dates = pd.to_datetime(_series(eligible, "request_date"), errors="coerce")
    outcome_dates = pd.to_datetime(
        _series(eligible, "final_outcome_date"), errors="coerce"
    )
    observation_days = (
        int((outcome_dates.max() - request_dates.min()).days)
        if not eligible.empty
        else 0
    )
    tier_counts = (
        _series(eligible, "evidence_tier", "unknown")
        .fillna("unknown")
        .astype(str)
        .value_counts()
        .to_dict()
    )
    independently_reviewable = sorted(
        str(tier)
        for tier, count in tier_counts.items()
        if int(count) >= PRELIMINARY_MIN_TIER_OUTCOMES
    )
    gates = {
        "data_integrity_checkpoint": {
            "ready": len(eligible) >= DATA_INTEGRITY_MIN_OUTCOMES
            and properties >= DATA_INTEGRITY_MIN_PROPERTIES,
            "minimum_outcomes": DATA_INTEGRITY_MIN_OUTCOMES,
            "minimum_unique_properties": DATA_INTEGRITY_MIN_PROPERTIES,
            "automatic_promotion": False,
        },
        "preliminary_prospective_review": {
            "ready": len(eligible) >= PRELIMINARY_MIN_OUTCOMES
            and properties >= PRELIMINARY_MIN_PROPERTIES
            and observation_days >= PRELIMINARY_MIN_DAYS
            and bool(independently_reviewable),
            "minimum_outcomes": PRELIMINARY_MIN_OUTCOMES,
            "minimum_unique_properties": PRELIMINARY_MIN_PROPERTIES,
            "minimum_observation_days": PRELIMINARY_MIN_DAYS,
            "minimum_outcomes_per_independent_tier": PRELIMINARY_MIN_TIER_OUTCOMES,
            "independently_reviewable_tiers": independently_reviewable,
            "automatic_promotion": False,
        },
    }
    result: dict[str, Any] = {
        "status": (
            PROSPECTIVE_RESULTS_AVAILABLE
            if len(eligible)
            else NO_PROSPECTIVE_OUTCOMES_AVAILABLE
        ),
        "pilot_baseline_id": pilot_baseline_id,
        "primary_outcome_definition": (
            "highest-quality finalized cost retained on the linked request"
        ),
        "primary_outcome_hierarchy": list(PRIMARY_OUTCOME_HIERARCHY),
        "as_of_date": as_of_date.isoformat(),
        "total_requests": total,
        "eligible_completed_outcomes": int(len(eligible)),
        "finalized_outcomes_all_requests": int(finalized.sum()) if total else 0,
        "unique_properties": properties,
        "unique_projects": projects,
        "abstention_rate": float((~available).mean()) if total else 0.0,
        "outcome_completion_rate": float(finalized.mean()) if total else 0.0,
        "observation_days": observation_days,
        "review_gates": gates,
        "overall_metrics": None,
        "by_pilot_baseline": {},
        "by_evidence_tier": {},
        "by_interval_severity": {},
        "by_model_version": {},
        "by_property": {},
        "by_project": {},
        "by_outcome_provenance": {},
        "by_completion_status": {},
    }
    if eligible.empty:
        return result

    elapsed = (outcome_dates - request_dates).dt.days
    result["median_days_to_finalized_outcome"] = float(elapsed.median())
    result["overall_metrics"] = _metric_block(eligible)
    group_fields = {
        "by_pilot_baseline": "pilot_baseline_id",
        "by_evidence_tier": "evidence_tier",
        "by_interval_severity": "interval_severity",
        "by_model_version": "model_version",
        "by_property": "property_id",
        "by_project": "project_id",
        "by_outcome_provenance": "actual_source",
        "by_completion_status": "outcome_status",
    }
    for output_name, field in group_fields.items():
        if field not in eligible:
            continue
        result[output_name] = {
            str(key): _metric_block(group)
            for key, group in eligible.groupby(field, dropna=False)
            if pd.notna(key) and str(key).strip()
        }
    return result

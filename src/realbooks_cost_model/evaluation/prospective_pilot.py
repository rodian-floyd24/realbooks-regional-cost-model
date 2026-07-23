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
FROZEN_TRAINING_P90_AMOUNT = 1712.00
MIN_SAMPLE_FOR_INTERVAL_ESTIMATES = 30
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


def _eligible_record_origin(frame: pd.DataFrame) -> pd.Series:
    """Exclude fixtures, synthetic rows, and backfilled predictions."""

    allowed_origin = _series(frame, "record_origin", "live_request").fillna(
        "live_request"
    ).astype(str).eq("live_request")

    def false_or_missing(name: str) -> pd.Series:
        return ~_series(frame, name, False).fillna(False).map(
            lambda value: str(value).strip().lower() in {"true", "1", "yes"}
        )

    return (
        allowed_origin
        & false_or_missing("is_fixture")
        & false_or_missing("is_synthetic")
        & false_or_missing("is_backfilled_prediction")
    )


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
        "workflow_status",
        "missing_final_amount",
        "missing_provenance",
        "missing_quantity_unit",
        "missing_work_action",
        "missing_property_id",
        "missing_project_id",
        "interval_warning",
        "days_awaiting_outcome",
        "follow_up_type",
        "follow_up_reasons",
        "priority_score",
        "priority",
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
        & _eligible_record_origin(frame)
        & _series(frame, "outcome_status", OutcomeStatus.unknown.value)
        .fillna(OutcomeStatus.unknown.value)
        .astype(str)
        .eq(OutcomeStatus.completed.value)
        & _series(frame, "censoring_status", OutcomeStatus.unknown.value)
        .fillna(OutcomeStatus.unknown.value)
        .astype(str)
        .eq(OutcomeStatus.completed.value)
    )
    status = _series(frame, "outcome_status", OutcomeStatus.unknown.value).fillna(
        OutcomeStatus.unknown.value
    ).astype(str)
    terminal_without_actual = status.isin(
        {
            OutcomeStatus.canceled.value,
            OutcomeStatus.not_performed.value,
            OutcomeStatus.lost_to_follow_up.value,
        }
    )
    stop_date = final_date.where(completed, today)
    days = (stop_date - request_date).dt.days.clip(lower=0)
    final_amount = _finalized_amount_mask(frame)
    provenance_valid = _valid_outcome_provenance(frame)
    missing_final = ~final_amount
    documented_amount = pd.to_numeric(
        _series(frame, "actual_amount"), errors="coerce"
    )
    documented_amount = documented_amount.where(
        documented_amount.notna(),
        pd.to_numeric(
            _series(frame, "actual_invoice_amount"), errors="coerce"
        ),
    )
    missing_provenance = documented_amount.notna() & ~provenance_valid
    quantity_present = pd.to_numeric(
        _series(frame, "quantity"), errors="coerce"
    ).gt(0)
    unit_present = (
        _series(frame, "unit", "").fillna("").astype(str).str.strip().isin(
            sorted(
                {
                    "each",
                    "sqft",
                    "linear_ft",
                    "hour",
                    "room",
                    "unit",
                    "job",
                    "day",
                    "cubic_yard",
                    "fixture",
                    "opening",
                    "appliance",
                }
            )
        )
    )
    missing_quantity_unit = ~(quantity_present & unit_present)
    missing_action = ~_nonblank(frame, "work_action")
    missing_property = ~_nonblank(frame, "property_id")
    missing_project = ~_nonblank(frame, "project_id")
    interval_warning = _series(frame, "interval_warning_status").map(
        lambda value: (
            str(value).strip().lower() in {"true", "1", "yes"}
            if not pd.isna(value)
            else False
        )
    )
    interval_warning |= _series(frame, "interval_severity", "").fillna("").astype(
        str
    ).isin({"BROAD", "VERY_BROAD"})
    amount = pd.to_numeric(_series(frame, "estimate_returned"), errors="coerce")
    high_value = amount.ge(FROZEN_TRAINING_P90_AMOUNT)
    weak_tier = _series(frame, "evidence_tier", "").fillna("").astype(str).isin(
        {"parent_category_fallback", "global_fallback"}
    )
    work_started = pd.to_datetime(
        _series(frame, "work_started_at"), errors="coerce", utc=True
    ).notna()

    follow_up_type: list[str] = []
    follow_up_reasons: list[str] = []
    priority_scores: list[int] = []
    for position, index in enumerate(frame.index):
        reasons: list[str] = []
        if bool(missing_provenance.loc[index]):
            primary = "provenance_verification"
            reasons.append("documented amount lacks verified controlled provenance")
        elif status.loc[index] == OutcomeStatus.completed.value and bool(
            missing_final.loc[index]
        ):
            primary = "final_amount_follow_up"
            reasons.append("work is marked completed but no eligible final amount is recorded")
        elif work_started.loc[index] and bool(missing_final.loc[index]):
            primary = "completion_status_follow_up"
            reasons.append("work start is recorded but completion is unresolved")
        else:
            primary = "initial_outcome_follow_up"
            reasons.append("no finalized eligible outcome is recorded")
        if bool(missing_property.loc[index]):
            reasons.append("property linkage review")
        if bool(missing_project.loc[index]):
            reasons.append("project linkage review")
        if bool(missing_quantity_unit.loc[index]):
            reasons.append("request-time quantity/unit missing")
        if bool(missing_action.loc[index]):
            reasons.append("request-time repair/replacement missing")
        score = 0
        if primary == "final_amount_follow_up":
            score += 50
        elif primary == "provenance_verification":
            score += 45
        elif primary == "completion_status_follow_up":
            score += 35
        else:
            score += 20
        score += 20 if bool(interval_warning.loc[index]) else 0
        score += 15 if bool(high_value.loc[index]) else 0
        score += 15 if bool(weak_tier.loc[index]) else 0
        score += 10 if bool(missing_property.loc[index]) else 0
        score += 10 if bool(missing_project.loc[index]) else 0
        days_value = days.loc[index]
        score += 20 if pd.notna(days_value) and int(days_value) >= 30 else 0
        if bool(completed.loc[index]) or bool(terminal_without_actual.loc[index]):
            primary = "none"
            reasons = []
            score = 0
        follow_up_type.append(primary)
        follow_up_reasons.append("; ".join(reasons))
        priority_scores.append(score)

    queue = pd.DataFrame(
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
            "workflow_status": status,
            "missing_final_amount": missing_final,
            "missing_provenance": missing_provenance,
            "missing_quantity_unit": missing_quantity_unit,
            "missing_work_action": missing_action,
            "missing_property_id": missing_property,
            "missing_project_id": missing_project,
            "interval_warning": interval_warning,
            "days_awaiting_outcome": days.astype("Int64"),
            "follow_up_type": follow_up_type,
            "follow_up_reasons": follow_up_reasons,
            "priority_score": priority_scores,
            "priority": [
                "urgent" if score >= 70 else "high" if score >= 45 else "normal"
                if score > 0 else "closed"
                for score in priority_scores
            ],
            "follow_up_needed": ~(completed | terminal_without_actual),
        }
    )[columns]
    return queue.sort_values(
        ["follow_up_needed", "priority_score", "days_awaiting_outcome"],
        ascending=[False, False, False],
        kind="stable",
    )


def feedback_lane_audit(frame: pd.DataFrame) -> dict[str, int | float | str]:
    """Return deterministic, aggregate-only operational feedback counts."""

    total = int(len(frame))
    if frame.empty:
        return {
            "total_estimate_requests": 0,
            "requests_awaiting_any_follow_up": 0,
            "quote_outcomes": 0,
            "approved_estimate_outcomes": 0,
            "invoice_outcomes": 0,
            "receipt_outcomes": 0,
            "final_paid_outcomes": 0,
            "canceled_requests": 0,
            "not_performed_requests": 0,
            "lost_to_follow_up_requests": 0,
            "ambiguous_status_requests": 0,
            "eligible_prospective_outcomes": 0,
            "missing_property_linkage": 0,
            "missing_project_linkage": 0,
            "missing_quantity_unit": 0,
            "missing_repair_replacement": 0,
        }
    amount_type = _series(frame, "actual_amount_type", "").fillna("").astype(str)
    status = _series(frame, "outcome_status", "").fillna("").astype(str)
    queue = build_outcome_backlog(frame)
    quantity = pd.to_numeric(_series(frame, "quantity"), errors="coerce").gt(0)
    unit = _series(frame, "unit", "").fillna("").astype(str).str.strip()
    valid_unit = unit.ne("") & ~unit.isin({"unknown", "not_applicable"})
    known_statuses = {item.value for item in OutcomeStatus}
    return {
        "total_estimate_requests": total,
        "requests_awaiting_any_follow_up": int(queue["follow_up_needed"].sum()),
        "quote_outcomes": int(
            amount_type.eq(OutcomeAmountType.contractor_quote.value).sum()
        ),
        "approved_estimate_outcomes": int(
            amount_type.eq(OutcomeAmountType.approved_estimate.value).sum()
        ),
        "invoice_outcomes": int(amount_type.eq(OutcomeAmountType.invoice.value).sum()),
        "receipt_outcomes": int(amount_type.eq(OutcomeAmountType.receipt.value).sum()),
        "final_paid_outcomes": int(
            amount_type.eq(OutcomeAmountType.final_paid_amount.value).sum()
        ),
        "canceled_requests": int(status.eq(OutcomeStatus.canceled.value).sum()),
        "not_performed_requests": int(
            status.eq(OutcomeStatus.not_performed.value).sum()
        ),
        "lost_to_follow_up_requests": int(
            status.eq(OutcomeStatus.lost_to_follow_up.value).sum()
        ),
        "ambiguous_status_requests": int(
            (status.eq("") | ~status.isin(known_statuses)).sum()
        ),
        "eligible_prospective_outcomes": int(prospective_eligibility(frame).sum()),
        "missing_property_linkage": int((~_nonblank(frame, "property_id")).sum()),
        "missing_project_linkage": int((~_nonblank(frame, "project_id")).sum()),
        "missing_quantity_unit": int((~(quantity & valid_unit)).sum()),
        "missing_repair_replacement": int(
            (~_nonblank(frame, "work_action")).sum()
        ),
    }


def prospective_eligibility(frame: pd.DataFrame) -> pd.Series:
    """Identify finalized outcomes eligible for immutable prospective scoring."""

    if frame.empty:
        return pd.Series(dtype=bool)
    request_date = pd.to_datetime(
        _series(frame, "request_date"), errors="coerce", utc=True
    )
    request_time = pd.to_datetime(
        _series(frame, "ts_request"), errors="coerce", utc=True
    )
    request_time = request_time.where(request_time.notna(), request_date)
    outcome_date = pd.to_datetime(
        _series(frame, "final_outcome_date"), errors="coerce", utc=True
    )
    outcome_time = pd.to_datetime(
        _series(frame, "finalized_at"), errors="coerce", utc=True
    )
    outcome_time = outcome_time.where(outcome_time.notna(), outcome_date)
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
        & _eligible_record_origin(frame)
        & _estimate_available(frame)
        & predictions_complete
        & required_versions
        & request_time.notna()
        & outcome_time.notna()
        & request_time.lt(outcome_time)
    )


def _bootstrap_interval(
    values: np.ndarray,
    statistic: Callable[[np.ndarray], float],
    *,
    seed: int = 42,
    iterations: int = 1000,
) -> list[float] | None:
    if len(values) < MIN_SAMPLE_FOR_INTERVAL_ESTIMATES:
        return None
    rng = np.random.default_rng(seed)
    draws = [
        statistic(values[rng.integers(0, len(values), len(values))])
        for _ in range(iterations)
    ]
    return [float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))]


def _wilson_interval(successes: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n < MIN_SAMPLE_FOR_INTERVAL_ESTIMATES:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denominator
    return [float(max(0.0, center - margin)), float(min(1.0, center + margin))]


def build_prospective_evaluation_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Derive scored observations from immutable requests and eligible outcomes."""

    eligible = frame.loc[prospective_eligibility(frame)].copy()
    if eligible.empty:
        return pd.DataFrame(
            columns=[
                "estimate_request_id",
                "outcome_id",
                "outcome_update_version",
                "request_timestamp",
                "outcome_finalization_timestamp",
                "point_estimate",
                "interval_low",
                "interval_high",
                "actual_amount",
                "signed_error",
                "absolute_error",
                "scale_normalized_error",
                "underestimation",
                "upper_interval_miss",
                "lower_interval_miss",
                "absolute_underestimation",
                "underestimation_ratio",
            ]
        )
    actual = pd.to_numeric(_series(eligible, "actual_amount"), errors="coerce")
    actual = actual.where(
        actual.notna(),
        pd.to_numeric(_series(eligible, "actual_invoice_amount"), errors="coerce"),
    )
    point = pd.to_numeric(_series(eligible, "estimate_returned"), errors="coerce")
    low = pd.to_numeric(_series(eligible, "estimate_low"), errors="coerce")
    high = pd.to_numeric(_series(eligible, "estimate_high"), errors="coerce")
    signed = point - actual
    finalization = pd.to_datetime(
        _series(eligible, "finalized_at"), errors="coerce", utc=True
    )
    fallback_finalization = pd.to_datetime(
        _series(eligible, "outcome_updated_at"), errors="coerce", utc=True
    )
    finalization = finalization.where(finalization.notna(), fallback_finalization)
    fallback_date = pd.to_datetime(
        _series(eligible, "final_outcome_date"), errors="coerce", utc=True
    )
    finalization = finalization.where(finalization.notna(), fallback_date)
    request_timestamp = pd.to_datetime(
        _series(eligible, "ts_request"), errors="coerce", utc=True
    )
    request_date = pd.to_datetime(
        _series(eligible, "request_date"), errors="coerce", utc=True
    )
    request_timestamp = request_timestamp.where(
        request_timestamp.notna(), request_date
    )
    quantity_available = pd.to_numeric(
        _series(eligible, "quantity"), errors="coerce"
    ).gt(0) & _nonblank(eligible, "unit")
    work_action = _series(eligible, "work_action", "").fillna("").astype(str)
    interval_warning = _series(
        eligible, "interval_warning_status", False
    ).map(
        lambda value: (
            False
            if pd.isna(value)
            else str(value).strip().lower() in {"true", "1", "yes"}
        )
    )
    interval_warning |= _series(
        eligible, "interval_severity", ""
    ).fillna("").astype(str).isin({"BROAD", "VERY_BROAD"})
    table = pd.DataFrame(
        {
            "estimate_request_id": _series(
                eligible, "estimate_request_id", ""
            ).astype(str),
            "outcome_id": _series(eligible, "outcome_id", "").fillna("").astype(str),
            "outcome_update_version": pd.to_numeric(
                _series(eligible, "outcome_update_version"), errors="coerce"
            ).astype("Int64"),
            "request_timestamp": request_timestamp,
            "outcome_finalization_timestamp": finalization,
            "point_estimate": point,
            "interval_low": low,
            "interval_high": high,
            "actual_amount": actual,
            "signed_error": signed,
            "absolute_error": signed.abs(),
            "scale_normalized_error": signed.abs() / actual.where(actual.gt(0)),
            "underestimation": point.lt(actual),
            "upper_interval_miss": actual.gt(high),
            "lower_interval_miss": actual.lt(low),
            "absolute_underestimation": (actual - point).clip(lower=0),
            "underestimation_ratio": (
                actual / point.where(point.gt(0))
            ),
            "evidence_tier": _series(
                eligible, "evidence_tier", "unknown"
            ).fillna("unknown").astype(str),
            "service_category": _series(
                eligible, "service_category", "unknown"
            ).fillna("unknown").astype(str),
            "sub_category": _series(
                eligible, "sub_category", "unknown"
            ).fillna("unknown").astype(str),
            "quantity_unit_available": quantity_available,
            "repair_replacement_available": work_action.ne("")
            & ~work_action.isin({"unknown", "not_applicable"}),
            "work_action": work_action,
            "property_linked": _nonblank(eligible, "property_id"),
            "project_linked": _nonblank(eligible, "project_id"),
            "property_id": _series(eligible, "property_id", ""),
            "project_id": _series(eligible, "project_id", ""),
            "model_version": _series(eligible, "model_version", ""),
            "calibration_version": _series(eligible, "calibration_version", ""),
            "validation_version": _series(eligible, "validation_version", ""),
            "pilot_baseline_id": _series(eligible, "pilot_baseline_id", ""),
            "interval_severity": _series(eligible, "interval_severity", ""),
            "interval_warning": interval_warning,
            "interval_width": high - low,
            "relative_interval_width": (high - low) / point.abs().clip(lower=1e-9),
            "outcome_provenance": _series(eligible, "actual_source", ""),
            "censoring_status": _series(eligible, "censoring_status", ""),
            "calendar_cohort": request_timestamp.dt.strftime("%Y-%m"),
            "fixed_training_upper_tail": actual.ge(FROZEN_TRAINING_P90_AMOUNT),
        },
        index=eligible.index,
    )
    return table.reset_index(drop=True)


def _metric_block(frame: pd.DataFrame) -> dict[str, Any]:
    if "point_estimate" in frame:
        actual = pd.to_numeric(frame["actual_amount"], errors="coerce").to_numpy(float)
        point = pd.to_numeric(frame["point_estimate"], errors="coerce").to_numpy(float)
        low = pd.to_numeric(frame["interval_low"], errors="coerce").to_numpy(float)
        high = pd.to_numeric(frame["interval_high"], errors="coerce").to_numpy(float)
        interval_warning = frame["interval_warning"].astype(bool).to_numpy()
    else:
        actual = pd.to_numeric(frame["actual_amount"], errors="coerce").to_numpy(float)
        point = pd.to_numeric(frame["estimate_returned"], errors="coerce").to_numpy(float)
        low = pd.to_numeric(frame["estimate_low"], errors="coerce").to_numpy(float)
        high = pd.to_numeric(frame["estimate_high"], errors="coerce").to_numpy(float)
        interval_warning = np.zeros(len(frame), dtype=bool)
    error = point - actual
    absolute = np.abs(error)
    coverage = (actual >= low) & (actual <= high)
    under = point < actual
    retrospective_tail_threshold = float(np.quantile(actual, 0.90))
    retrospective_tail = actual >= retrospective_tail_threshold
    fixed_tail = actual >= FROZEN_TRAINING_P90_AMOUNT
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
        "underestimation_count": int(under.sum()),
        "underestimation_wilson_95": _wilson_interval(int(under.sum()), len(under)),
        "fixed_training_upper_tail_threshold": FROZEN_TRAINING_P90_AMOUNT,
        "fixed_training_upper_tail_n": int(fixed_tail.sum()),
        "fixed_training_upper_tail_underestimation_count": int(
            (under & fixed_tail).sum()
        ),
        "fixed_training_upper_tail_underestimation_rate": (
            float(np.mean(under[fixed_tail])) if fixed_tail.any() else None
        ),
        "retrospective_realized_p90_threshold": retrospective_tail_threshold,
        "retrospective_realized_p90_n": int(retrospective_tail.sum()),
        "retrospective_realized_p90_underestimation_rate": (
            float(np.mean(under[retrospective_tail]))
            if retrospective_tail.any()
            else None
        ),
        "high_cost_tail_miss_rate": (
            float(np.mean(under[retrospective_tail]))
            if retrospective_tail.any()
            else None
        ),
        "interval_coverage": float(np.mean(coverage)),
        "interval_covered_count": int(coverage.sum()),
        "coverage_wilson_95": _wilson_interval(int(coverage.sum()), len(coverage)),
        "mean_interval_width": float(np.mean(high - low)),
        "median_interval_width": float(np.median(high - low)),
        "mean_relative_interval_width": float(np.mean(relative_width)),
        "median_relative_interval_width": float(np.median(relative_width)),
        "interval_warning_count": int(interval_warning.sum()),
        "interval_warning_rate": float(np.mean(interval_warning)),
        "upper_interval_miss_count": int((actual > high).sum()),
        "upper_interval_miss_rate": float(np.mean(actual > high)),
        "lower_interval_miss_count": int((actual < low).sum()),
        "lower_interval_miss_rate": float(np.mean(actual < low)),
        "worst_absolute_underestimation": float(
            np.max(np.maximum(actual - point, 0))
        ),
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
        "prospective_results_are_descriptive": len(eligible)
        < DATA_INTEGRITY_MIN_OUTCOMES,
        "confidence_intervals_suppressed_below_n": MIN_SAMPLE_FOR_INTERVAL_ESTIMATES,
        "fixed_training_upper_tail_threshold": {
            "amount": FROZEN_TRAINING_P90_AMOUNT,
            "definition": "90th percentile of the frozen 1,202-row positive-billing training snapshot",
            "training_fingerprint": "fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4",
        },
        "by_pilot_baseline": {},
        "by_evidence_tier": {},
        "by_interval_severity": {},
        "by_model_version": {},
        "by_category": {},
        "by_subcategory": {},
        "by_quantity_unit_availability": {},
        "by_repair_replacement": {},
        "by_repair_replacement_availability": {},
        "by_calendar_cohort": {},
        "by_property": {},
        "by_project": {},
        "by_outcome_provenance": {},
        "by_completion_status": {},
        "privacy_safe_case_audit": [],
    }
    if eligible.empty:
        return result

    scored = build_prospective_evaluation_table(frame)
    elapsed = (outcome_dates - request_dates).dt.days
    result["median_days_to_finalized_outcome"] = float(elapsed.median())
    result["overall_metrics"] = _metric_block(scored)
    group_fields = {
        "by_pilot_baseline": "pilot_baseline_id",
        "by_evidence_tier": "evidence_tier",
        "by_interval_severity": "interval_severity",
        "by_model_version": "model_version",
        "by_category": "service_category",
        "by_subcategory": "sub_category",
        "by_quantity_unit_availability": "quantity_unit_available",
        "by_repair_replacement": "work_action",
        "by_repair_replacement_availability": "repair_replacement_available",
        "by_calendar_cohort": "calendar_cohort",
        "by_property": "property_id",
        "by_project": "project_id",
        "by_outcome_provenance": "outcome_provenance",
        "by_completion_status": "censoring_status",
    }
    for output_name, field in group_fields.items():
        if field not in scored:
            continue
        result[output_name] = {
            str(key): _metric_block(group)
            for key, group in scored.groupby(field, dropna=False)
            if pd.notna(key) and str(key).strip()
        }
    result["privacy_safe_case_audit"] = [
        {
            "case_number": index + 1,
            "evidence_tier": str(row.evidence_tier),
            "category": str(row.service_category),
            "point_estimate": float(row.point_estimate),
            "interval_low": float(row.interval_low),
            "interval_high": float(row.interval_high),
            "actual_amount": float(row.actual_amount),
            "signed_error": float(row.signed_error),
            "absolute_error": float(row.absolute_error),
            "underestimation": bool(row.underestimation),
            "upper_interval_miss": bool(row.upper_interval_miss),
            "quantity_unit_available": bool(row.quantity_unit_available),
            "repair_replacement_available": bool(
                row.repair_replacement_available
            ),
        }
        for index, row in enumerate(scored.itertuples(index=False))
    ]
    return result

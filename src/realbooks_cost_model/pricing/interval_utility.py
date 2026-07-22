"""Operational utility diagnostic for calibrated predictive intervals.

This policy never changes conformal endpoints or coverage claims.  It only
flags intervals whose width is large relative to the served point estimate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math


INTERVAL_UTILITY_THRESHOLD = 3.0
INTERVAL_UTILITY_THRESHOLD_VERSION = "relative-width-provisional.v1"
INTERVAL_UTILITY_EPSILON = 1e-9
INSUFFICIENT_SCOPE_SPECIFICITY = "INSUFFICIENT_SCOPE_SPECIFICITY"
REQUESTED_NEXT_INFORMATION = (
    "quantity",
    "unit",
    "room",
    "building_system",
    "work_action",
    "cost_composition",
    "finish_quality_tier",
)


@dataclass(frozen=True)
class IntervalUtilityResult:
    relative_interval_width: float | None
    threshold: float
    threshold_version: str
    warning_status: bool
    warning_code: str | None
    severity: str
    explanation: str
    next_action: str
    requested_next_information: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def evaluate_interval_utility(
    point_estimate: float | None,
    lower_bound: float | None,
    upper_bound: float | None,
    *,
    threshold: float = INTERVAL_UTILITY_THRESHOLD,
    epsilon: float = INTERVAL_UTILITY_EPSILON,
) -> IntervalUtilityResult:
    """Return a versioned warning without modifying the supplied interval."""

    values = (point_estimate, lower_bound, upper_bound)
    valid = all(value is not None and math.isfinite(float(value)) for value in values)
    if not valid or float(lower_bound) < 0 or float(upper_bound) < float(lower_bound):
        return IntervalUtilityResult(
            relative_interval_width=None,
            threshold=float(threshold),
            threshold_version=INTERVAL_UTILITY_THRESHOLD_VERSION,
            warning_status=False,
            warning_code=None,
            severity="not_available",
            explanation="Interval utility could not be evaluated from the available bounds.",
            next_action="Review the estimate manually.",
            requested_next_information=REQUESTED_NEXT_INFORMATION,
        )
    ratio = (float(upper_bound) - float(lower_bound)) / max(
        abs(float(point_estimate)), float(epsilon)
    )
    warning = ratio > float(threshold)
    return IntervalUtilityResult(
        relative_interval_width=float(ratio),
        threshold=float(threshold),
        threshold_version=INTERVAL_UTILITY_THRESHOLD_VERSION,
        warning_status=warning,
        warning_code=INSUFFICIENT_SCOPE_SPECIFICITY if warning else None,
        severity="warning" if warning else "ok",
        explanation=(
            "The validated predictive interval is broad relative to the point estimate."
            if warning
            else "The predictive interval is within the provisional operational-width threshold."
        ),
        next_action=(
            "Provide more specific request-time scope information. Additional scope improves "
            "request quality and future learning but does not guarantee a different current prediction."
            if warning
            else "Use the interval subject to its evidence tier and decision guidance."
        ),
        requested_next_information=REQUESTED_NEXT_INFORMATION,
    )

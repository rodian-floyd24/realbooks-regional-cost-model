"""Versioned operational severity for calibrated predictive intervals.

Neither policy changes conformal endpoints or coverage claims. Version 1 is
retained for interpreting historical requests; version 2 is the active
graduated communication policy.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import math


LEGACY_INTERVAL_UTILITY_THRESHOLD = 3.0
LEGACY_INTERVAL_UTILITY_POLICY_VERSION = "relative-width-provisional.v1"
INTERVAL_UTILITY_BROAD_THRESHOLD = 2.0
INTERVAL_UTILITY_VERY_BROAD_THRESHOLD = 5.0
INTERVAL_UTILITY_POLICY_VERSION = "relative-width-severity-provisional.v2"
INTERVAL_UTILITY_EPSILON = 1e-9

# Backward-readable aliases used by historical callers and stored requests.
INTERVAL_UTILITY_THRESHOLD = INTERVAL_UTILITY_BROAD_THRESHOLD
INTERVAL_UTILITY_THRESHOLD_VERSION = INTERVAL_UTILITY_POLICY_VERSION

BROAD_PREDICTIVE_INTERVAL = "BROAD_PREDICTIVE_INTERVAL"
VERY_BROAD_PREDICTIVE_INTERVAL = "VERY_BROAD_PREDICTIVE_INTERVAL"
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
SCOPE_FIELD_DISCLOSURE = (
    "These fields are being collected for scope interpretation and future model "
    "improvement. They may not change the current estimate because the present "
    "estimator uses only category and subcategory."
)


class IntervalSeverity(StrEnum):
    NORMAL = "NORMAL"
    BROAD = "BROAD"
    VERY_BROAD = "VERY_BROAD"
    NOT_AVAILABLE = "NOT_AVAILABLE"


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
    broad_threshold: float | None = None
    very_broad_threshold: float | None = None

    @property
    def policy_version(self) -> str:
        return self.threshold_version

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def relative_interval_width(
    point_estimate: float | None,
    lower_bound: float | None,
    upper_bound: float | None,
    *,
    epsilon: float = INTERVAL_UTILITY_EPSILON,
) -> float | None:
    """Return the governed ratio, or ``None`` for unusable interval inputs."""

    values = (point_estimate, lower_bound, upper_bound)
    valid = all(value is not None and math.isfinite(float(value)) for value in values)
    if (
        not valid
        or float(lower_bound) < 0
        or float(upper_bound) < float(lower_bound)
        or epsilon <= 0
    ):
        return None
    return float(
        (float(upper_bound) - float(lower_bound))
        / max(abs(float(point_estimate)), float(epsilon))
    )


def unavailable_interval_utility(
    explanation: str = "No validated predictive interval is available."
) -> IntervalUtilityResult:
    """Return the v2 non-applicable result used by abstention routes."""

    return IntervalUtilityResult(
        relative_interval_width=None,
        threshold=INTERVAL_UTILITY_BROAD_THRESHOLD,
        threshold_version=INTERVAL_UTILITY_POLICY_VERSION,
        broad_threshold=INTERVAL_UTILITY_BROAD_THRESHOLD,
        very_broad_threshold=INTERVAL_UTILITY_VERY_BROAD_THRESHOLD,
        warning_status=False,
        warning_code=None,
        severity=IntervalSeverity.NOT_AVAILABLE.value,
        explanation=explanation,
        next_action="Resolve a supported category before interpreting interval utility.",
        requested_next_information=REQUESTED_NEXT_INFORMATION,
    )


def evaluate_interval_utility(
    point_estimate: float | None,
    lower_bound: float | None,
    upper_bound: float | None,
    *,
    broad_threshold: float = INTERVAL_UTILITY_BROAD_THRESHOLD,
    very_broad_threshold: float = INTERVAL_UTILITY_VERY_BROAD_THRESHOLD,
    epsilon: float = INTERVAL_UTILITY_EPSILON,
) -> IntervalUtilityResult:
    """Apply the active graduated policy without modifying interval endpoints."""

    if broad_threshold <= 0 or very_broad_threshold <= broad_threshold:
        raise ValueError("interval severity thresholds must satisfy 0 < broad < very_broad")
    ratio = relative_interval_width(
        point_estimate, lower_bound, upper_bound, epsilon=epsilon
    )
    if ratio is None:
        return unavailable_interval_utility(
            "Interval utility could not be evaluated from the available bounds."
        )
    if ratio <= broad_threshold:
        severity = IntervalSeverity.NORMAL
        code = None
        explanation = (
            "The predictive interval is within the provisional normal-width band."
        )
        next_action = "Use the result subject to its evidence tier and decision guidance."
    elif ratio <= very_broad_threshold:
        severity = IntervalSeverity.BROAD
        code = BROAD_PREDICTIVE_INTERVAL
        explanation = (
            "Historical outcomes for this scope vary substantially. Treat this "
            "result as an initial planning range rather than a quote."
        )
        next_action = SCOPE_FIELD_DISCLOSURE
    else:
        severity = IntervalSeverity.VERY_BROAD
        code = VERY_BROAD_PREDICTIVE_INTERVAL
        explanation = (
            "Historical outcomes for this scope vary too widely for a precise "
            "planning estimate. Use this output cautiously and obtain more specific "
            "project information or external pricing evidence before making a "
            "budget decision."
        )
        next_action = SCOPE_FIELD_DISCLOSURE
    return IntervalUtilityResult(
        relative_interval_width=ratio,
        threshold=float(broad_threshold),
        threshold_version=INTERVAL_UTILITY_POLICY_VERSION,
        broad_threshold=float(broad_threshold),
        very_broad_threshold=float(very_broad_threshold),
        warning_status=code is not None,
        warning_code=code,
        severity=severity.value,
        explanation=explanation,
        next_action=next_action,
        requested_next_information=REQUESTED_NEXT_INFORMATION,
    )


def evaluate_interval_utility_v1(
    point_estimate: float | None,
    lower_bound: float | None,
    upper_bound: float | None,
    *,
    threshold: float = LEGACY_INTERVAL_UTILITY_THRESHOLD,
    epsilon: float = INTERVAL_UTILITY_EPSILON,
) -> IntervalUtilityResult:
    """Interpret historical v1 requests under their original binary rule."""

    ratio = relative_interval_width(
        point_estimate, lower_bound, upper_bound, epsilon=epsilon
    )
    if ratio is None:
        return IntervalUtilityResult(
            relative_interval_width=None,
            threshold=float(threshold),
            threshold_version=LEGACY_INTERVAL_UTILITY_POLICY_VERSION,
            warning_status=False,
            warning_code=None,
            severity="not_available",
            explanation="Interval utility could not be evaluated from the available bounds.",
            next_action="Review the estimate manually.",
            requested_next_information=REQUESTED_NEXT_INFORMATION,
        )
    warning = ratio > threshold
    return IntervalUtilityResult(
        relative_interval_width=ratio,
        threshold=float(threshold),
        threshold_version=LEGACY_INTERVAL_UTILITY_POLICY_VERSION,
        warning_status=warning,
        warning_code=INSUFFICIENT_SCOPE_SPECIFICITY if warning else None,
        severity="warning" if warning else "ok",
        explanation=(
            "The validated predictive interval is broad relative to the point estimate."
            if warning
            else "The predictive interval is within the historical v1 threshold."
        ),
        next_action=(
            "Provide more specific request-time scope information. Additional scope "
            "improves request quality and future learning but does not guarantee a "
            "different current prediction."
            if warning
            else "Use the interval subject to its evidence tier and decision guidance."
        ),
        requested_next_information=REQUESTED_NEXT_INFORMATION,
    )

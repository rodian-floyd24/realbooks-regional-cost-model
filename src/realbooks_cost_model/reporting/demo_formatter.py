from __future__ import annotations

from typing import Any


SUPPORT_LEVEL_LABELS = {
    "zip_code": "zip",
    "regional_cost_zone": "candidate_zone",
    "county": "county",
    "state": "state",
    "global": "service_category_baseline",
    "none": "none",
}


def build_warnings(
    support_level: str,
    support_count: int,
    estimator_warnings: list[str],
    min_observations: int,
) -> list[str]:
    """Return stakeholder-readable warnings for sparse or broad fallback results."""
    warnings = list(estimator_warnings)

    if support_level != "zip" and support_level != "none":
        warnings.append(
            "ZIP-level support is below the MVP threshold; estimate falls back to broader geography."
        )

    if support_count < min_observations:
        warnings.append(
            "Support is sparse; treat this as directional and do not over-interpret precision."
        )

    if support_level == "service_category_baseline":
        warnings.append(
            "No supported local geography was available; service-category baseline is the only usable signal."
        )

    return warnings


def fallback_path(fallback_level: str) -> list[str]:
    """Return the display fallback path for an estimator fallback level."""
    ordered_levels = ["zip_code", "regional_cost_zone", "county", "state", "global", "none"]
    labels = [SUPPORT_LEVEL_LABELS[level] for level in ordered_levels]

    try:
        index = ordered_levels.index(fallback_level)
    except ValueError:
        return [fallback_level]

    path = labels[: index + 1]
    if fallback_level == "none":
        return [label for label in path if label != "service_category_baseline"]
    return path


def format_estimator_result(
    raw_result: dict[str, Any],
    service_category: str,
    scenario_id: str,
    title: str,
    min_observations: int,
) -> dict[str, Any]:
    """Format grouped-estimator output into the stable demo JSON contract."""
    fallback_level = raw_result["fallback_level_used"]
    support_level = SUPPORT_LEVEL_LABELS.get(fallback_level, fallback_level)
    support_count = int(raw_result["observation_count"])
    warnings = build_warnings(
        support_level=support_level,
        support_count=support_count,
        estimator_warnings=raw_result["warnings"],
        min_observations=min_observations,
    )

    return {
        "scenario_id": scenario_id,
        "title": title,
        "input": {
            "zip": raw_result["zip_code"],
            "service_category": service_category,
        },
        "estimate": {
            "predicted_cost": round_optional(raw_result["predicted_cost"]),
            "low": round_optional(raw_result["low_estimate"]),
            "high": round_optional(raw_result["high_estimate"]),
            "currency": "USD",
        },
        "support": {
            "support_level": support_level,
            "support_count": support_count,
            "fallback_path": fallback_path(fallback_level),
            "credibility_weight": round(float(raw_result["credibility_score"]), 2),
        },
        "warnings": warnings,
    }


def format_currency(value: float | None) -> str:
    """Format an optional USD value for display."""
    if value is None:
        return "n/a"
    return f"${value:,.2f}"


def round_optional(value: Any) -> float | None:
    """Round optional numeric values for JSON output."""
    if value is None:
        return None
    return round(float(value), 2)

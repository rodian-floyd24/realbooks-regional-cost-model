from __future__ import annotations

import math
from typing import Any


def compute_credibility_weight(
    support_count: int,
    min_support: int,
    cost_cv: float | None = None,
    recency_days: int | None = None,
) -> float:
    """Compute bounded credibility weight for local evidence vs baseline."""
    support = _nonnegative_number(support_count, "support_count")
    minimum = _positive_number(min_support, "min_support")
    weight = support / (support + minimum)

    if cost_cv is not None:
        cv = _nonnegative_number(cost_cv, "cost_cv")
        if cv > 1.0:
            weight *= max(0.25, 1.0 / cv)

    if recency_days is not None:
        recency = _nonnegative_number(recency_days, "recency_days")
        if recency > 365:
            weight *= 0.75
        if recency > 730:
            weight *= 0.75

    return round(max(0.0, min(1.0, float(weight))), 6)


def compute_credibility_breakdown(
    support_count: int,
    min_support: int,
    cost_cv: float | None = None,
    recency_days: int | None = None,
) -> dict[str, Any]:
    """Explain a credibility weight as auditable subcomponents (not a black box).

    Returns the support score ``n / (n + k)``, the multiplicative variance and
    recency penalties applied, and the final bounded weight. The product of the
    support score and the two penalties equals the weight returned by
    ``compute_credibility_weight`` for the same inputs (modulo final rounding and
    the [0, 1] clamp), so callers can show *why* an estimate earned its weight.
    """
    support = _nonnegative_number(support_count, "support_count")
    minimum = _positive_number(min_support, "min_support")
    support_score = support / (support + minimum)

    variance_penalty = 1.0
    if cost_cv is not None:
        cv = _nonnegative_number(cost_cv, "cost_cv")
        if cv > 1.0:
            variance_penalty = max(0.25, 1.0 / cv)

    recency_penalty = 1.0
    if recency_days is not None:
        recency = _nonnegative_number(recency_days, "recency_days")
        if recency > 365:
            recency_penalty *= 0.75
        if recency > 730:
            recency_penalty *= 0.75

    final_weight = compute_credibility_weight(support_count, min_support, cost_cv, recency_days)
    return {
        "support_count": int(support),
        "min_support": int(minimum),
        "support_score": round(float(support_score), 6),
        "variance_penalty": round(float(variance_penalty), 6),
        "recency_penalty": round(float(recency_penalty), 6),
        "final_credibility_weight": final_weight,
        "formula": "weight = clamp(support/(support+min_support) * variance_penalty * recency_penalty, 0, 1)",
        "engineering_prior": True,
    }


def blend_local_with_baseline(
    local_estimate: float | None,
    baseline_estimate: float,
    credibility_weight: float,
) -> float:
    """Blend local and baseline estimates using a validated credibility weight."""
    baseline = _nonnegative_number(baseline_estimate, "baseline_estimate")
    weight = _bounded_weight(credibility_weight)
    if local_estimate is None or weight == 0:
        return float(baseline)
    local = _nonnegative_number(local_estimate, "local_estimate")
    if weight == 1:
        return float(local)
    return float(weight * local + (1 - weight) * baseline)


def _nonnegative_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric.") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    if number < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    return number


def _positive_number(value: Any, field_name: str) -> float:
    number = _nonnegative_number(value, field_name)
    if number <= 0:
        raise ValueError(f"{field_name} must be positive.")
    return number


def _bounded_weight(value: Any) -> float:
    weight = _nonnegative_number(value, "credibility_weight")
    if weight > 1:
        raise ValueError("credibility_weight must be between 0.0 and 1.0.")
    return weight

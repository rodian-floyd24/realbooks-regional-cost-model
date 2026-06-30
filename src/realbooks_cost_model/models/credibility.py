"""Baseline/evaluation credibility policy for the K5 MVP estimator.

This is the *baseline* credibility policy used by diagnostics, the K5 baseline
estimator, and geographic zone-validation support classes. The canonical
quote/resolution credibility policy lives in
``realbooks_cost_model.pricing.credibility``. The weight here uses the simple,
explainable engineering prior ``w = n / (n + k)`` with ``k = 25`` — an
engineering prior, not a learned actuarial credibility parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

#: Engineering-prior constant for the ``n / (n + k)`` credibility weight.
ENGINEERING_PRIOR_K: int = 25


def classify_support(n_observations: int | float) -> str:
    """Classify how much local transaction support backs an estimate.

    Thresholds are deliberately coarse and conservative: support counts are
    transaction counts, not independent contractor quotes.
    """
    n = _validate_nonnegative_number(n_observations, "n_observations")
    if n >= 25:
        return "high support"
    if n >= 10:
        return "medium support"
    if n >= 3:
        return "low support"
    return "sparse"


def credibility_weight(
    n_observations: int | float, k: int | float = ENGINEERING_PRIOR_K
) -> float:
    """Return the credibility weight ``w = n / (n + k)`` in ``[0, 1]``.

    ``k`` is an engineering prior (default 25), not a learned parameter.
    """
    n = _validate_nonnegative_number(n_observations, "n_observations")
    k_value = _validate_positive_number(k, "k")
    weight = n / (n + k_value)
    return max(0.0, min(1.0, float(weight)))


@dataclass
class CredibilityEstimate:
    """Diagnostics for a single credibility-weighted blend.

    ``estimate = w * local + (1 - w) * prior`` where ``w`` is the credibility
    weight for the local support count.
    """

    estimate: float
    credibility_weight: float
    local_estimate: float
    prior_estimate: float
    local_support_count: int | float
    fallback_level: str
    k: int | float = ENGINEERING_PRIOR_K

    def to_dict(self) -> dict[str, Any]:
        return {
            "estimate": self.estimate,
            "credibility_weight": self.credibility_weight,
            "local_estimate": self.local_estimate,
            "prior_estimate": self.prior_estimate,
            "local_support_count": self.local_support_count,
            "fallback_level": self.fallback_level,
            "k": self.k,
        }


def credibility_weighted_estimate(
    local_estimate: float,
    prior_estimate: float,
    local_support_count: int | float,
    fallback_level: str,
    k: int | float = ENGINEERING_PRIOR_K,
) -> CredibilityEstimate:
    """Blend a local estimate toward a prior using the engineering-prior weight.

    As local support grows the weight shifts from the prior toward the local
    estimate. This is intentionally transparent and auditable.
    """
    local = _validate_number(local_estimate, "local_estimate")
    prior = _validate_number(prior_estimate, "prior_estimate")
    weight = credibility_weight(local_support_count, k=k)
    estimate = weight * local + (1.0 - weight) * prior
    return CredibilityEstimate(
        estimate=estimate,
        credibility_weight=weight,
        local_estimate=local,
        prior_estimate=prior,
        local_support_count=local_support_count,
        fallback_level=fallback_level,
        k=k,
    )


def _validate_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric.") from exc
    if not isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    return number


def _validate_nonnegative_number(value: Any, field_name: str) -> float:
    number = _validate_number(value, field_name)
    if number < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    return number


def _validate_positive_number(value: Any, field_name: str) -> float:
    number = _validate_number(value, field_name)
    if number <= 0:
        raise ValueError(f"{field_name} must be positive.")
    return number

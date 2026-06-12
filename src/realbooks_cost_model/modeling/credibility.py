from math import isfinite
from typing import Any

from realbooks_cost_model.data.validators import validate_nonnegative_cost
from realbooks_cost_model.models.credibility import ENGINEERING_PRIOR_K


"""Legacy/prototype credibility helpers.

The canonical quote/resolution credibility policy lives in
``realbooks_cost_model.pricing.credibility`` and is used by
``pricing.resolve_price_for_location``. The baseline/evaluation credibility
policy lives in ``realbooks_cost_model.models.credibility``. This module remains
only for older demos and modeling helpers that blend seed, external benchmark,
and live-cost priors.
"""


def credibility_weight(n_observations: int | float, k: int | float = ENGINEERING_PRIOR_K) -> float:
    """
    Calculate credibility weight for live observations.

    `n_observations` may be a raw observation count or an effective sample
    size. The formula remains `w = n / (n + k)`.

    Uses the MVP formula `w = n / (n + k)`. The default `k = 25` is an
    engineering prior, not a learned actuarial credibility parameter.
    """
    n = _validate_nonnegative_number(n_observations, "n_observations")
    k_value = _validate_positive_number(k, "k")

    weight = n / (n + k_value)

    return max(0.0, min(1.0, float(weight)))


def blend_seed_and_live(
    seed_cost: float,
    live_cost: float | None,
    n_live: int | float,
    k: int | float = ENGINEERING_PRIOR_K,
) -> float:
    """
    Blend a seed cost with live RealBooks transaction cost evidence.

    `n_live` may be a raw observation count or an effective sample size.
    `live_cost` should represent an aggregated live cost estimate for the same
    service/geographic segment, such as a mean, median, or other approved
    summary. If live cost is missing or live sample size is zero, the seed cost
    is returned. Otherwise the live weight follows `n / (n + k)`.
    """
    seed = _require_nonnegative_cost(seed_cost, "seed_cost")

    if live_cost is None:
        # Validate n_live and k even when no live cost is supplied.
        credibility_weight(n_live, k=k)
        return seed

    live = _require_nonnegative_cost(live_cost, "live_cost")
    live_weight = credibility_weight(n_live, k=k)

    if live_weight == 0:
        return seed

    estimate = (1 - live_weight) * seed + live_weight * live
    return _require_nonnegative_cost(estimate, "estimate")


def blend_seed_external_live(
    seed_cost: float,
    external_cost: float | None,
    live_cost: float | None,
    n_live: int | float,
    external_weight: float = 0.2,
    k: int | float = ENGINEERING_PRIOR_K,
) -> float:
    """
    Blend seed, external benchmark, and live RealBooks cost evidence.

    `n_live` may be a raw observation count or an effective sample size.
    `live_cost` should represent an aggregated live cost estimate for the same
    service/geographic segment, such as a mean, median, or other approved
    summary.

    External benchmark data acts as a small prior or high-side reference. Live
    data increasingly overrides that prior as the live sample size grows.
    """
    prior = calculate_seed_external_prior(
        seed_cost=seed_cost,
        external_cost=external_cost,
        external_weight=external_weight,
    )

    if live_cost is None:
        # Validate n_live and k even when no live cost is supplied.
        credibility_weight(n_live, k=k)
        return prior

    live = _require_nonnegative_cost(live_cost, "live_cost")
    live_weight = credibility_weight(n_live, k=k)

    if live_weight == 0:
        return prior

    estimate = (1 - live_weight) * prior + live_weight * live
    return _require_nonnegative_cost(estimate, "estimate")


def calculate_seed_external_prior(
    seed_cost: float,
    external_cost: float | None,
    external_weight: float = 0.2,
) -> float:
    """Create a seed/external prior before blending with live transaction data."""
    external_weight = _validate_number(external_weight, "external_weight")

    if not 0 <= external_weight <= 1:
        raise ValueError("external_weight must be between 0 and 1.")

    seed = _require_nonnegative_cost(seed_cost, "seed_cost")

    if external_cost is None:
        return seed

    external = _require_nonnegative_cost(external_cost, "external_cost")
    prior = (1 - external_weight) * seed + external_weight * external

    return _require_nonnegative_cost(prior, "prior_cost")


def effective_sample_size_weight(
    n_observations: int | float,
    reliability: float = 1.0,
    k: int | float = ENGINEERING_PRIOR_K,
) -> float:
    """
    Calculate credibility weight after adjusting observations for reliability.

    `n_observations` may be a raw observation count or an effective sample
    size.

    `reliability` is reserved for later data-quality weighting while keeping the
    MVP formula simple and explainable.
    """
    reliability = _validate_number(reliability, "reliability")

    if not 0 <= reliability <= 1:
        raise ValueError("reliability must be between 0 and 1.")

    n = _validate_nonnegative_number(n_observations, "n_observations")
    k_value = _validate_positive_number(k, "k")
    n_effective = n * reliability
    weight = n_effective / (n_effective + k_value)

    return max(0.0, min(1.0, float(weight)))


def _require_nonnegative_cost(value: Any, field_name: str) -> float:
    validated = validate_nonnegative_cost(value, field_name)

    if validated is None:
        raise ValueError(f"{field_name} is required.")

    return validated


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


def compute_mvp_credibility_score(
    n_observations: int, 
    fallback_level: str, 
    source_mix: dict = None
) -> float:
    """
    Computes a rule-based MVP credibility score based on observation count, 
    fallback level, and source quality.
    
    Returns a score between 0.0 and 1.0.
    """
    # 1. Base score from observation count (similar to Buhlmann credibility)
    k = 15.0 # Need 15 observations to hit 0.5 base score
    base_score = n_observations / (n_observations + k)
    
    # 2. Fallback penalty
    fallback_penalties = {
        "zip_code": 1.0,
        "regional_cost_zone": 0.9,
        "county": 0.75,
        "state": 0.5,
        "global": 0.3,
        "none": 0.0
    }
    penalty = fallback_penalties.get(fallback_level, 0.0)
    
    # 3. Source penalty
    # If using purely internal data, 1.0. If relying heavily on external, penalty.
    source_penalty = 1.0
    if source_mix and "internal_realbooks" in source_mix:
        internal_ratio = source_mix["internal_realbooks"]
        # slight penalty for not being internal
        source_penalty = 0.8 + (0.2 * internal_ratio)
        
    score = base_score * penalty * source_penalty
    return max(0.0, min(1.0, float(score)))

from dataclasses import dataclass

from realbooks_cost_model.modeling.credibility import (
    blend_seed_external_live as _blend_seed_external_live,
    calculate_seed_external_prior,
    credibility_weight,
    validate_nonnegative_cost,
)


@dataclass(frozen=True)
class BlendedCostEstimate:
    """Diagnostic result from the MVP credibility-weighted cost estimator."""

    estimated_cost: float
    prior_cost: float
    seed_cost: float
    external_cost: float | None
    live_cost: float | None
    n_live: float
    live_weight: float
    external_weight: float
    method: str


def estimate_blended_cost(
    seed_cost: float,
    external_cost: float | None = None,
    live_cost: float | None = None,
    n_live: int | float = 0,
    external_weight: float = 0.2,
    k: int | float = 25,
) -> BlendedCostEstimate:
    """
    Estimate rehab cost with seed, external benchmark, and live evidence.

    `n_live` may be a raw observation count or an effective sample size.
    `live_cost` should represent an aggregated live cost estimate for the same
    service/geographic segment, such as a mean, median, or other approved
    summary.

    Returns diagnostics so callers can explain which sources contributed and
    how much live transaction credibility was used.
    """
    seed = _require_present_cost(seed_cost, "seed_cost")
    external = validate_nonnegative_cost(external_cost, "external_cost")
    live = validate_nonnegative_cost(live_cost, "live_cost")
    prior = calculate_seed_external_prior(seed, external, external_weight=external_weight)

    if live is None:
        # Validate n_live and k even when no live cost is supplied.
        credibility_weight(n_live, k=k)
        live_weight = 0.0
    else:
        live_weight = credibility_weight(n_live, k=k)

    if live is None or live_weight == 0:
        estimated_cost = prior
    else:
        estimated_cost = (1 - live_weight) * prior + live_weight * live

    estimated = _require_present_cost(estimated_cost, "estimated_cost")

    return BlendedCostEstimate(
        estimated_cost=estimated,
        prior_cost=prior,
        seed_cost=seed,
        external_cost=external,
        live_cost=live,
        n_live=float(n_live),
        live_weight=live_weight,
        external_weight=external_weight,
        method=_determine_method(external, live, live_weight),
    )


def blend_seed_external_live(
    seed_cost: float,
    external_cost: float | None,
    live_cost: float | None,
    n_live: int | float,
    external_weight: float = 0.2,
    k: int | float = 25,
) -> float:
    """Scalar convenience wrapper around the canonical blend function.

    The canonical implementation is
    ``realbooks_cost_model.modeling.credibility.blend_seed_external_live``
    (imported here as ``_blend_seed_external_live``). This same-named wrapper is
    intentional: ``estimate_blended_cost`` returns full diagnostics, while this
    function returns only the blended float. Both names are part of the public
    API and are covered by tests; do not remove or rename them.
    """
    return _blend_seed_external_live(
        seed_cost=seed_cost,
        external_cost=external_cost,
        live_cost=live_cost,
        n_live=n_live,
        external_weight=external_weight,
        k=k,
    )


def _determine_method(
    external_cost: float | None,
    live_cost: float | None,
    live_weight: float,
) -> str:
    has_external = external_cost is not None
    has_live = live_cost is not None and live_weight > 0

    if has_external and has_live:
        return "seed_external_live_blend"

    if has_external:
        return "seed_external_prior"

    if has_live:
        return "seed_live_blend"

    return "seed_only"


def _require_present_cost(value: float | int | None, field_name: str) -> float:
    cost = validate_nonnegative_cost(value, field_name)

    if cost is None:
        raise ValueError(f"{field_name} is required.")

    return cost

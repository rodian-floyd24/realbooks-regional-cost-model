"""Legacy/seed-blend modeling interfaces for explainable rehab-cost baselines.

NOTE: This subpackage is a supporting/legacy layer, not the canonical estimator.
The canonical, auditable estimation entry point is
``realbooks_cost_model.pricing.resolve_price_for_location``. The functions here
(seed/external/live blending, the grouped-median prototype) remain for the
3-tier blend demos and existing tests; new code should prefer the pricing
resolver. See ADR 0001 (``docs/adr/0001-modeling-package-disposition.md``) and ``docs/methodology/CREDIBILITY.md``.
"""

from realbooks_cost_model.modeling.cost_estimator import (
    BlendedCostEstimate,
    blend_seed_external_live,
    estimate_blended_cost,
)
from realbooks_cost_model.modeling.credibility import (
    calculate_seed_external_prior,
    credibility_weight,
    effective_sample_size_weight,
    validate_nonnegative_cost,
)
from realbooks_cost_model.modeling.grouped_estimator import (
    GroupedCostEstimate,
    GroupedMedianEstimator,
)

__all__ = [
    "BlendedCostEstimate",
    "GroupedCostEstimate",
    "GroupedMedianEstimator",
    "blend_seed_external_live",
    "estimate_blended_cost",
    "calculate_seed_external_prior",
    "credibility_weight",
    "effective_sample_size_weight",
    "validate_nonnegative_cost",
]

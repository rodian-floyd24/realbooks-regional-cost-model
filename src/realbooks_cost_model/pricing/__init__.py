"""Legacy-compatible geographic pricing-resolution helpers.

``resolve_price_for_location`` remains available for older callers and
geographic research. The current Streamlit serving path is
``realbooks_cost_model.serving.serve_estimate`` using the frozen
positive-billing estimator. Provider/listing geography is diagnostic and has
zero production weight.
"""

from realbooks_cost_model.pricing.credibility import (
    blend_local_with_baseline,
    compute_credibility_weight,
)
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    resolve_price_for_location,
)
from realbooks_cost_model.pricing.geographic_support import (
    SupportThresholds,
    build_geographic_support_table,
    get_support_for_geo,
)
from realbooks_cost_model.pricing.resolution import GeographicPricingResolution

__all__ = [
    "GeographicPricingResolution",
    "SupportThresholds",
    "blend_local_with_baseline",
    "build_geographic_support_table",
    "compute_credibility_weight",
    "get_support_for_geo",
    "resolve_price_for_location",
]

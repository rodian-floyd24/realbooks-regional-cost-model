"""Canonical geographic pricing-resolution layer for the RealBooks MVP.

``resolve_price_for_location`` is the canonical, auditable estimation entry point
for the project. It walks the documented fallback hierarchy and returns an
auditable result (support counts, credibility weight, confidence, warnings, and
a full fallback trace). Provider/listing geography is summarized as a diagnostic
signal only and never affects the final estimate.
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

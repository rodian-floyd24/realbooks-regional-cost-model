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
from realbooks_cost_model.pricing.scope_catalog import (
    GeographyAdjustment,
    ScopeCatalog,
    ScopeCatalogEstimate,
    ScopeEstimateRequest,
    build_scope_feedback_observations,
    build_scope_review_queue,
    estimate_scope_cost,
    load_scope_catalog,
)
from realbooks_cost_model.pricing.scope_evidence import (
    GeographyPriorProfile,
    ScopeEvidenceSummary,
    build_geography_profiles,
    build_realbooks_scope_aggregates,
    build_scope_aligned_synthetic,
    build_synthetic_scope_aggregates,
    load_geography_profiles,
    resolve_scope_geography,
)

__all__ = [
    "GeographicPricingResolution",
    "GeographyAdjustment",
    "GeographyPriorProfile",
    "SupportThresholds",
    "ScopeCatalog",
    "ScopeCatalogEstimate",
    "ScopeEstimateRequest",
    "ScopeEvidenceSummary",
    "blend_local_with_baseline",
    "build_scope_feedback_observations",
    "build_geography_profiles",
    "build_realbooks_scope_aggregates",
    "build_scope_review_queue",
    "build_scope_aligned_synthetic",
    "build_synthetic_scope_aggregates",
    "build_geographic_support_table",
    "compute_credibility_weight",
    "estimate_scope_cost",
    "get_support_for_geo",
    "load_scope_catalog",
    "load_geography_profiles",
    "resolve_price_for_location",
    "resolve_scope_geography",
]

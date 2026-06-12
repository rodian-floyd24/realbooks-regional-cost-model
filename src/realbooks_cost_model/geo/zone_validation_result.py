"""Category-specific candidate pricing-zone validation results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from realbooks_cost_model.geo.taxonomy import GeoPricingRole, GeoValidationStatus


@dataclass(frozen=True)
class ZoneValidationResult:
    """Validation result for one zone/category/subcategory segment."""

    zone_id: str
    zone_name: str
    service_category: str
    subcategory: str | None = None
    candidate_zone_version: str = "unknown"
    evaluation_version: str = "unknown"
    support_count: int = 0
    vendor_count: int = 0
    property_count: int = 0
    top_vendor_share: float | None = None
    date_min: str | None = None
    date_max: str | None = None
    time_span_months: float | None = None
    baseline_mae: float | None = None
    zone_mae: float | None = None
    mae_improvement_pct: float | None = None
    baseline_median_absolute_error: float | None = None
    zone_median_absolute_error: float | None = None
    rmse: float | None = None
    mape: float | None = None
    zone_multiplier: float | None = None
    zone_multiplier_ci_low: float | None = None
    zone_multiplier_ci_high: float | None = None
    bootstrap_n: int = 0
    uncertainty_label: str = "insufficient_support"
    validation_status: str = GeoValidationStatus.EXPERIMENTAL.value
    pricing_role: str = GeoPricingRole.CANDIDATE_FEATURE.value
    support_status: str = "insufficient_support"
    promotion_eligible: bool = False
    promotion_blockers: tuple[str, ...] = field(default_factory=tuple)
    warning_or_limitation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return asdict(self)

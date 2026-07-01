"""Serializable result object for the K5 baseline/evaluation estimator.

This is a transparent diagnostic payload, not a production quote. The canonical
quote/resolution surface is ``pricing.resolve_price_for_location``. The public
money field is ``predicted_cost``; ``estimated_cost`` is retained only as a
read-only compatibility alias and is intentionally *not* serialized so callers
do not start depending on two names for the same number.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class PredictionResult:
    """Structured output of a single baseline cost prediction."""

    predicted_cost: float
    item_category: str
    zip_code: str | None = None
    low_estimate: float | None = None
    high_estimate: float | None = None
    county: str | None = None
    state: str = "FL"
    regional_cost_zone: str | None = None
    regional_cost_zone_name: str | None = None
    observation_count: int = 0
    credibility_score: float = 0.0
    credibility_label: str = "low"
    source_mix: dict[str, float] = field(
        default_factory=lambda: {"internal_realbooks": 1.0, "external_benchmark": 0.0}
    )
    method: str = "credibility_weighted"
    support_count: int = 0
    support_class: str = "sparse"
    credibility_weight: float = 0.0
    fallback_level_used: str = "global"
    fallback_path: list[str] = field(default_factory=list)
    geo_assignment_method: str | None = None
    warnings: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    @property
    def estimated_cost(self) -> float:
        """Backward-compatible alias for :attr:`predicted_cost` (not serialized)."""
        return self.predicted_cost

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable payload.

        ``estimated_cost`` is a property, not a field, so it is deliberately
        absent from this payload — ``predicted_cost`` is the single canonical
        money key.
        """
        return asdict(self)

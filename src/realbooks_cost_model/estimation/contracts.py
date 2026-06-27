"""Cost-estimate contract types shared by Projects and the AI agents.

See docs/estimate_contract.md. Ranges are observed empirical quantiles, never
model variance presented as a confidence interval.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FinishTier = Literal["basic", "standard", "premium"]
Scope = Literal["labor", "material", "labor_and_material"]
Urgency = Literal["standard", "expedited", "emergency"]
GeoLevel = Literal["zip", "county", "metro", "state", "national", "none"]
SupportClass = Literal["high", "moderate", "sparse"]

# Scope taxonomy (allowed values), surfaced for validation and product alignment.
FINISH_TIERS: tuple[FinishTier, ...] = ("basic", "standard", "premium")
SCOPES: tuple[Scope, ...] = ("labor", "material", "labor_and_material")
URGENCIES: tuple[Urgency, ...] = ("standard", "expedited", "emergency")


class EstimateRequest(BaseModel):
    """A single line item to estimate (item → grouped into room → project)."""
    category: str
    subcategory: str | None = None
    quantity: float = Field(default=1.0, gt=0)
    unit: str | None = None
    finish_tier: FinishTier | None = None
    scope: Scope | None = None
    urgency: Urgency | None = None

    # Location, most specific first; advisory in this version.
    zip_code: str | None = None
    county: str | None = None
    metro: str | None = None
    state: str | None = None

    # Grouping label only.
    room: str | None = None


class ItemEstimate(BaseModel):
    central_estimate: float
    low_estimate: float
    high_estimate: float

    category: str
    subcategory: str | None = None
    room: str | None = None
    quantity: float = 1.0

    geographic_level_used: GeoLevel = "none"
    sample_support: int = 0
    support_class: SupportClass = "sparse"
    credibility: float = 0.0
    credibility_label: str = "low"
    source_basis: dict[str, float] = Field(default_factory=dict)

    method: str = "empirical_median_credibility_weighted"
    fallback_level: str = "global"
    fallback_trace: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RoomEstimate(BaseModel):
    room: str
    central_estimate: float
    low_estimate: float
    high_estimate: float
    # Naive additive band retained for transparency (see contract doc).
    naive_low: float
    naive_high: float

    items: list[ItemEstimate] = Field(default_factory=list)
    sample_support: int = 0
    support_class: SupportClass = "sparse"
    range_basis: str = "quadrature_half_widths_independence_approximation"
    warnings: list[str] = Field(default_factory=list)


class ProjectEstimate(BaseModel):
    central_estimate: float
    low_estimate: float
    high_estimate: float
    naive_low: float
    naive_high: float

    rooms: list[RoomEstimate] = Field(default_factory=list)
    sample_support: int = 0
    support_class: SupportClass = "sparse"
    range_basis: str = "quadrature_half_widths_independence_approximation"
    warnings: list[str] = Field(default_factory=list)

"""Research-only labor/material/other geographic decomposition.

The serving property estimator intentionally does not import this module.  It
defines the proposed next-generation contract and a deterministic preview so
that component evidence can be collected and tested without changing frozen
production prices.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


COMPONENT_GEOGRAPHY_RESEARCH_VERSION = "component-geography-research.v1"
COMPONENT_GEOGRAPHY_PROMOTION_STATUS = "research_only_not_serving"


class CostComponent(StrEnum):
    labor = "labor"
    material = "material"
    other = "other"


class ComponentShare(BaseModel):
    """One governed share of a baseline allowance."""

    component: CostComponent
    share: float = Field(ge=0, le=1, allow_inf_nan=False)
    source: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    validation_status: str = Field(min_length=1)


class ComponentMultiplier(BaseModel):
    """A geography multiplier that is valid for exactly one component."""

    component: CostComponent
    value: float = Field(gt=0, allow_inf_nan=False)
    baseline_geography: str = Field(min_length=1)
    target_geography: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_year: str = Field(min_length=1)
    effective_date: str = Field(min_length=1)
    version: str = Field(min_length=1)
    validation_status: str = Field(min_length=1)


class ComponentGeographySpec(BaseModel):
    """Complete non-serving component geography research specification."""

    research_version: Literal["component-geography-research.v1"] = (
        COMPONENT_GEOGRAPHY_RESEARCH_VERSION
    )
    promotion_status: Literal["research_only_not_serving"] = (
        COMPONENT_GEOGRAPHY_PROMOTION_STATUS
    )
    shares: list[ComponentShare]
    multipliers: list[ComponentMultiplier]

    @model_validator(mode="after")
    def validate_complete_contract(self) -> "ComponentGeographySpec":
        expected = set(CostComponent)
        share_components = [item.component for item in self.shares]
        multiplier_components = [item.component for item in self.multipliers]
        if set(share_components) != expected or len(share_components) != len(expected):
            raise ValueError("shares must contain labor, material, and other exactly once")
        if set(multiplier_components) != expected or len(multiplier_components) != len(expected):
            raise ValueError(
                "multipliers must contain labor, material, and other exactly once"
            )
        if not math.isclose(sum(item.share for item in self.shares), 1.0, abs_tol=1e-9):
            raise ValueError("component shares must sum to 1.0")
        baseline = {item.baseline_geography for item in self.multipliers}
        target = {item.target_geography for item in self.multipliers}
        if len(baseline) != 1 or len(target) != 1:
            raise ValueError("all component multipliers must use one baseline and target")
        return self


class ComponentAdjustmentLine(BaseModel):
    component: CostComponent
    baseline_amount: float = Field(ge=0, allow_inf_nan=False)
    multiplier: float = Field(gt=0, allow_inf_nan=False)
    adjusted_amount: float = Field(ge=0, allow_inf_nan=False)
    share_source: str
    multiplier_source: str


class ComponentGeographyPreview(BaseModel):
    """Diagnostic result that is never a served estimate."""

    research_version: Literal["component-geography-research.v1"] = (
        COMPONENT_GEOGRAPHY_RESEARCH_VERSION
    )
    promotion_status: Literal["research_only_not_serving"] = (
        COMPONENT_GEOGRAPHY_PROMOTION_STATUS
    )
    baseline_total: float = Field(ge=0, allow_inf_nan=False)
    adjusted_total: float = Field(ge=0, allow_inf_nan=False)
    effective_scalar: float = Field(gt=0, allow_inf_nan=False)
    components: list[ComponentAdjustmentLine]
    disclaimer: str = (
        "Research preview only. Component shares and indices must pass prospective "
        "validation and human promotion before serving; this result is not a price."
    )


def preview_component_geography(
    baseline_total: float,
    spec: ComponentGeographySpec,
) -> ComponentGeographyPreview:
    """Apply component-specific multipliers without mutating any estimate input."""

    if not math.isfinite(baseline_total) or baseline_total < 0:
        raise ValueError("baseline_total must be a finite non-negative amount")
    multipliers = {item.component: item for item in spec.multipliers}
    components: list[ComponentAdjustmentLine] = []
    for share in spec.shares:
        multiplier = multipliers[share.component]
        baseline_amount = baseline_total * share.share
        components.append(
            ComponentAdjustmentLine(
                component=share.component,
                baseline_amount=baseline_amount,
                multiplier=multiplier.value,
                adjusted_amount=baseline_amount * multiplier.value,
                share_source=share.source,
                multiplier_source=multiplier.source,
            )
        )
    adjusted = sum(item.adjusted_amount for item in components)
    return ComponentGeographyPreview(
        baseline_total=baseline_total,
        adjusted_total=adjusted,
        effective_scalar=(adjusted / baseline_total if baseline_total else 1.0),
        components=components,
    )

"""Seed-pricing record schema (Tier 1 prior, additive and non-canonical).

A `SeedPricingRecord` is a rule-of-thumb price lifted from the BRRRS rehab
calculator workbook, CPI-uplifted and rounded per Aaron's guidance. It is a
PRIOR for the seed->live blend in `modeling/credibility.py` — never a live
transaction, never an observed Sarasota price, and never a geographic support
count. Source provenance (workbook, sheet, cell) is mandatory so every seed
number remains auditable back to its origin.
"""

import math

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.transaction_schema import normalize_controlled_value
from realbooks_cost_model.data.validators import (
    validate_nonnegative_cost,
    validate_source_type,
)
from realbooks_cost_model.seed.cpi import (
    CpiAdjustment,
    adjust_price_for_cpi,
)

SEED_SOURCE_TYPE = "seed"
PRICING_BASIS_INVESTOR_DELIVERY = "investor_delivery"
HISTORICAL_MARKET_STL_MIDWEST = "stl_midwest"
COST_INCLUSION_ALL_INCLUSIVE = "all_inclusive"
ROUNDING_RULE_ROUND_UP_NEAREST_50 = "round_up_nearest_50"
SEED_ROUNDING_INCREMENT = 50
DEFAULT_VINTAGE_AGE_MONTHS_MIN = 12
DEFAULT_VINTAGE_AGE_MONTHS_MAX = 18

_ROUNDING_INCREMENT_BY_RULE = {
    ROUNDING_RULE_ROUND_UP_NEAREST_50: SEED_ROUNDING_INCREMENT,
}


class SeedPricingRecord(BaseModel):
    """One auditable Tier 1 seed price with full provenance and assumptions."""

    model_config = ConfigDict(str_strip_whitespace=True)

    seed_record_id: str = Field(..., min_length=1)
    seed_source: str = Field(..., min_length=1)
    seed_source_version: str = Field(..., min_length=1)
    source_type: str = SEED_SOURCE_TYPE
    parent_category: str = Field(..., min_length=1)
    seed_category: str = Field(..., min_length=1)
    seed_subcategory: str | None = None
    description: str | None = None
    scope_unit: str | None = None
    base_seed_price: float
    adjusted_seed_price: float
    pricing_basis: str = PRICING_BASIS_INVESTOR_DELIVERY
    historical_market: str = HISTORICAL_MARKET_STL_MIDWEST
    cost_inclusion: str = COST_INCLUSION_ALL_INCLUSIVE
    vintage_age_months_min: int = Field(default=DEFAULT_VINTAGE_AGE_MONTHS_MIN, ge=0)
    vintage_age_months_max: int = Field(default=DEFAULT_VINTAGE_AGE_MONTHS_MAX, ge=0)
    cpi_index_used: str = Field(..., min_length=1)
    cpi_uplift_rate: float
    rounding_rule: str = ROUNDING_RULE_ROUND_UP_NEAREST_50
    formula_source_cell: str = Field(..., min_length=1)
    sheet_name: str = Field(..., min_length=1)
    workbook_source: str = Field(..., min_length=1)
    notes: str | None = None
    usable_as_seed_prior: bool = True

    @field_validator("source_type", mode="before")
    @classmethod
    def validate_seed_source_type(cls, value: object) -> str:
        source_type = validate_source_type(value)
        if source_type != SEED_SOURCE_TYPE:
            raise ValueError(
                f"SeedPricingRecord.source_type must be '{SEED_SOURCE_TYPE}', "
                f"got '{source_type}'. Seed prices are priors, never "
                "live transactions or external benchmarks."
            )
        return source_type

    @field_validator("scope_unit", mode="before")
    @classmethod
    def validate_scope_unit(cls, value: object) -> str | None:
        return normalize_controlled_value("scope_unit", value)

    @field_validator("base_seed_price", "adjusted_seed_price")
    @classmethod
    def validate_prices(cls, value: float) -> float:
        price = validate_nonnegative_cost(value, "Seed prices")
        if price is None:
            raise ValueError("Seed prices are required.")
        return price

    @field_validator("rounding_rule")
    @classmethod
    def validate_rounding_rule(cls, value: str) -> str:
        if value not in _ROUNDING_INCREMENT_BY_RULE:
            supported = ", ".join(sorted(_ROUNDING_INCREMENT_BY_RULE))
            raise ValueError(f"Unsupported rounding_rule '{value}'. Supported: {supported}.")
        return value

    @field_validator("cpi_uplift_rate")
    @classmethod
    def validate_cpi_uplift_rate(cls, value: float) -> float:
        rate = float(value)
        if not math.isfinite(rate):
            raise ValueError("cpi_uplift_rate must be finite.")
        if rate < -1:
            raise ValueError("cpi_uplift_rate below -100% is not meaningful.")
        return rate

    @model_validator(mode="after")
    def validate_adjustment_consistency(self) -> "SeedPricingRecord":
        if self.vintage_age_months_min > self.vintage_age_months_max:
            raise ValueError(
                "vintage_age_months_min cannot exceed vintage_age_months_max."
            )

        if self.cpi_uplift_rate >= 0 and self.adjusted_seed_price < self.base_seed_price:
            raise ValueError(
                "adjusted_seed_price cannot be below base_seed_price when the "
                "CPI uplift is nonnegative."
            )

        increment = _ROUNDING_INCREMENT_BY_RULE[self.rounding_rule]
        remainder = self.adjusted_seed_price % increment
        if not (
            math.isclose(remainder, 0.0, abs_tol=1e-9)
            or math.isclose(remainder, increment, abs_tol=1e-9)
        ):
            raise ValueError(
                f"adjusted_seed_price {self.adjusted_seed_price} is not a "
                f"multiple of {increment} (rounding_rule {self.rounding_rule})."
            )

        if self.usable_as_seed_prior and self.scope_unit is None:
            raise ValueError(
                "A record without a controlled scope_unit cannot be flagged "
                "usable_as_seed_prior; set usable_as_seed_prior=False until "
                "the unit basis is confirmed."
            )

        return self


def make_seed_record(
    *,
    seed_record_id: str,
    parent_category: str,
    seed_category: str,
    base_seed_price: float,
    cpi: CpiAdjustment,
    formula_source_cell: str,
    sheet_name: str,
    workbook_source: str,
    seed_source: str,
    seed_source_version: str,
    scope_unit: str | None = None,
    seed_subcategory: str | None = None,
    description: str | None = None,
    notes: str | None = None,
    usable_as_seed_prior: bool = True,
) -> SeedPricingRecord:
    """Build a `SeedPricingRecord`, computing the CPI-adjusted rounded price.

    The adjusted price is always derived through `adjust_price_for_cpi` with
    the $50 round-up rule, so callers cannot introduce hand-typed adjusted
    prices that drift from the documented adjustment.
    """
    adjusted = adjust_price_for_cpi(
        base_seed_price,
        cpi.cpi_uplift_rate,
        rounding_increment=SEED_ROUNDING_INCREMENT,
    )
    return SeedPricingRecord(
        seed_record_id=seed_record_id,
        seed_source=seed_source,
        seed_source_version=seed_source_version,
        parent_category=parent_category,
        seed_category=seed_category,
        seed_subcategory=seed_subcategory,
        description=description,
        scope_unit=scope_unit,
        base_seed_price=base_seed_price,
        adjusted_seed_price=adjusted,
        cpi_index_used=cpi.cpi_index_used,
        cpi_uplift_rate=cpi.cpi_uplift_rate,
        formula_source_cell=formula_source_cell,
        sheet_name=sheet_name,
        workbook_source=workbook_source,
        notes=notes,
        usable_as_seed_prior=usable_as_seed_prior,
    )

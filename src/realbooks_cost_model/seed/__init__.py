"""Tier 1 seed-pricing layer (additive, non-canonical).

Seed pricing comes from the BRRRS rehab-calculator workbook: rule-of-thumb,
investor-delivery, all-inclusive prices with a Midwest/St. Louis historical
basis, 12-18 months old at intake. Seed records are PRIORS for the three-tier
blend (seed -> live transactions -> personalization) — they are never live
transaction observations, never Sarasota-specific observed pricing, and never
feed geographic support counts.

Nothing in this package is read by the canonical resolver, the K5
grouped-median estimator, or the demo app.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "CpiAdjustment",
    "DEFAULT_CPI_INDEX",
    "PROVISIONAL_CPI_ADJUSTMENT",
    "adjust_price_for_cpi",
    "PROPOSED_SEED_TO_SERVICE_CROSSWALK",
    "SeedCategoryCrosswalkEntry",
    "reviewed_crosswalk_entries",
    "COST_INCLUSION_ALL_INCLUSIVE",
    "DEFAULT_VINTAGE_AGE_MONTHS_MAX",
    "DEFAULT_VINTAGE_AGE_MONTHS_MIN",
    "HISTORICAL_MARKET_STL_MIDWEST",
    "PRICING_BASIS_INVESTOR_DELIVERY",
    "ROUNDING_RULE_ROUND_UP_NEAREST_50",
    "SEED_ROUNDING_INCREMENT",
    "SEED_SOURCE_TYPE",
    "SeedPricingRecord",
    "make_seed_record",
]

_EXPORT_MODULES = {
    "CpiAdjustment": "realbooks_cost_model.seed.cpi",
    "DEFAULT_CPI_INDEX": "realbooks_cost_model.seed.cpi",
    "PROVISIONAL_CPI_ADJUSTMENT": "realbooks_cost_model.seed.cpi",
    "adjust_price_for_cpi": "realbooks_cost_model.seed.cpi",
    "PROPOSED_SEED_TO_SERVICE_CROSSWALK": "realbooks_cost_model.seed.crosswalk",
    "SeedCategoryCrosswalkEntry": "realbooks_cost_model.seed.crosswalk",
    "reviewed_crosswalk_entries": "realbooks_cost_model.seed.crosswalk",
    "COST_INCLUSION_ALL_INCLUSIVE": "realbooks_cost_model.seed.seed_schema",
    "DEFAULT_VINTAGE_AGE_MONTHS_MAX": "realbooks_cost_model.seed.seed_schema",
    "DEFAULT_VINTAGE_AGE_MONTHS_MIN": "realbooks_cost_model.seed.seed_schema",
    "HISTORICAL_MARKET_STL_MIDWEST": "realbooks_cost_model.seed.seed_schema",
    "PRICING_BASIS_INVESTOR_DELIVERY": "realbooks_cost_model.seed.seed_schema",
    "ROUNDING_RULE_ROUND_UP_NEAREST_50": "realbooks_cost_model.seed.seed_schema",
    "SEED_ROUNDING_INCREMENT": "realbooks_cost_model.seed.seed_schema",
    "SEED_SOURCE_TYPE": "realbooks_cost_model.seed.seed_schema",
    "SeedPricingRecord": "realbooks_cost_model.seed.seed_schema",
    "make_seed_record": "realbooks_cost_model.seed.seed_schema",
}


def __getattr__(name: str) -> Any:
    """Load seed APIs only when requested, keeping external parsing lightweight."""
    module_name = _EXPORT_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value

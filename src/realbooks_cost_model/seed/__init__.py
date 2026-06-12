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

from realbooks_cost_model.seed.cpi import (
    CpiAdjustment,
    DEFAULT_CPI_INDEX,
    PROVISIONAL_CPI_ADJUSTMENT,
    adjust_price_for_cpi,
)
from realbooks_cost_model.seed.crosswalk import (
    PROPOSED_SEED_TO_SERVICE_CROSSWALK,
    SeedCategoryCrosswalkEntry,
    reviewed_crosswalk_entries,
)
from realbooks_cost_model.seed.seed_schema import (
    COST_INCLUSION_ALL_INCLUSIVE,
    DEFAULT_VINTAGE_AGE_MONTHS_MAX,
    DEFAULT_VINTAGE_AGE_MONTHS_MIN,
    HISTORICAL_MARKET_STL_MIDWEST,
    PRICING_BASIS_INVESTOR_DELIVERY,
    ROUNDING_RULE_ROUND_UP_NEAREST_50,
    SEED_ROUNDING_INCREMENT,
    SEED_SOURCE_TYPE,
    SeedPricingRecord,
    make_seed_record,
)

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

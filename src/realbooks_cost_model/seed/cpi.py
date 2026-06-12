"""CPI uplift utility for Tier 1 seed pricing.

Aaron's guidance: seed workbook prices are 12-18 months old and should be
uplifted by CPI, then rounded UP to the nearest $50. The uplift rate is never
hard-coded as truth: every adjustment carries auditable metadata
(`CpiAdjustment`), and tests inject explicit rates rather than fetching live
CPI.
"""

import math
from datetime import date
from decimal import ROUND_CEILING, Decimal

from pydantic import BaseModel, ConfigDict, Field

from realbooks_cost_model.data.validators import validate_nonnegative_cost

DEFAULT_CPI_INDEX = "CPI-U All Items, U.S. City Average (not seasonally adjusted)"


class CpiAdjustment(BaseModel):
    """Auditable record of which CPI assumption produced an adjusted price."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    cpi_index_used: str = Field(default=DEFAULT_CPI_INDEX, min_length=1)
    cpi_observation_date: date | None = None
    cpi_uplift_rate: float
    source_url: str | None = None
    notes: str | None = None


# Provisional engineering assumption, NOT an observed statistic: a placeholder
# 12-month CPI-U uplift to be replaced with the published BLS value (and its
# observation date + URL) before any stakeholder-facing seed estimate is shown.
PROVISIONAL_CPI_ADJUSTMENT = CpiAdjustment(
    cpi_index_used=DEFAULT_CPI_INDEX,
    cpi_observation_date=None,
    cpi_uplift_rate=0.03,
    source_url=None,
    notes=(
        "Provisional placeholder uplift pending confirmation against the "
        "published BLS CPI-U 12-month change for the workbook's price vintage "
        "(12-18 months old per Aaron, 2026-06). Configurable; do not present "
        "as an observed CPI statistic."
    ),
)


def adjust_price_for_cpi(
    base_price: float,
    uplift_rate: float,
    rounding_increment: float = 50,
    allow_negative_uplift: bool = False,
) -> float:
    """Uplift a seed price by a CPI rate and round UP to the nearest increment.

    adjusted = base_price * (1 + uplift_rate), then ceiling-rounded to a
    multiple of ``rounding_increment`` (default $50, per Aaron's rule). A zero
    base price stays zero. Negative base prices are rejected; negative uplift
    rates are rejected unless ``allow_negative_uplift`` is set (deflation must
    be an explicit, documented choice, not a silent input).
    """
    base = validate_nonnegative_cost(base_price, "base_price")
    if base is None:
        raise ValueError("base_price is required.")

    try:
        rate = float(uplift_rate)
    except (TypeError, ValueError) as exc:
        raise ValueError("uplift_rate must be numeric.") from exc
    if not math.isfinite(rate):
        raise ValueError("uplift_rate must be finite.")
    if rate < 0 and not allow_negative_uplift:
        raise ValueError(
            "Negative uplift_rate rejected; pass allow_negative_uplift=True "
            "to apply deflation explicitly."
        )
    if rate < -1:
        raise ValueError("uplift_rate below -100% is not meaningful.")

    try:
        increment = float(rounding_increment)
    except (TypeError, ValueError) as exc:
        raise ValueError("rounding_increment must be numeric.") from exc
    if not math.isfinite(increment) or increment <= 0:
        raise ValueError("rounding_increment must be positive.")

    # Decimal-by-string keeps 1000 * 1.05 from landing at 1050.0000000000002
    # and ceiling past the intended $50 step.
    adjusted = Decimal(str(base)) * (Decimal("1") + Decimal(str(rate)))
    step = Decimal(str(increment))
    steps = (adjusted / step).to_integral_value(rounding=ROUND_CEILING)
    return float(steps * step)

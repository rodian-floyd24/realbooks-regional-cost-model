"""Service taxonomy: refine the broad accounting categories into finer types.

The historical categories ``repairs_maintenance`` (≈530 rows, almost all big-box
*material* purchases) and ``contractor_labor`` (≈165 rows, almost all
individual-contractor *labor*) are too coarse for geography — or anything — to be
informative. This module refines a transaction into a finer ``service_type`` plus
structured dimensions (``trade``, ``labor_or_material``, ``job_size``) using the
fields the data actually carries: category, subcategory, vendor, and amount.
(Free-text notes are redacted for privacy, so they are deliberately not used.)

Rules are deterministic and keyword-based; unknown inputs fall back to a documented
default rather than guessing. Dimensions the data does not yet carry — ``unit``,
``urgency``, ``room``/``system`` — have controlled vocabularies here so estimate
requests and future ingestion share one vocabulary. Only the two broad categories
are refined; every other category passes through unchanged.
"""
from __future__ import annotations

import pandas as pd

from realbooks_cost_model.estimation.contracts import SCOPES, URGENCIES

# Categories coarse enough to be worth splitting; others pass through unchanged.
BROAD_CATEGORIES = frozenset({"repairs_maintenance", "contractor_labor"})

TRADES = ("flooring", "roofing", "electrical", "plumbing", "hvac", "painting",
          "kitchen_bath", "landscaping", "appliance", "general")
LABOR_MATERIAL = ("labor", "material", "labor_and_material")
JOB_SIZES = ("small", "medium", "large")
UNITS = ("job", "each", "sqft", "linear_ft", "hour")

# Re-exported so requests and ingestion share one vocabulary (defined in contracts).
SCOPE_VALUES = SCOPES
URGENCY_VALUES = URGENCIES

# Trade keywords matched against subcategory then vendor (first hit wins, in order).
_TRADE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "flooring": ("floor", "tile", "carpet", "vinyl", "laminate", "hardwood", "floor_and_decor"),
    "roofing": ("roof", "shingle", "gutter"),
    "electrical": ("electric", "wiring", "outlet", "breaker", "panel"),
    "plumbing": ("plumb", "pipe", "faucet", "drain", "water_heater", "toilet", "sink"),
    "hvac": ("hvac", "air_condition", "furnace", "heat_pump", "thermostat", "duct"),
    "painting": ("paint", "sherwin"),
    "kitchen_bath": ("kitchen", "bath", "cabinet", "vanity", "countertop"),
    "landscaping": ("landscap", "lawn", "irrigation", "sod"),
    "appliance": ("appliance", "refrigerator", "washer", "dryer", "dishwasher", "oven", "stove"),
}

_MATERIAL_VENDOR_KEYWORDS = ("lowe", "home_depot", "homedepot", "ace_hardware", "ace hardware",
                             "floor_and_decor", "amazon", "sherwin", "ferguson", "harbor_freight",
                             "menards", "supply", "hardware")
_LABOR_VENDOR_KEYWORDS = ("construction", "contracting", "services", "service", "contractor",
                          "roofing", "plumbing", "electric", "drilling", "handyman", "llc")

# Job-size bands (USD). Tunable; documented so callers know what the buckets mean.
JOB_SIZE_SMALL_MAX = 250.0
JOB_SIZE_MEDIUM_MAX = 2000.0


def _text(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip().lower()


def classify_trade(subcategory=None, vendor=None) -> str:
    """Finer trade from subcategory (preferred) then vendor; ``general`` if unknown."""
    for source in (_text(subcategory), _text(vendor)):
        if not source:
            continue
        for trade, keywords in _TRADE_KEYWORDS.items():
            if any(kw in source for kw in keywords):
                return trade
    return "general"


def infer_labor_material(category=None, subcategory=None, vendor=None) -> str:
    """Labor vs material from vendor/subcategory, defaulting by broad category."""
    v, sub, cat = _text(vendor), _text(subcategory), _text(category)
    if any(kw in v for kw in _MATERIAL_VENDOR_KEYWORDS):
        return "material"
    if any(kw in v for kw in _LABOR_VENDOR_KEYWORDS):
        return "labor"
    if "material" in sub:
        return "material"
    if "labor" in sub or "contractor" in sub or "handyman" in sub:
        return "labor"
    if cat == "repairs_maintenance":
        return "material"
    if cat == "contractor_labor":
        return "labor"
    return "labor_and_material"


def classify_job_size(amount) -> str | None:
    """Bucket an amount into small/medium/large; None if missing/non-positive."""
    if amount is None or (isinstance(amount, float) and pd.isna(amount)):
        return None
    try:
        a = float(amount)
    except (TypeError, ValueError):
        return None
    if a <= 0:
        return None
    if a < JOB_SIZE_SMALL_MAX:
        return "small"
    if a < JOB_SIZE_MEDIUM_MAX:
        return "medium"
    return "large"


def refine_service(category, subcategory=None, vendor=None, amount=None) -> dict:
    """Refine one transaction into ``service_type`` + trade / labor-material / job size.

    For a broad category the ``service_type`` is ``"{trade}_{labor|material|mixed}"``
    (e.g. ``flooring_material``, ``general_labor``); every other category keeps its
    own name as the service type.
    """
    cat = _text(category)
    labor_material = infer_labor_material(category, subcategory, vendor)
    trade = classify_trade(subcategory, vendor) if cat in BROAD_CATEGORIES else "general"
    job_size = classify_job_size(amount)

    if cat in BROAD_CATEGORIES:
        short = {"labor": "labor", "material": "material", "labor_and_material": "mixed"}[labor_material]
        service_type = f"{trade}_{short}"
        refined = True
    else:
        service_type = cat or "unknown"
        refined = False

    return {
        "service_type": service_type,
        "trade": trade,
        "labor_or_material": labor_material,
        "job_size": job_size,
        "refined": refined,
    }


REFINED_COLUMNS = ("service_type", "trade", "labor_or_material", "job_size", "refined")


def refine_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Add taxonomy columns (``REFINED_COLUMNS``) to a canonical-schema frame.

    Reads ``category``/``subcategory``/``vendor``/``amount`` (canonical names);
    missing columns are treated as null. Existing columns are preserved.
    """
    out = df.copy()
    cols = {c: (out[c] if c in out.columns else None) for c in ("category", "subcategory", "vendor", "amount")}

    def _row(i) -> dict:
        return refine_service(
            _cell(cols["category"], i), _cell(cols["subcategory"], i),
            _cell(cols["vendor"], i), _cell(cols["amount"], i),
        )

    refined = [_row(i) for i in range(len(out))]
    for col in REFINED_COLUMNS:
        out[col] = [r[col] for r in refined]
    return out


def _cell(series, i):
    return None if series is None else series.iloc[i]

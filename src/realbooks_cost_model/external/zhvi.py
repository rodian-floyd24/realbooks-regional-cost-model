"""Time-aligned, capped Zillow ZHVI contextual covariate.

ZHVI is a market *price* proxy, not a construction-cost multiplier, so it is used
strictly as a capped contextual covariate -- never as a multiplier or target:

* Time-aligned: each transaction is matched to the ZHVI of its ZIP in its own
  month (as-of, backward), and divided by the statewide median ZHVI of that same
  month. Both numerator and denominator move together, so statewide appreciation
  is netted out and only the ZIP's *relative* standing remains.
* Capped: the relative index is winsorized to a documented band so luxury
  outliers (e.g. a barrier-island ZIP at ~18x the FL median) cannot dominate.
* Imputed-safe: ZIP/month with no ZHVI gets the neutral index 1.0 and a flag.
"""
from __future__ import annotations

import os

import pandas as pd

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
MONTHLY_PATH = os.path.join(_REPO_ROOT, "data", "external", "zillow_zhvi_fl_monthly.csv")

NEUTRAL_INDEX = 1.0
DEFAULT_CAP = (0.5, 2.5)  # relative-to-FL-median band kept as a covariate


def load_zhvi_monthly(path: str | os.PathLike[str] = MONTHLY_PATH) -> pd.DataFrame:
    """Load the long monthly FL ZHVI series [zip_code, month(datetime), zhvi]."""
    df = pd.read_csv(path, dtype={"zip_code": "string"})
    df["month"] = pd.to_datetime(df["month"] + "-01")
    return df.sort_values(["zip_code", "month"]).reset_index(drop=True)


def fl_median_by_month(monthly: pd.DataFrame) -> pd.DataFrame:
    """Statewide median ZHVI per month (the time-aligned denominator)."""
    med = monthly.groupby("month", as_index=False)["zhvi"].median()
    return med.rename(columns={"zhvi": "fl_median_zhvi"}).sort_values("month").reset_index(drop=True)


def attach_zhvi_covariate(
    df: pd.DataFrame,
    *,
    date_column: str = "project_date",
    zip_column: str = "zip_code",
    monthly: pd.DataFrame | None = None,
    cap: tuple[float, float] = DEFAULT_CAP,
) -> pd.DataFrame:
    """Add the capped, time-aligned ZHVI covariate columns to ``df``.

    Adds:
      * ``zhvi_index_raw``     -- time-aligned ZIP/FL-median ratio (uncapped, diagnostic)
      * ``zhvi_index``         -- the covariate: ``zhvi_index_raw`` clipped to ``cap``
      * ``zhvi_index_capped``  -- bool, raw value fell outside ``cap``
      * ``zhvi_index_imputed`` -- bool, no ZHVI for this ZIP/month (set to 1.0)
    """
    low, high = cap
    if not (low < NEUTRAL_INDEX < high):
        raise ValueError("cap must straddle the neutral index 1.0")

    out = df.reset_index(drop=True).copy()
    if monthly is None:
        monthly = load_zhvi_monthly()
    monthly = monthly.copy()
    monthly["zip_code"] = monthly["zip_code"].astype(str)  # plain object key for merge_asof
    medians = fl_median_by_month(monthly)

    zip5 = out[zip_column].astype("string").str.split(".").str[0].str.zfill(5)
    target_month = pd.to_datetime(out[date_column], errors="coerce").dt.to_period("M").dt.to_timestamp()

    left = pd.DataFrame({"_row": range(len(out)), "zip_code": zip5, "month": target_month})
    valid = left.dropna(subset=["zip_code", "month"]).copy()
    valid["zip_code"] = valid["zip_code"].astype(str)
    valid = valid.sort_values("month")

    # As-of (backward) match of ZIP ZHVI and statewide median to the txn month.
    zhvi_asof = pd.merge_asof(
        valid, monthly.sort_values("month"), on="month", by="zip_code", direction="backward"
    )
    med_asof = pd.merge_asof(
        valid[["_row", "month"]].sort_values("month"),
        medians.sort_values("month"),
        on="month",
        direction="backward",
    )
    matched = zhvi_asof.merge(med_asof[["_row", "fl_median_zhvi"]], on="_row", how="left")

    raw = pd.Series(pd.NA, index=range(len(out)), dtype="Float64")
    ratio = matched["zhvi"] / matched["fl_median_zhvi"]
    raw.loc[matched["_row"].to_numpy()] = ratio.to_numpy()

    imputed = raw.isna()
    raw_filled = raw.astype("float").where(~imputed, NEUTRAL_INDEX)
    capped_value = raw_filled.clip(lower=low, upper=high)

    out["zhvi_index_raw"] = raw_filled.to_numpy()
    out["zhvi_index"] = capped_value.to_numpy()
    out["zhvi_index_capped"] = ((raw_filled < low) | (raw_filled > high)).to_numpy()
    out["zhvi_index_imputed"] = imputed.to_numpy()
    return out


if __name__ == "__main__":
    m = load_zhvi_monthly()
    print(f"Loaded {len(m)} monthly rows, {m['zip_code'].nunique()} ZIPs, "
          f"{m['month'].min():%Y-%m}..{m['month'].max():%Y-%m}")

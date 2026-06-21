"""Collect Zillow ZHVI (Zillow Home Value Index) for all Florida ZIP codes.

Why this matters for the regional cost model
--------------------------------------------
The costtorenovate "by ZIP" workbook applies a single STATE-level multiplier to
every Florida ZIP (all FL ZIPs share 0.92), so it carries no intra-Florida
geographic signal. ZHVI gives a real, free, ZIP-level cost-of-market proxy that
varies widely within Florida and can serve as a regional feature / sanity check
for a true sub-state cost multiplier.

Output: data/external/zillow_zhvi_fl_by_zip.csv
Source: Zillow Research public data (free, attribution requested).

Schema notes
------------
`zhvi_index_vs_fl_median` re-expresses each ZIP's home value relative to the
Florida median ZIP value, intentionally paralleling the "multiplier" concept in
the costtorenovate workbook but at genuine ZIP granularity.
"""
from __future__ import annotations

import os
import urllib.request
from datetime import date, datetime

import pandas as pd

# Smoothed, seasonally-adjusted, single-family + condo, mid-tier (33rd-67th pct).
ZHVI_URL = (
    "https://files.zillowstatic.com/research/public_csvs/zhvi/"
    "Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"
)
SOURCE_NAME = "Zillow Research (ZHVI, ZIP, all homes, smoothed seasonally adjusted)"
SOURCE_URL = "https://www.zillow.com/research/data/"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(REPO_ROOT, "data", "external", "zillow_zhvi_fl_by_zip.csv")
MONTHLY_OUT_PATH = os.path.join(REPO_ROOT, "data", "external", "zillow_zhvi_fl_monthly.csv")
CACHE_PATH = os.path.join(REPO_ROOT, ".cache", "zillow_zhvi_zip_all.csv")

# Earliest month kept in the long monthly series (covers transaction history with
# room to spare while keeping the file small enough to track conveniently).
MONTHLY_SINCE = "2015-01"


def _load_raw() -> pd.DataFrame:
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    if not os.path.exists(CACHE_PATH):
        req = urllib.request.Request(ZHVI_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req) as resp, open(CACHE_PATH, "wb") as fh:
            fh.write(resp.read())
    return pd.read_csv(CACHE_PATH, dtype={"RegionName": str})


def main() -> None:
    df = _load_raw()
    fl = df[df["State"] == "FL"].copy()

    month_cols = [c for c in df.columns if c[:4].isdigit() and c.count("-") == 2]
    latest = month_cols[-1]
    ref36 = month_cols[-37] if len(month_cols) > 37 else month_cols[0]

    fl_median_latest = fl[latest].median()

    out = pd.DataFrame(
        {
            "state": fl["State"],
            "zip_code": fl["RegionName"],
            "city": fl["City"],
            "metro": fl["Metro"],
            "county_name": fl["CountyName"],
            "zhvi_latest_value": fl[latest].round(0),
            "zhvi_latest_month": latest,
            "zhvi_ref_value": fl[ref36].round(0),
            "zhvi_ref_month": ref36,
            "zhvi_3yr_pct_change": ((fl[latest] - fl[ref36]) / fl[ref36]).round(4),
            "zhvi_index_vs_fl_median": (fl[latest] / fl_median_latest).round(4),
            "source_name": SOURCE_NAME,
            "source_url": SOURCE_URL,
            "collection_date": date.today().isoformat(),
            "notes": (
                "ZIP-level Zillow Home Value Index; index_vs_fl_median = this ZIP / "
                "FL median ZIP, a real sub-state cost-of-market proxy. Not an "
                "observed RealBooks renovation transaction."
            ),
        }
    )
    out = out.sort_values(["metro", "zip_code"]).reset_index(drop=True)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    out.to_csv(OUT_PATH, index=False)

    # Long monthly series for time-aligned features: zip_code, month, zhvi.
    kept = [c for c in month_cols if c >= f"{MONTHLY_SINCE}-01"]
    monthly = fl.melt(
        id_vars=["RegionName"], value_vars=kept, var_name="month", value_name="zhvi"
    ).rename(columns={"RegionName": "zip_code"})
    monthly = monthly.dropna(subset=["zhvi"])
    monthly["month"] = monthly["month"].str.slice(0, 7)  # YYYY-MM
    monthly["zhvi"] = monthly["zhvi"].round(0)
    monthly = monthly.sort_values(["zip_code", "month"]).reset_index(drop=True)
    monthly.to_csv(MONTHLY_OUT_PATH, index=False)

    print(f"Wrote {len(out)} FL ZIP rows -> {OUT_PATH}")
    print(f"Wrote {len(monthly)} monthly rows (since {MONTHLY_SINCE}) -> {MONTHLY_OUT_PATH}")
    print(f"Latest month: {latest} | FL median ZHVI: ${fl_median_latest:,.0f}")
    print(f"Index range: {out.zhvi_index_vs_fl_median.min():.2f}x - "
          f"{out.zhvi_index_vs_fl_median.max():.2f}x")


if __name__ == "__main__":
    main()

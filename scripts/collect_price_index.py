"""Collect the BLS CPI-U monthly series as a temporal-deflator reference.

Writes ``data/reference/price_index_monthly.csv`` (period + index value + full
provenance). Uses the BLS public API v2 — keyless works for short ranges; set
``BLS_API_KEY`` in a local ``.env`` for higher limits and longer histories.

This index is a **deflator only**: it normalizes nominal amounts to constant
dollars (see ``realbooks_cost_model.temporal``). It is never training truth and
never a geographic feature, and it is recorded as such in the approval manifest.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(REPO, "data", "reference", "price_index_monthly.csv")

# CPI-U, U.S. city average, all items, NOT seasonally adjusted.
SERIES_ID = "CUUR0000SA0"
SOURCE_NAME = "BLS CPI-U"
SOURCE_URL = "https://www.bls.gov/cpi/"
START_YEAR, END_YEAR = 2021, 2023   # covers the canonical dataset's 2022-2023 span


def fetch(series_id: str, start: int, end: int, api_key: str | None = None) -> list[dict]:
    params = {"startyear": str(start), "endyear": str(end)}
    if api_key:
        params["registrationkey"] = api_key
    url = f"https://api.bls.gov/publicAPI/v2/timeseries/data/{series_id}?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "realbooks-cost-model"})
    data = json.load(urllib.request.urlopen(req, timeout=30))
    if data.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS API: {data.get('status')}: {'; '.join(data.get('message', []))}")
    return data["Results"]["series"][0]["data"]


def main() -> None:
    obs = fetch(SERIES_ID, START_YEAR, END_YEAR, os.environ.get("BLS_API_KEY"))
    rows = []
    for d in obs:
        period = d["period"]
        if not period.startswith("M") or period == "M13":   # skip the annual average
            continue
        if d["value"] in ("", "-"):                          # skip unreleased/suppressed
            continue
        rows.append({
            "period": f"{d['year']}-{int(period[1:]):02d}",
            "index_value": float(d["value"]),
            "source_name": SOURCE_NAME,
            "source_series_id": SERIES_ID,
            "source_url": SOURCE_URL,
            "units": "index_1982_84_eq_100",
            "seasonal_adjustment": "not_seasonally_adjusted",
            "collection_method": "bls_public_api_v2",
        })
    df = pd.DataFrame(rows).sort_values("period").reset_index(drop=True)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    df.to_csv(OUT_PATH, index=False)
    print(f"Wrote {len(df)} months ({df['period'].min()}..{df['period'].max()}) -> {OUT_PATH}")


if __name__ == "__main__":
    main()

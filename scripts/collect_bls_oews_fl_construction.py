"""Collect BLS OEWS construction-trade wages for the major Florida metros.

Why this matters for the regional cost model
--------------------------------------------
Renovation/rehab cost is driven heavily by local labor cost. BLS OEWS publishes
mean/median wages for individual construction trades at the metropolitan-area
level, free, via the official API. This gives a defensible, sub-state labor-cost
driver that varies within Florida (Miami vs. Jacksonville vs. Tampa vs. Orlando),
which the state-flat costtorenovate multiplier cannot capture.

Output: data/external/bls_oews_fl_construction_wages_by_metro.csv
Source: BLS Occupational Employment and Wage Statistics (OEWS), latest release.

API access
----------
Set ``BLS_API_KEY`` to use the registered v2 endpoint (500 queries/day, 50
series/query); otherwise the script falls back to the unregistered v1 endpoint
(25 queries/day, 25 series/query). Every successfully fetched series value is
cached to ``.cache/bls_oews_series_cache.json``, so the collector is RESUMABLE:
if the daily quota is exhausted mid-run, re-running later fetches only the
still-missing series and re-assembles the output from cache.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import date

import pandas as pd

SOURCE_NAME = "BLS Occupational Employment and Wage Statistics (OEWS)"
SOURCE_URL = "https://www.bls.gov/oes/"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(
    REPO_ROOT, "data", "external", "bls_oews_fl_construction_wages_by_metro.csv"
)
CACHE_PATH = os.path.join(REPO_ROOT, ".cache", "bls_oews_series_cache.json")

# Metropolitan Statistical Areas (OEWS 7-digit area codes). The metro name
# strings match Zillow's `Metro` column so the two sources share a zip->metro key.
METROS = {
    "0033100": "Miami-Fort Lauderdale-Pompano Beach, FL",
    "0045300": "Tampa-St. Petersburg-Clearwater, FL",
    "0036740": "Orlando-Kissimmee-Sanford, FL",
    "0027260": "Jacksonville, FL",
    # Southwest Florida markets covering the K5 / Sarasota-Venice-Bradenton data.
    "0035840": "North Port-Sarasota-Bradenton, FL",
    "0039460": "Punta Gorda, FL",  # Charlotte County, FL (Port Charlotte / Punta Gorda)
}

# SOC 2018 codes (6-digit, no dash) most relevant to residential rehab.
OCCUPATIONS = {
    "470000": "Construction & Extraction Occupations (all)",
    "471011": "First-Line Supervisors of Construction Trades",
    "472031": "Carpenters",
    "472044": "Tile and Stone Setters",
    "472061": "Construction Laborers",
    "472081": "Drywall and Ceiling Tile Installers",
    "472111": "Electricians",
    "472141": "Painters, Construction and Maintenance",
    "472152": "Plumbers, Pipefitters, and Steamfitters",
    "472181": "Roofers",
    "499021": "Heating, AC & Refrigeration Mechanics (HVAC)",
}

# OEWS datatype codes -> friendly column names.
DATATYPES = {
    "01": "employment",
    "03": "hourly_mean_wage",
    "04": "annual_mean_wage",
    "08": "hourly_median_wage",
    "13": "annual_median_wage",
}


def _series_id(area: str, soc: str, dt: str) -> str:
    return f"OEUM{area}000000{soc}{dt}"


def _fetch(series_ids: list[str]) -> dict:
    api_key = os.environ.get("BLS_API_KEY")
    base = "https://api.bls.gov/publicAPI/{}/timeseries/data/".format("v2" if api_key else "v1")
    body: dict = {"seriesid": series_ids}
    if api_key:
        body["registrationkey"] = api_key
    req = urllib.request.Request(
        base, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


def _load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH) as fh:
            return json.load(fh)
    return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w") as fh:
        json.dump(cache, fh, indent=0, sort_keys=True)


def main() -> None:
    all_series = [
        (area, soc, dt, _series_id(area, soc, dt))
        for area in METROS
        for soc in OCCUPATIONS
        for dt in DATATYPES
    ]
    sid_to_key = {sid: (area, soc, dt) for area, soc, dt, sid in all_series}

    # Resumable cache: seriesID -> {"year","value"}; "" value means confirmed-empty.
    cache = _load_cache()
    batch_size = 50 if os.environ.get("BLS_API_KEY") else 25
    todo = [sid for *_, sid in all_series if sid not in cache]
    if todo:
        print(f"Fetching {len(todo)} uncached series in batches of {batch_size}...")
    quota_hit = False
    for i in range(0, len(todo), batch_size):
        batch = todo[i : i + batch_size]
        try:
            resp = _fetch(batch)
        except Exception as exc:  # network error -> stop, keep what we have
            print(f"WARNING: fetch failed ({exc}); assembling from cache so far.")
            break
        status = resp.get("status")
        if status != "REQUEST_SUCCEEDED":
            print(f"WARNING: BLS API stopped early: {resp.get('message')}")
            quota_hit = True
            break
        for s in resp["Results"]["series"]:
            if s["data"]:
                cache[s["seriesID"]] = {"year": s["data"][0]["year"], "value": s["data"][0]["value"]}
            else:
                cache[s["seriesID"]] = {"year": None, "value": ""}  # confirmed empty/suppressed
        _save_cache(cache)
        time.sleep(0.4)  # be polite to the public endpoint

    # Assemble (area, soc) records from cache.
    records: dict[tuple[str, str], dict] = {}
    for area, soc, dt, sid in all_series:
        entry = cache.get(sid)
        if not entry or entry.get("value") in (None, ""):
            continue
        rec = records.setdefault((area, soc), {"year": entry["year"]})
        rec[DATATYPES[dt]] = float(str(entry["value"]).replace(",", ""))

    rows = []
    for (area, soc), rec in records.items():
        rows.append(
            {
                "state": "FL",
                "metro_area_code": area,
                "metro": METROS[area],
                "soc_code": f"{soc[:2]}-{soc[2:]}",
                "occupation": OCCUPATIONS[soc],
                "reference_year": rec.get("year"),
                "employment": rec.get("employment"),
                "hourly_mean_wage": rec.get("hourly_mean_wage"),
                "annual_mean_wage": rec.get("annual_mean_wage"),
                "hourly_median_wage": rec.get("hourly_median_wage"),
                "annual_median_wage": rec.get("annual_median_wage"),
            }
        )
    df = pd.DataFrame(rows)

    # NOTE: intentionally no single "universal" wage multiplier here. A
    # category-specific labor index is built downstream by mapping each service
    # category to its relevant occupation(s) -- see
    # realbooks_cost_model.external.labor_index.build_category_labor_index.
    df["source_name"] = SOURCE_NAME
    df["source_url"] = SOURCE_URL
    df["collection_date"] = date.today().isoformat()
    df["notes"] = (
        "Metro-level OEWS wages for construction trades. A category-specific labor "
        "index is derived downstream via the service-category -> occupation crosswalk. "
        "Not an observed RealBooks transaction."
    )

    df = df.sort_values(["soc_code", "metro"]).reset_index(drop=True)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    metros_present = sorted(df["metro"].unique())
    print(f"Wrote {len(df)} metro x occupation rows -> {OUT_PATH}")
    print(f"Metros present ({len(metros_present)}): {metros_present}")
    print(f"Reference year: {df.reference_year.dropna().unique().tolist()}")
    missing_metros = [m for m in METROS.values() if m not in set(df["metro"])]
    if missing_metros:
        print(f"INCOMPLETE: no data yet for {missing_metros}.")
    if quota_hit:
        print("BLS daily quota reached. Re-run later (or set BLS_API_KEY) to fetch the rest; "
              "the cache makes this resumable.")


if __name__ == "__main__":
    main()

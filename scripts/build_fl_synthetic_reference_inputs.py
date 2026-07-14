"""Build the tracked reference inputs for the Florida synthetic generator (v3).

Distills the gitignored multi-metro pull lanes into two SMALL, PUBLIC,
aggregate-only reference CSVs (data/reference/ is tracked by design):

- oews_fl_metro_wage_index.csv   — 50 metro x trade wage cells (BLS OEWS,
  Sarasota-referenced relative index). Public federal statistics.
- fl_metro_permit_scope_mix.csv  — qualifying-permit scope FREQUENCIES per
  metro (composition only). The 2026-07-11 cross-metro diagnostic showed
  permit valuation LEVELS are unusable across jurisdictions; scope mix is a
  weaker, composition-grade signal and is consumed only to weight synthetic
  scenario row counts — never to set amounts.

Re-run after a fresh pull:
    python scripts/pull_florida_multi_metro_sources.py --sources oews,permits,miami,stpete
    python scripts/build_fl_synthetic_reference_inputs.py
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from realbooks_cost_model.external.florida_multi_metro.build_support_report import (
    LABOR_INTENSIVE_REHAB_SCOPES,
)

REPO = Path(__file__).resolve().parents[1]
LANE = REPO / "data/external/florida_multi_metro"
OEWS_OUT = REPO / "data/reference/oews_fl_metro_wage_index.csv"
MIX_OUT = REPO / "data/reference/fl_metro_permit_scope_mix.csv"
PERMIT_SOURCES = ("orlando_permits", "miami_permits", "st_petersburg_permits")


def build_wage_index() -> pd.DataFrame:
    oews = pd.read_csv(LANE / "normalized_bls_oews.csv")
    out = oews[[
        "metro", "occupation_code", "occupation_title",
        "median_hourly_wage", "mean_hourly_wage", "relative_labor_cost_index",
    ]].copy()
    out["reference_metro"] = "North Port-Sarasota-Bradenton, FL"
    out["source_name"] = "BLS OEWS Construction Trade Wages (public aggregate)"
    out["source_url"] = "https://www.bls.gov/oes/"
    out["vintage"] = "2025 annual estimates, pulled 2026-07-10"
    out["built_on"] = date.today().isoformat()
    return out.sort_values(["metro", "occupation_code"]).reset_index(drop=True)


def build_scope_mix() -> pd.DataFrame:
    frames = []
    for source in PERMIT_SOURCES:
        path = LANE / f"normalized_{source}.csv"
        if path.is_file():
            frames.append(pd.read_csv(path))
    permits = pd.concat(frames, ignore_index=True)
    residential = permits["residential_flag"].astype(str).str.lower().isin({"true", "1"})
    valuation = pd.to_numeric(permits["declared_valuation"], errors="coerce")
    qualifying = permits[
        residential & (valuation > 0)
        & permits["normalized_scope_category"].isin(LABOR_INTENSIVE_REHAB_SCOPES)
    ]

    rows = []
    for metro, group in qualifying.groupby("metro"):
        counts = group["normalized_scope_category"].value_counts()
        total = int(counts.sum())
        for scope, count in counts.items():
            rows.append({
                "metro": metro,
                "scope": scope,
                "qualifying_count": int(count),
                "share_within_metro": round(float(count) / total, 4),
                "role": "composition_only_never_amounts",
                "source_ids": ";".join(sorted(group["source_id"].astype(str).unique())),
                "window_note": (
                    "st_petersburg is ~89% 2019-2021 by issue year; "
                    "orlando/miami are current windows"
                ),
                "built_on": date.today().isoformat(),
            })
    return pd.DataFrame(rows).sort_values(["metro", "scope"]).reset_index(drop=True)


def main() -> int:
    wage = build_wage_index()
    wage.to_csv(OEWS_OUT, index=False)
    print(f"wrote {OEWS_OUT} ({len(wage)} cells)")
    mix = build_scope_mix()
    mix.to_csv(MIX_OUT, index=False)
    print(f"wrote {MIX_OUT} ({len(mix)} metro-scope shares)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

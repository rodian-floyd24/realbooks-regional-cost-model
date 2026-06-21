"""Category-specific labor-cost index from BLS OEWS metro wages.

Rather than one universal wage multiplier applied to every project, each service
category is mapped to the OEWS occupation(s) that actually perform that work
(``data/reference/service_category_occupation_crosswalk.csv``). The labor index
for a (category, metro) pair is that category's occupation wage in the metro
divided by the mean across metros, so it is centered at ~1.0 and expresses
*relative* local labor cost for that specific trade.

ZIP -> metro mapping reuses the free Zillow ``Metro`` column so OEWS and ZHVI
share one geography key.
"""
from __future__ import annotations

import os

import pandas as pd

from realbooks_cost_model.external.cost_to_renovate import load_category_occupation_crosswalk

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
OEWS_PATH = os.path.join(
    _REPO_ROOT, "data", "external", "bls_oews_fl_construction_wages_by_metro.csv"
)
ZHVI_PATH = os.path.join(_REPO_ROOT, "data", "external", "zillow_zhvi_fl_by_zip.csv")
LABOR_INDEX_OUT = os.path.join(
    _REPO_ROOT, "data", "processed", "oews_category_labor_index_by_metro.csv"
)

NEUTRAL_INDEX = 1.0  # used when a (category, metro) wage is unavailable


def load_zip_to_metro(path: str | os.PathLike[str] = ZHVI_PATH) -> dict[str, str]:
    """Map 5-digit ZIP -> metro name (Zillow ``Metro``), shared with OEWS metros."""
    z = pd.read_csv(path, dtype={"zip_code": "string"})
    z = z.dropna(subset=["zip_code", "metro"])
    return dict(zip(z["zip_code"].astype(str), z["metro"].astype(str)))


def build_category_labor_index(
    oews: pd.DataFrame | None = None,
    crosswalk: pd.DataFrame | None = None,
    *,
    wage_column: str = "annual_mean_wage",
) -> pd.DataFrame:
    """Return [item_category, metro, labor_wage, labor_index] (index centered ~1.0).

    Composite categories (multiple crosswalk rows) use the weighted mean of their
    occupations' wages. Metros missing an occupation wage are simply absent for
    that category (the feature step imputes a neutral index downstream).
    """
    if oews is None:
        oews = pd.read_csv(OEWS_PATH)
    if crosswalk is None:
        crosswalk = load_category_occupation_crosswalk()

    wages = oews[["soc_code", "metro", wage_column]].dropna(subset=[wage_column]).copy()
    wages["soc_code"] = wages["soc_code"].astype(str)
    cw = crosswalk.copy()
    cw["soc_code"] = cw["soc_code"].astype(str)

    merged = cw.merge(wages, on="soc_code", how="inner")
    if merged.empty:
        return pd.DataFrame(columns=["item_category", "metro", "labor_wage", "labor_index"])

    # Weighted mean wage per (category, metro) across its mapped occupations.
    def _weighted(group: pd.DataFrame) -> float:
        w = group["weight"].astype(float)
        return float((group[wage_column] * w).sum() / w.sum())

    per = (
        merged.groupby(["item_category", "metro"], as_index=False)
        .apply(lambda g: pd.Series({"labor_wage": _weighted(g)}), include_groups=False)
        .reset_index(drop=True)
    )
    # Index = metro wage / mean across metros for that category.
    per["labor_index"] = per.groupby("item_category")["labor_wage"].transform(
        lambda s: s / s.mean()
    ).round(4)
    return per.sort_values(["item_category", "metro"]).reset_index(drop=True)


def attach_labor_index(
    df: pd.DataFrame,
    *,
    zip_column: str = "zip_code",
    category_column: str = "item_category",
    index_table: pd.DataFrame | None = None,
    zip_to_metro: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Add ``bls_labor_index`` (+ ``bls_labor_index_imputed`` flag) to ``df``.

    The index is a contextual covariate: rows whose (category, metro) wage is
    unavailable receive the neutral index 1.0 and are flagged, so a missing
    metro never silently injects signal.
    """
    out = df.copy()
    if index_table is None:
        index_table = build_category_labor_index()
    if zip_to_metro is None:
        zip_to_metro = load_zip_to_metro()

    zip5 = out[zip_column].astype("string").str.split(".").str[0].str.zfill(5)
    metro = zip5.map(zip_to_metro)

    lookup = {
        (row.item_category, row.metro): row.labor_index
        for row in index_table.itertuples(index=False)
    }
    raw = [
        lookup.get((cat, mtr)) if pd.notna(mtr) else None
        for cat, mtr in zip(out[category_column], metro)
    ]
    out["bls_labor_index"] = [NEUTRAL_INDEX if v is None else float(v) for v in raw]
    out["bls_labor_index_imputed"] = [v is None for v in raw]
    return out


def export_labor_index(path: str | os.PathLike[str] = LABOR_INDEX_OUT) -> pd.DataFrame:
    """Build and persist the (category, metro) labor index for inspection."""
    table = build_category_labor_index()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    table.to_csv(path, index=False)
    return table


if __name__ == "__main__":
    t = export_labor_index()
    print(f"Wrote {len(t)} (category, metro) labor-index rows -> {LABOR_INDEX_OUT}")
    print(t.to_string(index=False))

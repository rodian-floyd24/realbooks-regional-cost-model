"""Join the property geo crosswalk into the expense transactions.

Populates zip_code / county / metro_area (and geo provenance) on
``data/processed/k5_expense_reports_transactions.csv`` from
``data/reference/property_geo_crosswalk.csv``. Idempotent: rows for unresolved
properties keep null geography (state-only) and are flagged. Run order:
``parse_expense_reports.py`` -> ``build_property_geo_crosswalk.py`` -> this.
"""
from __future__ import annotations

import os

import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPENSE_PATH = os.path.join(REPO_ROOT, "data", "processed", "k5_expense_reports_transactions.csv")
CROSSWALK_PATH = os.path.join(REPO_ROOT, "data", "reference", "property_geo_crosswalk.csv")
ZILLOW_PATH = os.path.join(REPO_ROOT, "data", "external", "zillow_zhvi_fl_by_zip.csv")


def _zip_to_metro() -> dict[str, str]:
    z = pd.read_csv(ZILLOW_PATH, dtype={"zip_code": "string"}).dropna(subset=["zip_code", "metro"])
    return dict(zip(z["zip_code"].astype(str), z["metro"].astype(str)))


def main() -> None:
    exp = pd.read_csv(EXPENSE_PATH, dtype={"zip_code": "string", "property_id": "string"})
    cw = pd.read_csv(CROSSWALK_PATH, dtype={"zip_code": "string", "property_id": "string"})
    z2m = _zip_to_metro()

    cw_map = cw.set_index("property_id")
    exp["zip_code"] = exp["property_id"].map(cw_map["zip_code"])
    exp["county"] = exp["property_id"].map(cw_map["county"])
    exp["metro_area"] = exp["zip_code"].map(lambda z: z2m.get(str(z)) if pd.notna(z) else None)
    exp["geo_confidence"] = exp["property_id"].map(cw_map["geo_confidence"])
    exp["geo_resolution_method"] = exp["property_id"].map(cw_map["resolution_method"])
    exp["geo_basis"] = exp["zip_code"].apply(
        lambda z: "k5_property_crosswalk" if pd.notna(z) else "inferred_fl_k5_investor"
    )

    exp.to_csv(EXPENSE_PATH, index=False)
    resolved = exp["zip_code"].notna().sum()
    print(f"Enriched {len(exp)} transactions -> {EXPENSE_PATH}")
    print(f"Rows with ZIP: {resolved}/{len(exp)} | properties resolved: "
          f"{exp.loc[exp['zip_code'].notna(),'property_id'].nunique()}/{exp['property_id'].nunique()}")
    print(exp.groupby("geo_confidence", dropna=False)["amount"].agg(["count", "sum"]).round(2).to_string())


if __name__ == "__main__":
    main()

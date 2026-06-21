"""Build a property -> ZIP/county crosswalk for the K5 expense-report properties.

The expense-report PDFs print only a property nickname, not an address. Rather
than geocode nicknames by guesswork, we resolve each nickname against the repo's
*authoritative* K5 transaction geo (``k5_2023_historical_transactions_cleaned.csv``
already carries verified property_id -> zip/county/city), since the expense
reports and the K5 transactions are the same entity (Aaron Weikle / K5).

Matching decisions are curated here with an explicit confidence and method:
* ``high``   -- nickname's house number + street match a K5 property exactly.
* ``medium`` -- nickname's distinctive street name maps to a single K5 property.
* ``none``   -- ambiguous (several candidate properties); left NULL, never guessed.

Output: data/reference/property_geo_crosswalk.csv  (version-controlled)
"""
from __future__ import annotations

import os
import re

import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K5_PATH = os.path.join(REPO_ROOT, "data", "processed", "k5_2023_historical_transactions_cleaned.csv")
EXPENSE_PATH = os.path.join(REPO_ROOT, "data", "processed", "k5_expense_reports_transactions.csv")
OUT_PATH = os.path.join(REPO_ROOT, "data", "reference", "property_geo_crosswalk.csv")

# expense property_id -> (matched K5 property_id | None, confidence, method, note)
MATCHES: dict[str, tuple[str | None, str, str, str]] = {
    "1103_69thave": ("prop_1103_69th_ave", "high", "k5_exact_address", "house # + street match"),
    "400_maraviya": ("prop_400_maraviya_blvd", "high", "k5_exact_address", "house # + street match"),
    "20_laurel": ("prop_20_laurel_rd", "high", "k5_exact_address", "house # + street match"),
    "1327_piedmont": ("prop_1327_piedmont_rd", "high", "k5_exact_address", "house # + street match"),
    "4480_sr776": ("prop_4480_englewood_rd", "high", "k5_exact_address", "FL SR-776 is Englewood Rd; #4480 exact"),
    "palm_creek": ("prop_455_palm_creek_pl", "medium", "k5_unique_street_name", "sole Palm Creek property"),
    "kenwood": ("prop_113_kenwood_ave", "medium", "k5_unique_street_name", "sole Kenwood property"),
    "shamrock": ("prop_3681_shamrock_dr", "medium", "k5_unique_street_name", "sole Shamrock property"),
    "odessa": ("prop_3124_odessa_rd", "medium", "k5_unique_street_name", "Odessa RD in Venice, not Odessa FL town"),
    "charlotte": ("prop_2132_lee_ln", "medium", "k5_sole_charlotte_county_property", "only Charlotte County property"),
    "englewood": ("prop_4480_englewood_rd", "high", "k5_amount_fingerprint",
                  "3/3 exact amount match incl. $5,500 Aqua-Pro well; same physical property as the 4480_sr776 report"),
    "sarasota": (None, "none", "unresolved_ambiguous", "items do not fingerprint to any K5 property (likely outside 2023 window)"),
}


def _norm(s: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^0-9a-z]+", "_", str(s).strip().lower())).strip("_")


def main() -> None:
    k5 = pd.read_csv(K5_PATH, dtype={"zip_code": "string"})
    geo = (
        k5[["property_id", "zip_code", "county", "city"]]
        .dropna(subset=["property_id"])
        .drop_duplicates("property_id")
        .set_index("property_id")
    )
    exp = pd.read_csv(EXPENSE_PATH)
    names = exp.drop_duplicates("property_id").set_index("property_id")["property_name"].to_dict()

    expense_props = sorted(exp["property_id"].unique())
    missing = set(expense_props) - set(MATCHES)
    if missing:
        raise ValueError(f"MATCHES is missing expense property_ids: {sorted(missing)}")

    rows = []
    for pid in expense_props:
        k5_id, conf, method, note = MATCHES[pid]
        if k5_id is not None and k5_id in geo.index:
            g = geo.loc[k5_id]
            zip_code, county, city = str(g["zip_code"]), g["county"], g["city"]
        else:
            zip_code, county, city = None, None, None
            if conf != "none":  # a claimed match that isn't actually in K5 is a bug
                raise ValueError(f"{pid}: matched {k5_id} not found in K5 geo")
        rows.append({
            "property_id": pid,
            "property_name": names.get(pid),
            "matched_k5_property_id": k5_id,
            "zip_code": zip_code,
            "county": county,
            "city": city,
            "state": "FL",
            "geo_confidence": conf,
            "resolution_method": method,
            "notes": note,
            "source_name": "k5_historical_geo",
        })

    df = pd.DataFrame(rows)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    resolved = df["zip_code"].notna().sum()
    print(f"Wrote {len(df)} property rows ({resolved} resolved, {len(df) - resolved} unresolved) -> {OUT_PATH}")
    print(df[["property_id", "zip_code", "county", "geo_confidence", "resolution_method"]].to_string(index=False))


if __name__ == "__main__":
    main()

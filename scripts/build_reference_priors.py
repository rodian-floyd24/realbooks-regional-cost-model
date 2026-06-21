"""Build curated Cost To Renovate reference priors for data/reference/.

The source workbook (``cost_to_renovate_by_zip.xlsx``) advertises 119,500
"ZIP-level" rows, but those are a Cartesian product of 239 national project
priors and a single STATE-level multiplier (every ZIP in a state shares the same
factor). The expanded grid carries no sub-state signal, so we deliberately store
ONLY the two pieces of real information:

* ``cost_to_renovate_national_priors.csv``  -> 239 national project priors
* ``cost_to_renovate_state_multipliers.csv`` -> 50 state-level multipliers

Both are tagged as benchmark-only priors (never training truth, never geographic
validation evidence). The expanded ZIP grid is intentionally NOT persisted; see
``realbooks_cost_model.external.cost_to_renovate`` for the guards that keep it
out of training, support counts, resolver geography, and evaluation.

A small ``service_category_occupation_crosswalk.csv`` is also written here so the
BLS OEWS labor index is mapped per service category rather than as one universal
wage multiplier.
"""
from __future__ import annotations

import os

import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_WORKBOOK = os.path.join(REPO_ROOT, "data", "raw", "cost_to_renovate_by_zip.xlsx")
REFERENCE_DIR = os.path.join(REPO_ROOT, "data", "reference")

SOURCE_NAME = "Cost To Renovate"
SOURCE_URL = "https://www.costtorenovate.com/cost-by-zip/"
COLLECTION_DATE = "2026-06-14"  # "Date pulled" recorded in the workbook methodology sheet

EXPECTED_PROJECTS = 239
EXPECTED_STATES = 50

# Service-category -> OEWS occupation crosswalk. One representative trade per
# modeling category (weights allow composites later). SOC 2018 codes.
CATEGORY_OCCUPATIONS = [
    ("hvac_replacement", "49-9021", "Heating, AC & Refrigeration Mechanics", 1.0,
     "HVAC replacement is performed by HVAC mechanics/installers."),
    ("plumbing_repair", "47-2152", "Plumbers, Pipefitters, and Steamfitters", 1.0,
     "Plumbing repair labor maps to plumbers/pipefitters."),
    ("drywall_install", "47-2081", "Drywall and Ceiling Tile Installers", 1.0,
     "Drywall installation maps directly to drywall installers."),
    ("painting", "47-2141", "Painters, Construction and Maintenance", 1.0,
     "Interior/exterior painting maps to construction painters."),
    ("flooring_install", "47-2044", "Tile and Stone Setters", 1.0,
     "Tile/stone setters are the representative flooring trade for FL rehabs."),
    # Reusable extensions for other Cost To Renovate categories (not in the
    # current modeling dataset but supported by the same builder).
    ("electrical", "47-2111", "Electricians", 1.0,
     "Electrical work maps to electricians."),
    ("roofing", "47-2181", "Roofers", 1.0,
     "Roofing maps to roofers."),
    ("carpentry", "47-2031", "Carpenters", 1.0,
     "General carpentry maps to carpenters."),
    ("general_labor", "47-2061", "Construction Laborers", 1.0,
     "Generic/site labor maps to construction laborers."),
]


def _assert_no_zip_column(df: pd.DataFrame, name: str) -> None:
    zip_like = [c for c in df.columns if "zip" in c.lower()]
    if zip_like:
        raise ValueError(f"{name} must not contain a ZIP column; found {zip_like}")


def build_national_priors(workbook: str) -> pd.DataFrame:
    raw = pd.read_excel(workbook, sheet_name="National Averages")
    df = raw.rename(
        columns={
            "Category": "category",
            "Renovation Name": "renovation_name",
            "National Average ($)": "national_average_usd",
        }
    )[["category", "renovation_name", "national_average_usd"]].copy()
    df = df.dropna(subset=["renovation_name"]).reset_index(drop=True)

    if len(df) != EXPECTED_PROJECTS:
        raise ValueError(f"Expected {EXPECTED_PROJECTS} projects, got {len(df)}")

    df["geography_precision"] = "national"
    df["cost_role"] = "benchmark_prior"
    df["evidence_type"] = "consumer_cost_guide"
    df["observed_or_benchmark"] = "benchmark"
    df["eligible_for_training_truth"] = False
    df["eligible_for_geo_validation"] = False
    df["source_name"] = SOURCE_NAME
    df["source_url"] = SOURCE_URL
    df["collection_date"] = COLLECTION_DATE
    _assert_no_zip_column(df, "national priors")
    return df


def build_state_multipliers(workbook: str) -> pd.DataFrame:
    raw = pd.read_excel(workbook, sheet_name="ZIP Multipliers")
    # Collapse the 500-row ZIP grid to one row per state. The workbook applies a
    # single multiplier per state, so every ZIP in a state must agree.
    per_state = raw.groupby("State")["Multiplier"].nunique()
    inconsistent = per_state[per_state > 1]
    if not inconsistent.empty:
        raise ValueError(f"Multiplier is not state-uniform for: {list(inconsistent.index)}")

    df = (
        raw.groupby("State", as_index=False)
        .agg(multiplier=("Multiplier", "first"))
        .rename(columns={"State": "state"})
    )
    df["delta_pct"] = (df["multiplier"] - 1.0).round(4)
    df = df.sort_values("state").reset_index(drop=True)

    if len(df) != EXPECTED_STATES:
        raise ValueError(f"Expected {EXPECTED_STATES} states, got {len(df)}")

    # Every state multiplier is a single unvalidated factor scraped from the
    # site's bundled JS -> provisional until corroborated by observed data.
    df["geography_precision"] = "state"
    df["classification"] = "provisional"
    df["is_provisional"] = True
    df["cost_role"] = "regional_adjustment_prior"
    df["observed_or_benchmark"] = "benchmark"
    df["eligible_for_training_truth"] = False
    df["eligible_for_geo_validation"] = False
    df["source_name"] = SOURCE_NAME
    df["source_url"] = SOURCE_URL
    df["collection_date"] = COLLECTION_DATE
    df["notes"] = "Single state-level factor applied uniformly to all ZIPs; not sub-state validated."
    _assert_no_zip_column(df, "state multipliers")
    return df


def build_category_crosswalk() -> pd.DataFrame:
    df = pd.DataFrame(
        CATEGORY_OCCUPATIONS,
        columns=["item_category", "soc_code", "occupation_title", "weight", "rationale"],
    )
    df["source_name"] = "BLS OEWS occupation crosswalk (manual)"
    return df


def main() -> None:
    workbook = os.environ.get("COST_TO_RENOVATE_WORKBOOK", DEFAULT_WORKBOOK)
    if not os.path.exists(workbook):
        raise FileNotFoundError(
            f"Source workbook not found: {workbook}. Set COST_TO_RENOVATE_WORKBOOK."
        )
    os.makedirs(REFERENCE_DIR, exist_ok=True)

    national = build_national_priors(workbook)
    state = build_state_multipliers(workbook)
    crosswalk = build_category_crosswalk()

    national_path = os.path.join(REFERENCE_DIR, "cost_to_renovate_national_priors.csv")
    state_path = os.path.join(REFERENCE_DIR, "cost_to_renovate_state_multipliers.csv")
    crosswalk_path = os.path.join(REFERENCE_DIR, "service_category_occupation_crosswalk.csv")

    national.to_csv(national_path, index=False)
    state.to_csv(state_path, index=False)
    crosswalk.to_csv(crosswalk_path, index=False)

    fl = state.loc[state["state"] == "FL"].iloc[0]
    print(f"national priors: {len(national)} rows -> {national_path}")
    print(f"state multipliers: {len(state)} rows -> {state_path}")
    print(f"  FL multiplier={fl['multiplier']} classification={fl['classification']}")
    print(f"category crosswalk: {len(crosswalk)} rows -> {crosswalk_path}")


if __name__ == "__main__":
    main()

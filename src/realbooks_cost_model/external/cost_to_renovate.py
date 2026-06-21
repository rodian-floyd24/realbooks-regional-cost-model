"""Cost To Renovate priors: benchmark-only loaders and leakage guards.

The Cost To Renovate "by ZIP" workbook is, in substance, 239 national project
priors plus one STATE-level multiplier per state. Its 119,500-row "All Data"
sheet is a Cartesian product (239 projects x 500 ZIPs) that adds no sub-state
information: every ZIP within a state carries the identical multiplier.

This module exposes only the two real artifacts (national priors, state
multipliers) and the guards that keep the expanded grid out of the four places
it must never reach:

* training (supervised truth),
* support counts (credibility / observation counts),
* resolver geography (sub-state pricing geography),
* evaluation (held-out truth).

Cost To Renovate rows are *benchmark priors*. They are never observed RealBooks
transactions, so they are ineligible as training/evaluation truth and carry no
sub-state geography for the resolver.
"""
from __future__ import annotations

import os
from typing import Iterable

import pandas as pd

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
REFERENCE_DIR = os.path.join(_REPO_ROOT, "data", "reference")
NATIONAL_PRIORS_PATH = os.path.join(REFERENCE_DIR, "cost_to_renovate_national_priors.csv")
STATE_MULTIPLIERS_PATH = os.path.join(REFERENCE_DIR, "cost_to_renovate_state_multipliers.csv")
CROSSWALK_PATH = os.path.join(REFERENCE_DIR, "service_category_occupation_crosswalk.csv")

SOURCE_NAME = "Cost To Renovate"
EXPECTED_PROJECTS = 239
EXPECTED_STATES = 50
# 239 national projects x 500 ZIPs (10 per state x 50 states) in the source grid.
EXPANDED_GRID_ROWS = 119_500

PROTECTED_USAGES = ("training", "support_counts", "resolver_geography", "evaluation")


class CostToRenovateGuardError(ValueError):
    """Raised when benchmark-only Cost To Renovate rows reach a protected usage."""


# --------------------------------------------------------------------------- #
# Loaders
# --------------------------------------------------------------------------- #
def load_national_priors(path: str | os.PathLike[str] = NATIONAL_PRIORS_PATH) -> pd.DataFrame:
    """Load the 239 national project priors (no ZIP, benchmark-only)."""
    df = pd.read_csv(path)
    _validate_loaded(df, expected_rows=EXPECTED_PROJECTS, name="national priors")
    return df


def load_state_multipliers(path: str | os.PathLike[str] = STATE_MULTIPLIERS_PATH) -> pd.DataFrame:
    """Load the 50 state multipliers (no ZIP, benchmark-only, provisional)."""
    df = pd.read_csv(path)
    _validate_loaded(df, expected_rows=EXPECTED_STATES, name="state multipliers")
    return df


def load_category_occupation_crosswalk(path: str | os.PathLike[str] = CROSSWALK_PATH) -> pd.DataFrame:
    """Load the service-category -> OEWS occupation crosswalk."""
    return pd.read_csv(path, dtype={"soc_code": "string"})


def _validate_loaded(df: pd.DataFrame, *, expected_rows: int, name: str) -> None:
    if len(df) != expected_rows:
        raise CostToRenovateGuardError(f"{name}: expected {expected_rows} rows, got {len(df)}")
    if has_zip_column(df):
        raise CostToRenovateGuardError(f"{name}: must not contain a ZIP column ({_zip_columns(df)})")


# --------------------------------------------------------------------------- #
# Detection helpers
# --------------------------------------------------------------------------- #
def _zip_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if "zip" in c.lower()]


def has_zip_column(df: pd.DataFrame) -> bool:
    return bool(_zip_columns(df))


def _truthy(series: pd.Series) -> pd.Series:
    """Normalize mixed bool/str truth values to a boolean Series."""
    if series.dtype == bool:
        return series.fillna(False)
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes"})


def is_cost_to_renovate(df: pd.DataFrame) -> pd.Series:
    """Boolean mask of rows sourced from Cost To Renovate."""
    if "source_name" not in df.columns:
        return pd.Series(False, index=df.index)
    return df["source_name"].astype(str).str.strip().str.casefold() == SOURCE_NAME.casefold()


def looks_like_expanded_grid(df: pd.DataFrame) -> bool:
    """Heuristic: a Cost To Renovate frame carrying per-ZIP rows is the forbidden grid."""
    ctr = is_cost_to_renovate(df)
    if not ctr.any():
        return False
    if has_zip_column(df):
        zip_col = _zip_columns(df)[0]
        return df.loc[ctr, zip_col].notna().any()
    return len(df) >= EXPANDED_GRID_ROWS


def _ineligible_mask(df: pd.DataFrame, usage: str) -> pd.Series:
    """Rows that must not appear in ``usage``.

    A row is ineligible if it is a Cost To Renovate benchmark row, or if its
    own eligibility flag forbids the usage, or (for any usage) if it is a
    Cost To Renovate row carrying ZIP-level geography (the expanded grid).
    """
    ctr = is_cost_to_renovate(df)
    ineligible = ctr.copy()

    if usage in {"training", "support_counts", "evaluation"} and "eligible_for_training_truth" in df.columns:
        ineligible |= ~_truthy(df["eligible_for_training_truth"])
    if usage == "resolver_geography" and "eligible_for_geo_validation" in df.columns:
        ineligible |= ~_truthy(df["eligible_for_geo_validation"])

    # The expanded ZIP grid is forbidden everywhere, regardless of usage.
    if has_zip_column(df):
        zip_col = _zip_columns(df)[0]
        ineligible |= ctr & df[zip_col].notna()
    return ineligible


# --------------------------------------------------------------------------- #
# Guards
# --------------------------------------------------------------------------- #
def assert_benchmark_only(df: pd.DataFrame) -> pd.DataFrame:
    """Assert a Cost To Renovate prior frame is correctly tagged benchmark-only."""
    if has_zip_column(df):
        raise CostToRenovateGuardError(f"Cost To Renovate priors must not carry ZIP geography: {_zip_columns(df)}")
    for flag in ("eligible_for_training_truth", "eligible_for_geo_validation"):
        if flag in df.columns and _truthy(df[flag]).any():
            raise CostToRenovateGuardError(f"Cost To Renovate priors must have {flag} == False for all rows")
    if "geography_precision" in df.columns:
        bad = set(df["geography_precision"].astype(str)) - {"national", "state"}
        if bad:
            raise CostToRenovateGuardError(f"geography_precision must be national/state only, found {bad}")
    return df


def enforce_truth_eligible(df: pd.DataFrame, usage: str) -> pd.DataFrame:
    """Raise if benchmark-only rows would enter a protected usage; else return df.

    ``usage`` must be one of :data:`PROTECTED_USAGES`. This is the single
    boundary the training pipeline, support-count builder, geographic resolver,
    and evaluation harness call to prove the 119,500 expanded rows (and any
    other benchmark-only priors) cannot leak in.
    """
    if usage not in PROTECTED_USAGES:
        raise ValueError(f"usage must be one of {PROTECTED_USAGES}, got {usage!r}")
    ineligible = _ineligible_mask(df, usage)
    if ineligible.any():
        n = int(ineligible.sum())
        raise CostToRenovateGuardError(
            f"{n} benchmark-only row(s) cannot enter '{usage}'. Cost To Renovate priors "
            "are benchmark evidence, never observed truth or sub-state geography."
        )
    return df


def drop_benchmark_rows(df: pd.DataFrame, usage: str) -> pd.DataFrame:
    """Return only rows eligible for ``usage`` (defensive filter for assembly code)."""
    if usage not in PROTECTED_USAGES:
        raise ValueError(f"usage must be one of {PROTECTED_USAGES}, got {usage!r}")
    return df.loc[~_ineligible_mask(df, usage)].copy()


def reconstruct_expanded_grid(
    workbook: str | os.PathLike[str],
    sheet: str = "All Data",
    usecols: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Read the forbidden 119,500-row expanded grid from the source workbook.

    Provided so guards can be exercised against the real expansion. The grid is
    intentionally never persisted under ``data/reference/``.
    """
    df = pd.read_excel(workbook, sheet_name=sheet, usecols=list(usecols) if usecols else None)
    df = df.rename(columns={"ZIP": "zip_code"})
    df["source_name"] = SOURCE_NAME
    df["eligible_for_training_truth"] = False
    df["eligible_for_geo_validation"] = False
    return df

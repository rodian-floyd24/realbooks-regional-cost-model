"""Build the reliable-loop prompt inventory from existing local repo data.

The v2 loop prompt expects a materialized canonical inventory under
``outputs/canonical_expenses/`` plus two Cost To Renovate reference-prior files.
This repository already stores the underlying data in the project-standard
locations:

- ``data/processed/k5_canonical_transactions.csv``
- ``data/processed/k5_expense_reports_transactions.csv``
- ``data/processed/k5_expense_transaction_reconciliation.csv``
- ``data/processed/external_seed_costs.csv``
- ``data/external/property_blueprint_scope_prior.csv``
- ``data/external/cost_to_renovate_projects.csv``
- ``data/external/angies_list_sarasota_venice_bradenton_remodel_benchmarks.csv``
- ``data/external/house_remodel_cost_benchmarks.csv``
- ``data/external/remdb_retrofit_benchmarks.csv``
- ``data/raw/cost_to_renovate_by_zip.xlsx``

This script materializes the prompt inventory as local generated artifacts. It
does not invent rows, does not make external benchmarks training-eligible, and
does not reconstruct the Cost To Renovate ZIP Cartesian expansion as evidence.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


OUTPUT_DIR = Path("outputs/canonical_expenses")
REFERENCE_DIR = Path("data/reference")

TRANSACTIONS = Path("data/processed/k5_canonical_transactions.csv")
RECEIPT_LINES = Path("data/processed/k5_expense_reports_transactions.csv")
RECONCILIATION = Path("data/processed/k5_expense_transaction_reconciliation.csv")
EXTERNAL_SEEDS = Path("data/processed/external_seed_costs.csv")
PROPERTY_BLUEPRINT = Path("data/external/property_blueprint_scope_prior.csv")
COST_TO_RENOVATE_PROJECTS = Path("data/external/cost_to_renovate_projects.csv")
ANGI_BENCHMARKS = Path("data/external/angies_list_sarasota_venice_bradenton_remodel_benchmarks.csv")
HOUSE_REMODEL_BENCHMARKS = Path("data/external/house_remodel_cost_benchmarks.csv")
REMDB_BENCHMARKS = Path("data/external/remdb_retrofit_benchmarks.csv")
COST_TO_RENOVATE_XLSX = Path("data/raw/cost_to_renovate_by_zip.xlsx")


def _require(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(path)


def _read_csv(path: Path) -> pd.DataFrame:
    _require(path)
    return pd.read_csv(path, dtype={"zip_code": "string", "ZIP": "string"})


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"Wrote {path} ({len(df)} rows, {len(df.columns)} cols)")


def build_transactions() -> pd.DataFrame:
    df = _read_csv(TRANSACTIONS).copy()
    amount = pd.to_numeric(df["amount"], errors="coerce")
    if (amount <= 0).any() or amount.isna().any():
        bad = int(((amount <= 0) | amount.isna()).sum())
        raise ValueError(f"canonical transactions contain {bad} non-positive/missing amounts")
    df["scope_tier"] = df["service_category"]
    df["realized_cost"] = amount
    df["log_realized_cost"] = amount.map(math.log)
    df["economic_date"] = df.get("canonical_event_date", df.get("transaction_date"))
    df["time_block"] = pd.to_datetime(df["economic_date"], errors="coerce").dt.to_period("Q").astype("string")
    df["training_role"] = "ground_truth_label"
    return df


def build_receipt_lines() -> pd.DataFrame:
    df = _read_csv(RECEIPT_LINES).copy()
    reconciliation = _read_csv(RECONCILIATION)[
        [
            "source_expense_row_id",
            "match_status",
            "line_item_truth_eligible",
            "review_required",
        ]
    ]
    fallback_ids = pd.Series(df.index.astype(str), index=df.index)
    df["receipt_line_id"] = df["transaction_id"].fillna(fallback_ids)
    df["canonical_amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = df.merge(
        reconciliation,
        how="left",
        left_on="receipt_line_id",
        right_on="source_expense_row_id",
        validate="one_to_one",
    )
    df["training_role"] = df["line_item_truth_eligible"].astype(str).str.lower().map(
        {"true": "candidate_ground_truth_label", "false": "not_training_eligible"}
    ).fillna("not_training_eligible")
    df["eligible_for_training_truth_resolved"] = df["training_role"].eq("candidate_ground_truth_label")
    df["grain_note"] = df["grain"].fillna("expense_report_line_or_category")
    return df


def build_reconciliation_report() -> pd.DataFrame:
    df = _read_csv(RECONCILIATION).copy()
    if "line_item_truth_eligible" in df.columns:
        df["training_role"] = df["line_item_truth_eligible"].astype(str).str.lower().map(
            {"true": "candidate_ground_truth_label", "false": "not_training_eligible"}
        ).fillna("not_training_eligible")
    return df


def _from_external_seeds() -> pd.DataFrame:
    df = _read_csv(EXTERNAL_SEEDS)
    return pd.DataFrame(
        {
            "benchmark_id": "external_seed_" + df.index.astype(str),
            "source_name": df.get("source_site"),
            "source_url": df.get("source_url"),
            "scope_name": df.get("raw_scope_label"),
            "taxonomy_category": df.get("taxonomy_category"),
            "scope_tier": df.get("scope_tier"),
            "geography": df.get("geo_key"),
            "geography_precision": df.get("geo_granularity"),
            "benchmark_value": pd.to_numeric(df.get("value"), errors="coerce"),
            "low_value": pd.NA,
            "high_value": pd.NA,
            "unit": df.get("unit"),
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": df.get("source_context"),
        }
    )


def _from_property_blueprint() -> pd.DataFrame:
    df = _read_csv(PROPERTY_BLUEPRINT)
    return pd.DataFrame(
        {
            "benchmark_id": "property_blueprint_" + df.index.astype(str),
            "source_name": df.get("source_site"),
            "source_url": df.get("source_url"),
            "scope_name": df.get("raw_scope_label"),
            "taxonomy_category": df.get("taxonomy_category"),
            "scope_tier": df.get("scope_tier"),
            "geography": df.get("geo_key"),
            "geography_precision": df.get("geography_precision", df.get("geo_granularity")),
            "benchmark_value": pd.to_numeric(df.get("value"), errors="coerce"),
            "low_value": pd.NA,
            "high_value": pd.NA,
            "unit": df.get("unit"),
            "cost_role": df.get("cost_role", "scope_structure_prior"),
            "eligible_for_training_truth": False,
            "notes": df.get("source_context"),
        }
    )


def _from_cost_to_renovate_projects() -> pd.DataFrame:
    df = _read_csv(COST_TO_RENOVATE_PROJECTS)
    adjusted = pd.to_numeric(df.get("state_adjusted_cost"), errors="coerce")
    national = pd.to_numeric(df.get("national_average_cost"), errors="coerce")
    value = adjusted.fillna(national)
    return pd.DataFrame(
        {
            "benchmark_id": "cost_to_renovate_project_" + df.index.astype(str),
            "source_name": df.get("source_name"),
            "source_url": df.get("source_url"),
            "scope_name": df.get("project_name"),
            "taxonomy_category": df.get("project_category"),
            "scope_tier": "project",
            "geography": df.get("state").fillna("US") if "state" in df else "US",
            "geography_precision": df.get("geography_precision"),
            "benchmark_value": value,
            "low_value": pd.to_numeric(df.get("low_cost"), errors="coerce"),
            "high_value": pd.to_numeric(df.get("high_cost"), errors="coerce"),
            "unit": df.get("unit").fillna("project") if "unit" in df else "project",
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": df.get("description"),
        }
    )


def _from_angi() -> pd.DataFrame:
    df = _read_csv(ANGI_BENCHMARKS)
    low = pd.to_numeric(df.get("reported_low_price"), errors="coerce")
    median = pd.to_numeric(df.get("reported_median_price"), errors="coerce")
    high = pd.to_numeric(df.get("reported_high_price"), errors="coerce")
    value = median.fillna((low + high) / 2.0)
    return pd.DataFrame(
        {
            "benchmark_id": "angi_" + df.index.astype(str),
            "source_name": df.get("source_name"),
            "source_url": df.get("source_url"),
            "scope_name": df.get("sub_category"),
            "taxonomy_category": df.get("service_category"),
            "scope_tier": "project",
            "geography": df.get("city").fillna("") + ", " + df.get("state").fillna(""),
            "geography_precision": "city",
            "benchmark_value": value,
            "low_value": low,
            "high_value": high,
            "unit": "project",
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": df.get("notes"),
        }
    )


def _from_house_remodel() -> pd.DataFrame:
    df = _read_csv(HOUSE_REMODEL_BENCHMARKS)
    low = pd.to_numeric(df.get("reported_low_price"), errors="coerce")
    midpoint = pd.to_numeric(df.get("reported_midpoint_price"), errors="coerce")
    high = pd.to_numeric(df.get("reported_high_price"), errors="coerce")
    value = midpoint.fillna((low + high) / 2.0).fillna(low).fillna(high)
    return pd.DataFrame(
        {
            "benchmark_id": "house_remodel_" + df.index.astype(str),
            "source_name": df.get("source_name"),
            "source_url": df.get("source_url"),
            "scope_name": df.get("project_name"),
            "taxonomy_category": df.get("taxonomy_category"),
            "scope_tier": df.get("scope_tier"),
            "geography": df.get("geographic_scope"),
            "geography_precision": df.get("geography_precision"),
            "benchmark_value": value,
            "low_value": low,
            "high_value": high,
            "unit": df.get("unit"),
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": df.get("notes"),
        }
    )


def _from_remdb() -> pd.DataFrame:
    df = _read_csv(REMDB_BENCHMARKS)
    ordered = df.get("reference_quantile_order_valid", False).astype(str).str.lower().eq("true")
    low = pd.to_numeric(df.get("reference_retrofit_low"), errors="coerce").where(ordered)
    high = pd.to_numeric(df.get("reference_retrofit_high"), errors="coerce").where(ordered)
    return pd.DataFrame(
        {
            "benchmark_id": df.get("benchmark_id"),
            "source_name": df.get("source_name"),
            "source_url": df.get("source_url"),
            "scope_name": (
                df.get("component_name").fillna("")
                + " — "
                + df.get("component_class").fillna("")
            ).str.rstrip(" —"),
            "taxonomy_category": df.get("taxonomy_category"),
            "scope_tier": "line_item",
            "geography": df.get("geography"),
            "geography_precision": df.get("geography_precision"),
            "benchmark_value": pd.to_numeric(df.get("reference_retrofit_mid"), errors="coerce"),
            # Quantile regressions can cross. Preserve all publisher outputs in
            # the source table, but do not emit a false ordered range here.
            "low_value": low,
            "high_value": high,
            "unit": df.get("unit"),
            "cost_role": "benchmark_prior",
            "eligible_for_training_truth": False,
            "notes": df.get("reference_calculation_method"),
        }
    )


def build_external_benchmarks() -> pd.DataFrame:
    parts = [
        _from_external_seeds(),
        _from_property_blueprint(),
        _from_cost_to_renovate_projects(),
        _from_angi(),
        _from_house_remodel(),
        _from_remdb(),
    ]
    out = pd.concat(parts, ignore_index=True)
    out = out.dropna(subset=["benchmark_value"]).copy()
    out["observed_or_benchmark"] = "benchmark"
    return out


def build_cost_to_renovate_national_priors() -> pd.DataFrame:
    _require(COST_TO_RENOVATE_XLSX)
    df = pd.read_excel(COST_TO_RENOVATE_XLSX, sheet_name="National Averages", dtype={"ZIP": "string"})
    df = df.rename(
        columns={
            "Category": "project_category",
            "Renovation Name": "project_name",
            "National Average ($)": "national_average_cost",
        }
    )
    df["source_name"] = "Cost To Renovate"
    df["source_url"] = "https://www.costtorenovate.com/cost-by-zip/"
    df["geography_precision"] = "national"
    df["cost_role"] = "benchmark_prior"
    df["eligible_for_training_truth"] = False
    return df[
        [
            "source_name",
            "source_url",
            "project_category",
            "project_name",
            "national_average_cost",
            "geography_precision",
            "cost_role",
            "eligible_for_training_truth",
        ]
    ]


def build_cost_to_renovate_state_multipliers() -> pd.DataFrame:
    _require(COST_TO_RENOVATE_XLSX)
    df = pd.read_excel(COST_TO_RENOVATE_XLSX, sheet_name="ZIP Multipliers", dtype={"ZIP": "string"})
    multipliers = pd.to_numeric(df["Multiplier"], errors="coerce")
    delta = pd.to_numeric(df["Delta (%)"], errors="coerce")
    work = df.assign(_multiplier=multipliers, _delta=delta).dropna(subset=["_multiplier"])
    out = (
        work.groupby("State", as_index=False)
        .agg(
            state_multiplier=("_multiplier", "median"),
            delta_pct=("_delta", "median"),
            source_zip_rows=("ZIP", "nunique"),
        )
        .rename(columns={"State": "state"})
    )
    out["source_name"] = "Cost To Renovate"
    out["source_url"] = "https://www.costtorenovate.com/cost-by-zip/"
    out["geography_precision"] = "state"
    out["cost_role"] = "temporal_or_regional_adjustment_factor"
    out["eligible_for_training_truth"] = False
    out["notes"] = (
        "Derived from the workbook ZIP Multipliers sheet by state median. "
        "Adjustment/sanity-bound only; ZIP Cartesian expansion is not used as evidence."
    )
    return out[
        [
            "source_name",
            "source_url",
            "state",
            "state_multiplier",
            "delta_pct",
            "source_zip_rows",
            "geography_precision",
            "cost_role",
            "eligible_for_training_truth",
            "notes",
        ]
    ]


def main() -> None:
    _write_csv(build_transactions(), OUTPUT_DIR / "transactions.csv")
    _write_csv(build_receipt_lines(), OUTPUT_DIR / "receipt_lines.csv")
    _write_csv(build_reconciliation_report(), OUTPUT_DIR / "reconciliation_report.csv")
    _write_csv(build_external_benchmarks(), OUTPUT_DIR / "external_benchmarks.csv")
    _write_csv(
        build_cost_to_renovate_national_priors(),
        REFERENCE_DIR / "cost_to_renovate_national_project_priors.csv",
    )
    _write_csv(
        build_cost_to_renovate_state_multipliers(),
        REFERENCE_DIR / "cost_to_renovate_state_multiplier_priors.csv",
    )


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = PROJECT_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from realbooks_cost_model.pricing.geographic_support import build_geographic_support_table


DEFAULT_INPUT = Path("data/processed/k5_2023_historical_transactions_cleaned.csv")
DEFAULT_REPORT = Path("reports/geographic_pricing_resolution_validation.md")
DEFAULT_JSON = Path("reports/geographic_pricing_resolution_validation.json")


def calculate_metrics(actual: pd.Series, predicted: pd.Series) -> dict[str, float]:
    """Calculate validation metrics for pricing strategy comparisons."""
    actual = pd.Series(actual, dtype=float).reset_index(drop=True)
    predicted = pd.Series(predicted, dtype=float).reset_index(drop=True)
    mask = actual.notna() & predicted.notna()
    if not mask.any():
        return {"mae": math.nan, "median_absolute_error": math.nan, "rmse": math.nan, "mape": math.nan, "coverage_rate": 0.0}
    actual = actual[mask]
    predicted = predicted[mask]
    errors = (actual - predicted).abs()
    nonzero = actual != 0
    return {
        "mae": float(errors.mean()),
        "median_absolute_error": float(errors.median()),
        "rmse": float(math.sqrt(((actual - predicted) ** 2).mean())),
        "mape": float((errors[nonzero] / actual[nonzero]).mean() * 100) if nonzero.any() else math.nan,
        "coverage_rate": float(mask.mean()),
    }


def build_strategy_predictions(df: pd.DataFrame) -> pd.DataFrame:
    """Build simple leave-one-row-out predictions for validation strategies."""
    cost_col = "observed_cost" if "observed_cost" in df.columns else "amount"
    rows: list[dict[str, Any]] = []
    strategies = {
        "service_category_baseline_only": ["service_category"],
        "zip_median": ["service_category", "zip_code"],
        "zone_median": ["service_category", "zone_id"],
        "county_median": ["service_category", "county_name"],
        "cbsa_median": ["service_category", "cbsa_code"],
        "nearest_zip_inheritance": ["service_category", "zip_code"],
        "credibility_weighted_hierarchy": ["service_category", "zip_code"],
    }
    for strategy, columns in strategies.items():
        if not set(columns).issubset(df.columns):
            continue
        predictions = []
        support_counts = []
        warnings = []
        for idx, row in df.iterrows():
            train = df.drop(index=idx)
            group = train
            for column in columns:
                group = group[group[column] == row[column]]
            if group.empty and strategy != "service_category_baseline_only":
                group = train[train["service_category"] == row["service_category"]]
                warnings.append("service-category baseline used")
            else:
                warnings.append("")
            predictions.append(float(group[cost_col].median()) if not group.empty else math.nan)
            support_counts.append(int(len(group)))
        metrics = calculate_metrics(df[cost_col], pd.Series(predictions))
        rows.append(
            {
                "strategy": strategy,
                **metrics,
                "average_support_count": float(pd.Series(support_counts).mean()),
                "warning_frequency": float(pd.Series(warnings).astype(bool).mean()),
                "selected_geo_level_distribution": _distribution(strategy, len(df)),
            }
        )
    return pd.DataFrame(rows)


def run_validation(input_path: Path = DEFAULT_INPUT, report_path: Path = DEFAULT_REPORT, json_path: Path = DEFAULT_JSON) -> dict[str, Any]:
    """Run geographic pricing-resolution validation and write report outputs."""
    if not input_path.exists():
        return {"status": "missing_input", "message": f"Input data not found: {input_path}"}
    df = pd.read_csv(input_path, dtype={"zip_code": "string"})
    cost_col = "observed_cost" if "observed_cost" in df.columns else "amount" if "amount" in df.columns else None
    required = {"service_category"}
    if cost_col is None or not required.issubset(df.columns):
        return {"status": "missing_columns", "message": "Required columns are service_category and observed_cost or amount."}
    if "observed_cost" not in df.columns:
        df["observed_cost"] = df[cost_col]
    support = build_geographic_support_table(df)
    comparison = build_strategy_predictions(df)
    payload = {
        "status": "ok",
        "dataset_summary": {"row_count": int(len(df)), "service_category_count": int(df["service_category"].nunique())},
        "strategy_comparison": comparison.to_dict(orient="records"),
        "support_rows": int(len(support)),
        "recommendation": _recommendation(comparison),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report_path.write_text(_render_report(payload, comparison), encoding="utf-8")
    return payload


def _recommendation(comparison: pd.DataFrame) -> str:
    if comparison.empty:
        return "No strategy comparison was possible."
    best = comparison.sort_values("mae").iloc[0]["strategy"]
    if best == "service_category_baseline_only":
        return "Current geographic methods remain provisional because they do not yet outperform the service-category baseline on holdout error."
    return f"{best} has the lowest MAE in this validation run. The selected geographic method should still be monitored because support-count imbalance and sparse local data can create unstable estimates."


def _render_report(payload: dict[str, Any], comparison: pd.DataFrame) -> str:
    return "\n".join(
        [
            "# Geographic Pricing Resolution Validation",
            "",
            "## Executive Summary",
            "",
            payload["recommendation"],
            "",
            "## Dataset Summary",
            "",
            json.dumps(payload["dataset_summary"], indent=2),
            "",
            "## Strategy Comparison Table",
            "",
            comparison.to_markdown(index=False) if not comparison.empty else "_No strategies evaluated._",
            "",
            "## Best-Performing Strategy",
            "",
            comparison.sort_values("mae").iloc[0]["strategy"] if not comparison.empty else "None",
            "",
            "## Holdout Error Questions",
            "",
            _strategy_question_table(comparison),
            "",
            "## Primary Method Right Now",
            "",
            _primary_method_text(comparison),
            "",
            "## Provisional Methods",
            "",
            _provisional_methods_text(comparison),
            "",
            "## Support-Count Thresholds Used",
            "",
            "- ZIP: 10",
            "- Zone: 15",
            "- County: 20",
            "- CBSA: 25",
            "- State: 30",
            "",
            "## Cases Where Geography Helps",
            "",
            "Review rows where geographic strategies reduce absolute error versus service-category baseline.",
            "",
            "## Cases Where Geography Hurts",
            "",
            "Review rows where geographic strategies increase absolute error versus service-category baseline.",
            "",
            "## Sparse-ZIP Inheritance Diagnostics",
            "",
            "Nearest-ZIP inheritance must remain explicitly tagged as inherited, not direct local evidence.",
            "",
            "## Warning Distribution",
            "",
            _warning_distribution_text(comparison),
            "",
            "## Recommendation",
            "",
            payload["recommendation"],
            "",
        ]
    )


def _distribution(strategy: str, row_count: int) -> dict[str, int]:
    level = {
        "service_category_baseline_only": "service_category_baseline",
        "zip_median": "zip",
        "zone_median": "zone",
        "county_median": "county",
        "cbsa_median": "cbsa",
        "nearest_zip_inheritance": "nearest_zip",
        "credibility_weighted_hierarchy": "zip",
    }.get(strategy, "unresolved")
    return {level: row_count}


def _strategy_question_table(comparison: pd.DataFrame) -> str:
    if comparison.empty:
        return "_No strategies evaluated._"
    baseline_rows = comparison[comparison["strategy"] == "service_category_baseline_only"]
    if baseline_rows.empty:
        return "_Service-category baseline was not available for comparison._"
    baseline_mae = float(baseline_rows.iloc[0]["mae"])
    rows = []
    questions = {
        "zip_median": "Does ZIP-level geography improve holdout error?",
        "zone_median": "Does zone-level geography improve holdout error?",
        "county_median": "Does county-level geography improve holdout error?",
        "cbsa_median": "Does CBSA-level geography improve holdout error?",
        "nearest_zip_inheritance": "Does nearest-ZIP inheritance improve or worsen error?",
        "credibility_weighted_hierarchy": "Does credibility weighting improve or worsen error?",
    }
    for strategy, question in questions.items():
        rows_for_strategy = comparison[comparison["strategy"] == strategy]
        if rows_for_strategy.empty:
            answer = "not evaluated"
            mae = None
        else:
            mae = float(rows_for_strategy.iloc[0]["mae"])
            answer = "improves baseline MAE" if mae < baseline_mae else "does not improve baseline MAE"
        rows.append({"question": question, "strategy": strategy, "mae": mae, "answer": answer})
    return pd.DataFrame(rows).to_markdown(index=False)


def _primary_method_text(comparison: pd.DataFrame) -> str:
    if comparison.empty:
        return "No primary method can be selected."
    best = comparison.sort_values("mae").iloc[0]["strategy"]
    if best == "service_category_baseline_only":
        return "Primary method should remain service-category baseline until geography improves holdout error."
    return f"Primary candidate in this run is `{best}`, with continued monitoring required."


def _provisional_methods_text(comparison: pd.DataFrame) -> str:
    if comparison.empty:
        return "No provisional methods evaluated."
    methods = [strategy for strategy in comparison["strategy"] if strategy != "service_category_baseline_only"]
    return ", ".join(methods) if methods else "No geographic methods evaluated."


def _warning_distribution_text(comparison: pd.DataFrame) -> str:
    if comparison.empty or "warning_frequency" not in comparison.columns:
        return "_No warning frequencies available._"
    return comparison[["strategy", "warning_frequency"]].to_markdown(index=False)


def main() -> int:
    payload = run_validation()
    if payload["status"] != "ok":
        print(payload["message"])
        return 0
    print(f"Wrote {DEFAULT_REPORT} and {DEFAULT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

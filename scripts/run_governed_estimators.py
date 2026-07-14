#!/usr/bin/env python3
"""Evaluate, calibrate, and materialize the governed RealBooks estimators.

Run:
    PYTHONPATH=src python scripts/run_governed_estimators.py
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from typing import Any
import warnings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import governed_estimators as ge
from realbooks_cost_model.evaluation import stage3_honest_baseline as s3
from realbooks_cost_model.evaluation import stage4_lightgbm_primary as s4
from realbooks_cost_model.pricing.product_contract import (
    job_grain_interval,
    recurring_cost_summary,
)
from realbooks_cost_model.data.transaction_schema import RECURRING_SERVICE_CATEGORIES


LINE_INPUT = Path("outputs/canonical_expenses/transactions.csv")
CHANNEL_INPUT = Path("data/processed/k5_2023_with_purchase_channel.csv")
PROJECT_INPUT = Path("data/processed/modeling_dataset.csv")
PROJECT_RAW = Path("data/raw/aaron_transactions_original.csv")
JOB_INPUT = Path("data/processed/job_level_modeling_table.csv")
EXTERNAL_BENCHMARKS = Path("outputs/canonical_expenses/external_benchmarks.csv")

OUTPUT_DIR = Path("outputs/reports")
REPORT_PATH = Path("reports/governed_all_data_estimator.md")


def _read(path: Path, **kwargs: Any) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    return pd.read_csv(path, **kwargs)


def _stage_ml_metrics(line_raw: pd.DataFrame) -> pd.DataFrame:
    """Re-run the repo's regularized/boosted screens for consolidation."""

    config3 = s3.Stage3Config(n_random_splits=5, n_bootstrap=100)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="X does not have valid feature names.*",
            category=UserWarning,
        )
        result3 = s3.run_stage3(line_raw, config3)
        config4 = s4.Stage4Config(stage3_config=config3)
        result4 = s4.run_stage4(line_raw, config4)
    rows: list[dict[str, object]] = []
    for _, row in result3.by_mode_model.iterrows():
        if row["mode"] == "random_80_20" or row["model_name"] != s3.MODEL_ELASTIC_NET:
            continue
        rows.append(
            {
                "lane": "line_item",
                "mode": row["mode"],
                "model_name": ge.MODEL_RIDGE.replace("ridge", "elastic_net"),
                "n": int(row["n"]),
                "mae": float(row["mae_dollar"]),
                "median_absolute_error": float("nan"),
                "log_mae": float(row["mae_log_cost"]),
                "signed_bias": float(row["signed_bias"]),
                "underestimation_rate": float("nan"),
            }
        )
    for _, row in result4.by_mode.iterrows():
        if row["mode"] == "random_80_20":
            continue
        rows.append(
            {
                "lane": "line_item",
                "mode": row["mode"],
                "model_name": "lightgbm_quantile_log_with_oews_zhvi",
                "n": int(row["n"]),
                "mae": float(row["lightgbm_mae"]),
                "median_absolute_error": float("nan"),
                "log_mae": float(row["lightgbm_log_mae"]),
                "signed_bias": float("nan"),
                "underestimation_rate": float("nan"),
            }
        )
    return pd.DataFrame(rows)


def _job_estimates(job_table: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for category in sorted(job_table["service_category"].dropna().astype(str).unique()):
        if category in RECURRING_SERVICE_CATEGORIES:
            result = recurring_cost_summary(job_table, category)
            interval = result.get("billing_range")
            rows.append(
                {
                    "service_category": category,
                    "estimate_object": "recurring_billing_event",
                    "status": result["status"],
                    "n": result.get("n_billing_events", 0),
                    "point_estimate": result.get("typical_billing_event"),
                    "interval_low": interval[0] if interval else None,
                    "interval_high": interval[1] if interval else None,
                    "confidence": result.get("confidence"),
                    "limitation": "Derived billing stream; not a project quote.",
                }
            )
        else:
            result = job_grain_interval(job_table, category)
            interval = result.get("planning_range")
            rows.append(
                {
                    "service_category": category,
                    "estimate_object": "heuristic_job_episode",
                    "status": result["status"],
                    "n": result.get("n_jobs", 0),
                    "point_estimate": result.get("expected"),
                    "interval_low": interval[0] if interval else None,
                    "interval_high": interval[1] if interval else None,
                    "confidence": result.get("confidence"),
                    "limitation": "14-day episode boundary is heuristic; not a ground-truth job ID.",
                }
            )
    return pd.DataFrame(rows)


def _csv_rows(path: str) -> int:
    p = Path(path)
    return int(len(pd.read_csv(p))) if p.exists() else 0


def _data_role_inventory(
    line: pd.DataFrame,
    project_raw: pd.DataFrame,
    project: pd.DataFrame,
    jobs: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []

    def add(dataset: str, n: int, role: str, use: str, guardrail: str) -> None:
        rows.append(
            {"dataset": dataset, "rows": int(n), "governed_role": role, "model_use": use, "guardrail": guardrail}
        )

    add(str(LINE_INPUT), len(line), "ground_truth_label", "line point-fit or interval calibration", "positive realized RealBooks costs only")
    receipts = _read(Path("outputs/canonical_expenses/receipt_lines.csv"))
    eligible = receipts["eligible_for_training_truth_resolved"].astype(str).str.lower().eq("true")
    add("outputs/canonical_expenses/receipt_lines.csv", len(receipts), "reconciliation_evidence", f"{int(eligible.sum())} eligible lines reconciled; 33 novel rows already promoted into canonical labels", "never append again; duplicates/aggregates withheld")
    add(str(CHANNEL_INPUT), _csv_rows(str(CHANNEL_INPUT)), "estimate_time_feature", "purchase_channel candidate evaluated and rejected on vendor holdout", "761 vendor-backfilled rows remain distinguishable; zero selected-point influence")
    add(str(PROJECT_INPUT), len(project_raw), "separate_project_task_labels", f"{len(project)} positive costs fit/calibrate a separate estimator; {len(project_raw)-len(project)} nonpositive rows withheld", "never merge with K5 billing-event target")
    add(str(PROJECT_RAW), _csv_rows(str(PROJECT_RAW)), "split_key_source", "project/vendor/time holdout keys only", "vendor identity is not a prediction feature")
    add(str(JOB_INPUT), len(jobs), "derived_job_or_recurring_target", "146 project episodes and 332 recurring streams served separately", "heuristic 14-day episodes are not added to line-item labels")

    external = _read(EXTERNAL_BENCHMARKS)
    for source, group in external.groupby("source_name", dropna=False):
        units = ", ".join(sorted(group["unit"].dropna().astype(str).unique()))
        add(f"{EXTERNAL_BENCHMARKS}::{source}", len(group), "benchmark_prior", "plausibility/reconciliation context", f"not labels; mixed grain/units ({units})")

    for path, role, use, guardrail in (
        ("data/external/florida_multi_metro/normalized_miami_permits.csv", "external_benchmark_observation", "multi-metro support/context", "declared aggregate valuation, not invoice truth"),
        ("data/external/florida_multi_metro/normalized_orlando_permits.csv", "external_benchmark_observation", "multi-metro support/context", "declared aggregate valuation, not invoice truth"),
        ("data/external/florida_multi_metro/normalized_st_petersburg_permits.csv", "external_benchmark_observation", "multi-metro support/context", "declared aggregate valuation, not invoice truth"),
        ("data/external/florida_multi_metro/normalized_census_bps.csv", "aggregate_market_context", "identifiability/context audit", "new-build aggregate, not rehab cost"),
        ("data/processed/oews_category_labor_index_by_metro.csv", "labor_cost_index", "LightGBM candidate feature", "candidate lost hard-split evaluation"),
        ("data/external/florida_multi_metro/normalized_bls_ppi.csv", "material_time_index", "informativeness gate", "non-load-bearing on predominantly one-year K5 book"),
        ("data/external/florida_multi_metro/normalized_fhfa_hpi.csv", "demand_pressure_index", "market context", "housing demand is not construction cost"),
        ("data/external/zillow_zhvi_fl_by_zip.csv", "demand_pressure_index", "LightGBM candidate feature", "candidate lost hard-split evaluation"),
    ):
        add(path, _csv_rows(path), role, use, guardrail)

    add("data/private/provider_listings/angi_listing_instances.csv", _csv_rows("data/private/provider_listings/angi_listing_instances.csv"), "provider_diagnostic", "coverage/sourcing diagnostics", "zero price influence")
    add("data/private/provider_listings/angi_canonical_provider_entities.csv", _csv_rows("data/private/provider_listings/angi_canonical_provider_entities.csv"), "provider_diagnostic", "entity-deduplicated coverage", "zero price influence")
    add("data/synthetic/synthetic_transactions_v2.csv", _csv_rows("data/synthetic/synthetic_transactions_v2.csv"), "synthetic_scenario_prior", "cold-start/stress only", "zero training/evaluation rows")
    add("data/synthetic/florida_synthetic_rehab_v3.csv", _csv_rows("data/synthetic/florida_synthetic_rehab_v3.csv"), "synthetic_scenario_prior", "cold-start/stress only", "zero training/evaluation rows")
    return pd.DataFrame(rows)


def _artifact(estimator: ge.FinalEstimator) -> dict[str, object]:
    def bounds(value: ge.ConformalBounds) -> dict[str, object]:
        return {
            "n": value.n,
            "alpha_lower": value.alpha_lower,
            "lower_factor": value.lower_factor,
            "upper_factor": value.upper_factor,
        }

    return {
        "n_point_fit": estimator.n_point_fit,
        "n_calibration": estimator.n_calibration,
        "point_fit_end": estimator.point_fit_end,
        "calibration_start": estimator.calibration_start,
        "calibration_end": estimator.calibration_end,
        "coverage_target": estimator.calibrator.coverage_level,
        "global_bounds": bounds(estimator.calibrator.global_bounds),
        "category_bounds": {
            key: bounds(value) for key, value in estimator.calibrator.category_bounds.items()
        },
    }


def _md(df: pd.DataFrame, columns: list[str], max_rows: int | None = None) -> str:
    view = df[columns].head(max_rows) if max_rows else df[columns]
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for _, row in view.iterrows():
        cells: list[str] = []
        for col in columns:
            value = row[col]
            if isinstance(value, (float, np.floating)):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.3f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _write_report(
    metrics: pd.DataFrame,
    intervals: pd.DataFrame,
    inventory: pd.DataFrame,
    line_promotion: dict[str, object],
    line_estimates: pd.DataFrame,
    project_estimates: pd.DataFrame,
    artifact: dict[str, object],
) -> None:
    hard = metrics.sort_values(["lane", "mode", "mae"])
    overall_iv = intervals[intervals["category"] == "__overall__"]
    line_preview = line_estimates.sort_values(["service_category", "sub_category", "purchase_channel"])
    project_preview = project_estimates.sort_values("item_category")
    content = f"""# Governed All-Data Cost Estimator — 2026-07-14

## Outcome

All current data is used in its valid statistical role, not forced into one
incoherent training matrix. The selected K5 billing-event estimator is a
hierarchical median (`service_category → sub_category`; seen training cells
only, with sparse support exposed); it beats the category median on every
accepted hard split and averages
**{line_promotion['hard_split_average_mae_improvement_pct']:.2f}% lower MAE**.
The ADR-0011 purchase-channel candidate improved the future split but failed
the vendor holdout, so it remains a traceable, rejected candidate and does not
change served points.

The separate 1,375-row project/task lane keeps the category median: Ridge and
LightGBM both lose on project-, vendor-, and future-held-out tests. Selecting
the simpler model is the machine-learning result, not a failure to run ML.

Both lanes now return asymmetric **90% split-conformal planning ranges**.
The tail allocation is selected on calibration rows only; category-conditional
widths require at least {ge.CONDITIONAL_CALIBRATION_MIN} calibration rows and
otherwise pool to global. No estimate is labeled high confidence because the
K5 book remains one market/mostly one year and the legacy task lane lacks a
canonical crosswalk to K5.

## Hard-split point accuracy

{_md(hard, ['lane', 'mode', 'model_name', 'n', 'mae', 'log_mae', 'signed_bias'])}

Line-item promotion diagnostic:

```json
{json.dumps(line_promotion, indent=2)}
```

## Interval backtests

{_md(overall_iv, ['lane', 'mode', 'n', 'coverage', 'mean_width', 'median_width'])}

Nominal coverage is 0.90. Confidence is based on the worst eligible category
coverage across hard splits (cells with n≥{ge.CELL_COVERAGE_MIN_N}), support,
and provenance—not on the model's self-assessed certainty.

## Estimate preview — K5 billing events

{_md(line_preview, ['service_category', 'sub_category', 'purchase_channel', 'point_estimate', 'interval_low', 'interval_high', 'support_count', 'confidence', 'manual_review_recommended'], max_rows=20)}

Full table: `outputs/reports/governed_line_item_estimates.csv`.

## Estimate preview — project tasks

{_md(project_preview, ['item_category', 'point_estimate', 'interval_low', 'interval_high', 'support_count', 'confidence', 'manual_review_recommended'])}

Full table: `outputs/reports/governed_project_task_estimates.csv`.

## Data-role inventory

{_md(inventory, ['dataset', 'rows', 'governed_role', 'model_use', 'guardrail'])}

This is how "use all data" is enforced. Receipt duplicates are reconciled, not
counted twice; permits/cost guides/REMDB remain benchmark context; provider
listings remain diagnostics; synthetic rows remain cold-start priors. Mixed
project, component, square-foot, and billing-event amounts are never pooled as
if they measured the same target.

## Final calibration artifact

```json
{json.dumps(artifact, indent=2)}
```

## Limitations

- These are planning estimates, not contractor quotes.
- K5 intervals can still be very wide because the same category mixes tiny
  purchases with large contracted work. Quantity/unit/finish-level capture is
  the next material accuracy improvement.
- The older Aaron task lane is kept separate until its grain and relationship
  to the curated K5 book can be reconciled row-by-row.
- External data improves priors, plausibility checks, and future feature
  readiness; it does not create more realized RealBooks labels.

## Reproduction

```bash
PYTHONPATH=src python scripts/run_governed_estimators.py
pytest -q
```
"""
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(content, encoding="utf-8")


def main() -> None:
    global OUTPUT_DIR, REPORT_PATH
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    args = parser.parse_args()
    OUTPUT_DIR = args.output_dir
    REPORT_PATH = args.report
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    line_raw = _read(LINE_INPUT, dtype={"zip_code": str})
    channel_raw = _read(CHANNEL_INPUT, dtype={"zip_code": str})
    project_raw_frame = _read(PROJECT_INPUT, dtype={"zip_code": str})
    project_source = _read(PROJECT_RAW, dtype=str)
    jobs = _read(JOB_INPUT, dtype={"zip_code": str})

    line = ge.prepare_line_frame(line_raw, channel_raw)
    project = ge.prepare_project_frame(project_raw_frame, project_source)

    line_metrics = ge.evaluate_hierarchical_models(
        line,
        lane="line_item",
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col="purchase_channel",
        group_modes=(("property_held_out", "property_id"), ("vendor_held_out", "vendor_id")),
    )
    line_metrics = pd.concat([line_metrics, _stage_ml_metrics(line_raw)], ignore_index=True)
    project_metrics = ge.evaluate_hierarchical_models(
        project,
        lane="project_task",
        category_col="item_category",
        cost_col="observed_cost",
        subcategory_col="item_name_raw",
        channel_col=None,
        group_modes=(("project_held_out", "project_id"), ("vendor_held_out", "vendor_name")),
    )
    project_metrics = pd.concat([project_metrics, ge.evaluate_project_ml(project)], ignore_index=True)
    metrics = pd.concat([line_metrics, project_metrics], ignore_index=True)

    line_intervals = ge.backtest_intervals(
        line,
        lane="line_item",
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col=None,
        group_modes=(("property_held_out", "property_id"), ("vendor_held_out", "vendor_id")),
    )
    project_intervals = ge.backtest_intervals(
        project,
        lane="project_task",
        category_col="item_category",
        cost_col="observed_cost",
        subcategory_col=None,
        channel_col=None,
        group_modes=(("project_held_out", "project_id"), ("vendor_held_out", "vendor_name")),
    )
    intervals = pd.concat([line_intervals, project_intervals], ignore_index=True)

    line_final = ge.fit_final_split_estimator(
        line,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col=None,
    )
    project_final = ge.fit_final_split_estimator(
        project,
        category_col="item_category",
        cost_col="observed_cost",
        subcategory_col=None,
        channel_col=None,
    )

    line_requests = (
        line.groupby(["service_category", "sub_category"], dropna=False)
        .size()
        .reset_index(name="request_cell_rows")
    )
    line_requests["purchase_channel"] = "not_used_by_selected_model"
    line_estimates = ge.estimate_requests(
        line_final,
        line_requests,
        category_col="service_category",
        interval_backtest=line_intervals,
    )
    project_requests = project.groupby("item_category").size().reset_index(name="request_cell_rows")
    project_estimates = ge.estimate_requests(
        project_final,
        project_requests,
        category_col="item_category",
        interval_backtest=project_intervals,
    )
    job_estimates = _job_estimates(jobs)
    inventory = _data_role_inventory(line, project_raw_frame, project, jobs)
    promotion = ge.hard_split_promotion_summary(line_metrics, ge.MODEL_SUBCATEGORY)
    artifact = {
        "generated": date.today().isoformat(),
        "model_version": "governed-median-asymmetric-conformal.v1",
        "line_selected_model": ge.MODEL_SUBCATEGORY,
        "purchase_channel_candidate": "rejected_vendor_holdout",
        "line_item": _artifact(line_final),
        "project_task": _artifact(project_final),
        "confidence_cap": "medium",
        "external_benchmarks_in_training": 0,
        "synthetic_rows_in_training": 0,
    }

    metrics.to_csv(OUTPUT_DIR / "governed_model_metrics.csv", index=False)
    intervals.to_csv(OUTPUT_DIR / "governed_interval_backtests.csv", index=False)
    line_estimates.to_csv(OUTPUT_DIR / "governed_line_item_estimates.csv", index=False)
    project_estimates.to_csv(OUTPUT_DIR / "governed_project_task_estimates.csv", index=False)
    job_estimates.to_csv(OUTPUT_DIR / "governed_job_and_recurring_estimates.csv", index=False)
    inventory.to_csv(OUTPUT_DIR / "governed_data_role_inventory.csv", index=False)
    (OUTPUT_DIR / "governed_estimator_artifact.json").write_text(
        json.dumps(artifact, indent=2) + "\n", encoding="utf-8"
    )
    _write_report(
        metrics, intervals, inventory, promotion, line_estimates, project_estimates, artifact
    )

    print(f"Line labels: {len(line):,}; project-task labels: {len(project):,}")
    print(f"Line candidate: {promotion}")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote generated artifacts under {OUTPUT_DIR}")


if __name__ == "__main__":
    main()

"""Train and evaluate the complete operational-synthetic research estimator suite."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.research.operational_features import (  # noqa: E402
    RESEARCH_MODEL_ROLE,
    load_operational_tables,
)
from realbooks_cost_model.research.synthetic_estimator_suite import (  # noqa: E402
    ResearchTrainingConfig,
    evaluate_research_suite,
    save_research_suite,
    train_research_suite,
)

DEFAULT_INPUT = REPO / "outputs/synthetic/rehab_operations_v1"
DEFAULT_OUTPUT = REPO / "outputs/synthetic/research_estimator_suite_v1"
DEFAULT_REPORT = REPO / "reports/synthetic_research_estimator_suite.md"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--splits", type=int, default=3)
    parser.add_argument("--max-iter", type=int, default=90)
    parser.add_argument("--seed", type=int, default=20260727)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = ResearchTrainingConfig(
        n_splits=args.splits,
        max_iter=args.max_iter,
        seed=args.seed,
    )
    tables = load_operational_tables(args.input)
    evaluation = evaluate_research_suite(tables, config=config)
    suite = train_research_suite(tables, config=config)
    registry_path = save_research_suite(suite, args.output_dir)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    evaluation.metrics.to_csv(args.output_dir / "model_metrics.csv", index=False)
    evaluation.stress_results.to_csv(
        args.output_dir / "stress_scenarios.csv",
        index=False,
    )
    evaluation.split_audit.to_csv(
        args.output_dir / "split_audit.csv",
        index=False,
    )
    summary = _summarize_metrics(evaluation.metrics)
    summary.to_csv(args.output_dir / "metric_summary.csv", index=False)
    _write_report(
        report_path=args.report,
        registry_path=registry_path,
        metrics=evaluation.metrics,
        summary=summary,
        stress=evaluation.stress_results,
        split_audit=evaluation.split_audit,
    )
    print(f"registry={registry_path.relative_to(REPO)}")
    print(f"report={args.report.relative_to(REPO)}")
    print(
        f"models={len(suite.models)} role={RESEARCH_MODEL_ROLE} "
        f"splits={config.n_splits}"
    )


def _summarize_metrics(metrics: pd.DataFrame) -> pd.DataFrame:
    identifiers = {
        "fold_id",
        "test_rows",
        "test_properties",
        "test_projects",
    }
    metric_columns = [
        column
        for column in metrics.select_dtypes(include="number").columns
        if column not in identifiers
    ]
    rows = []
    for model_name, group in metrics.groupby("model_name"):
        for metric in metric_columns:
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            if values.empty:
                continue
            rows.append(
                {
                    "model_name": model_name,
                    "metric": metric,
                    "mean": float(values.mean()),
                    "std_across_splits": float(values.std(ddof=0)),
                    "minimum": float(values.min()),
                    "maximum": float(values.max()),
                    "splits": len(values),
                }
            )
    return pd.DataFrame(rows)


def _write_report(
    *,
    report_path: Path,
    registry_path: Path,
    metrics: pd.DataFrame,
    summary: pd.DataFrame,
    stress: pd.DataFrame,
    split_audit: pd.DataFrame,
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    model_table = pd.DataFrame(
        [
            {
                "model": name,
                "grain": entry["grain"],
                "task": entry["task"],
                "target": entry["target_name"],
                "role": entry["model_role"],
            }
            for name, entry in registry["models"].items()
        ]
    )
    error_summary = summary.loc[
        summary["metric"].isin(
            {
                "weighted_mae",
                "p90_tail_mae",
                "p95_tail_mae",
                "interval_coverage",
                "roc_auc",
                "brier_score",
                "expected_calibration_error",
            }
        )
    ].copy()
    error_summary[["mean", "std_across_splits"]] = error_summary[
        ["mean", "std_across_splits"]
    ].round(4)
    stress_summary = (
        stress.groupby(["model_name", "scenario"], as_index=False)
        .agg(
            finite_prediction_rate=("finite_prediction_rate", "mean"),
            mean_absolute_prediction_change=(
                "mean_absolute_prediction_change",
                "mean",
            ),
            mean_prediction_ratio=("mean_prediction_ratio", "mean"),
        )
        .round(4)
    )
    report = f"""# Synthetic Research Estimator Suite

Status: `{RESEARCH_MODEL_ROLE}`

## Boundary

These models are trained and evaluated only on the frozen operational
simulation. Results are simulation-based engineering evidence, not observed
production accuracy and not a production-promotion gate. The governed pilot
remains `{registry['governed_pilot_baseline']}` and is unchanged.

## Implemented artifacts

{model_table.to_markdown(index=False)}

## Evaluation design

- Property- and project-disjoint fit, calibration, and test partitions.
- Shared operational snapshot and deterministic folds.
- Inverse selection weights on fit, metrics, tail thresholds, and calibration.
- Conditional weighted split-conformal intervals for regression targets.
- P90/P95 high-cost tail error and underestimation diagnostics.
- Probability calibration, Brier/log loss, ROC AUC where applicable.
- Quantity, quote, missing-scope, and labor-composition stress scenarios.
- Synthetic records remain prohibited from the governed pilot.

Split audit:

{split_audit.to_markdown(index=False)}

## Selected simulation metrics

{error_summary.to_markdown(index=False)}

## Stress scenarios

{stress_summary.to_markdown(index=False)}

## Future genuine-data replacement

The model-ready views use stable property/project keys and request-time feature
contracts. When genuine lifecycle records become available, they replace the
synthetic table loader, then the same split, calibration, registry, service,
monitoring, and retraining architecture is rerun. Production promotion still
requires governed real-only validation and an explicit human decision.
"""
    report_path.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()

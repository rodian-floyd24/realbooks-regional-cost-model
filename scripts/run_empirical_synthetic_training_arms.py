"""Run controlled A-E empirical synthetic training-arm experiments.

All model assessment uses repeated property-held-out real rows.  Fold-local
synthetic data are generated from proper-training real rows only.  Synthetic
records never enter calibration, validation, or test partitions.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.evaluation.empirical_synthetic_training_arms import (
    ARM_LABELS,
    EXPERIMENT_VERSION,
    TrainingArmConfig,
    run_training_arm_experiment,
)

REPO = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = REPO / "outputs/canonical_expenses/transactions.csv"
DEFAULT_OUTPUT_DIR = REPO / "outputs/synthetic/training_arms"
DEFAULT_REPORT = REPO / "reports/empirical_synthetic_training_arms.md"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--splits", type=int, default=20)
    parser.add_argument("--synthetic-multiplier", type=float, default=5.0)
    parser.add_argument("--minimum-synthetic-rows", type=int, default=5_000)
    parser.add_argument("--low-synthetic-weight", type=float, default=0.05)
    parser.add_argument("--pretrain-prior-weight", type=float, default=5.0)
    parser.add_argument("--seed", type=int, default=20260727)
    return parser.parse_args()


def _metric_table(summary: pd.DataFrame, metric: str) -> str:
    frame = summary[summary["metric"].eq(metric)][
        ["arm", "mean", "std_across_splits", "median", "p10", "p90"]
    ].copy()
    frame[["mean", "std_across_splits", "median", "p10", "p90"]] = frame[
        ["mean", "std_across_splits", "median", "p10", "p90"]
    ].round(4)
    return frame.to_markdown(index=False)


def _paired_table(paired: pd.DataFrame, metric: str) -> str:
    frame = paired[paired["metric"].eq(metric)][
        [
            "arm",
            "mean_arm_minus_A",
            "median_arm_minus_A",
            "std_arm_minus_A",
            "win_rate_vs_A",
        ]
    ].copy()
    frame[
        [
            "mean_arm_minus_A",
            "median_arm_minus_A",
            "std_arm_minus_A",
            "win_rate_vs_A",
        ]
    ] = frame[
        [
            "mean_arm_minus_A",
            "median_arm_minus_A",
            "std_arm_minus_A",
            "win_rate_vs_A",
        ]
    ].round(4)
    return frame.to_markdown(index=False)


def _segment_pivot(
    summary: pd.DataFrame,
    *,
    segment_type: str,
    metric: str,
) -> str:
    work = summary[summary["segment_type"].eq(segment_type)].copy()
    pivot = work.pivot(index="segment", columns="arm", values=f"{metric}_mean")
    return pivot.reset_index().round(3).to_markdown(index=False)


def _arm_verdicts(paired: pd.DataFrame) -> str:
    lookup = paired.set_index(["arm", "metric"])
    rows = []
    for arm in ("B", "C", "D", "E"):
        failures = []
        for metric, label in (
            ("mae", "MAE"),
            ("median_absolute_error", "median absolute error"),
            ("p90_tail_mae", "P90 tail MAE"),
            ("p90_tail_underestimation_rate", "P90 tail underestimation"),
            ("p95_tail_mae", "P95 tail MAE"),
            ("p95_tail_underestimation_rate", "P95 tail underestimation"),
        ):
            delta = float(lookup.loc[(arm, metric), "mean_arm_minus_A"])
            if delta >= 0:
                failures.append(f"{label} worsens")
        rows.append(
            {
                "arm": arm,
                "research_verdict": (
                    "RETAIN_FOR_FURTHER_REAL_VALIDATION"
                    if not failures
                    else "DO_NOT_PROMOTE"
                ),
                "reason": "; ".join(failures) if failures else "all required error means improve",
            }
        )
    return pd.DataFrame(rows).to_markdown(index=False)


def _write_report(
    *,
    config: TrainingArmConfig,
    results,
    report_path: Path,
) -> None:
    audit = results.fold_audit
    report = f"""# Empirical Synthetic Training Arms

Status: `RESEARCH_ONLY_NOT_PROMOTED`

Experiment: `{EXPERIMENT_VERSION}`

## Scientific contract

- Target: positive billing-event cost, not a whole-project rehab total.
- Features: `service_category` and `sub_category` only.
- Model family: the incumbent hierarchical-median point architecture inside a
  common experimental split/calibration wrapper, with one real-selected
  pooling constant.
- Outer evaluation: {config.n_splits} repeated property-held-out real splits.
- Calibration: the same property-disjoint real calibration partition for all
  arms in each fold.
- Synthetic generation: fold-local and fit only on real proper-training rows.
- Synthetic calibration rows: {int(audit['synthetic_calibration_rows'].sum())}.
- Synthetic outer-test rows: {int(audit['synthetic_outer_test_rows'].sum())}.
- Geography cost effect: zero.
- Evidence tiers and pooling support: real point-fit counts only.
- The 100,000-row all-data synthetic artifact is not used because it was fit
  from the complete canonical table and would leak outer-test distribution
  information. Every fold creates a fresh synthetic sample.

| Arm | Training location data | Role |
|---|---|---|
| A | Real only | Canonical baseline |
| B | Synthetic only | Transfer diagnostic |
| C | Synthetic location pretraining, then real median fine-tuning with a {config.pretrain_prior_weight:g}-row prior | Initialization/prior diagnostic |
| D | Real plus synthetic at weight {config.low_synthetic_weight:g} | Low-weight augmentation |
| E | Real plus full-weight synthetic | Aggressive generator-dominated arm |

The median architecture has no gradient state. Arm C therefore transfers
synthetic cell locations as fixed pseudocount priors and then updates them with
real rows; this is the controlled median-model analogue of pretraining followed
by fine-tuning.

## Overall error across repeated splits

### MAE

{_metric_table(results.overall_summary, 'mae')}

### Median absolute error

{_metric_table(results.overall_summary, 'median_absolute_error')}

### WAPE

{_metric_table(results.overall_summary, 'wape')}

### Underestimation rate

{_metric_table(results.overall_summary, 'underestimation_rate')}

## High-cost tails

P90 and P95 thresholds are computed from each outer real-training fold, never
from its test rows.

### P90 tail MAE

{_metric_table(results.overall_summary, 'p90_tail_mae')}

### P95 tail MAE

{_metric_table(results.overall_summary, 'p95_tail_mae')}

### P90 tail underestimation rate

{_metric_table(results.overall_summary, 'p90_tail_underestimation_rate')}

### P95 tail underestimation rate

{_metric_table(results.overall_summary, 'p95_tail_underestimation_rate')}

## Prediction intervals

Every arm uses signed log split-conformal residuals from the same real-only
calibration rows.

### Coverage

{_metric_table(results.overall_summary, 'interval_coverage')}

### Mean width

{_metric_table(results.overall_summary, 'mean_interval_width')}

## Paired differences from Arm A

Negative error deltas favor the candidate. Win rate is the fraction of
identical folds in which the candidate beats A; coverage wins mean closer to
the {config.coverage_level:.0%} target.

### MAE

{_paired_table(results.paired_comparisons, 'mae')}

### P90 tail MAE

{_paired_table(results.paired_comparisons, 'p90_tail_mae')}

### P90 tail underestimation rate

{_paired_table(results.paired_comparisons, 'p90_tail_underestimation_rate')}

### Interval coverage

{_paired_table(results.paired_comparisons, 'interval_coverage')}

## Research verdict

An arm is not retained when mean MAE, median absolute error, P90 tail MAE, or
P95 tail MAE fails to improve over A. This is a screening rule, not a
production promotion decision.

{_arm_verdicts(results.paired_comparisons)}

## Segmented results

### Mean MAE by service category

Sparse-category means are diagnostic; the private segment summary includes
fold count, mean fold support, and minimum fold support for interpretation.

{_segment_pivot(results.segment_summary, segment_type='service_category', metric='mae')}

### Mean MAE by fold-local real-support evidence tier

{_segment_pivot(results.segment_summary, segment_type='evidence_tier', metric='mae')}

### Mean interval coverage by evidence tier

{_segment_pivot(results.segment_summary, segment_type='evidence_tier', metric='interval_coverage')}

`global_fallback` rows above are latent scientific diagnostics. Production
serving still returns `ABSTAIN_INSUFFICIENT_EVIDENCE` with no validated point
or interval for that tier.

### Mean MAE by training-threshold job-size stratum

{_segment_pivot(results.segment_summary, segment_type='job_size_stratum', metric='mae')}

### Mean interval coverage by job-size stratum

{_segment_pivot(results.segment_summary, segment_type='job_size_stratum', metric='interval_coverage')}

The private aggregate CSV contains every requested error, tail, and interval
metric plus across-split standard deviations for every service category,
evidence tier, and job-size stratum:
`outputs/synthetic/training_arms/segment_summary.csv`.

## Interpretation boundary

This experiment may reject or support synthetic transfer for further research.
It does not authorize production replacement. Any candidate still needs the
existing governed hard-split protocol, tail/calibration non-regression,
offline-to-service equivalence, a new artifact, and an explicit human
promotion decision. The frozen pilot is unchanged.
"""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report.rstrip() + "\n", encoding="utf-8")


def main() -> None:
    args = parse_args()
    raw = pd.read_csv(args.input, dtype={"zip_code": "string"})
    config = TrainingArmConfig(
        n_splits=args.splits,
        synthetic_multiplier=args.synthetic_multiplier,
        minimum_synthetic_rows=args.minimum_synthetic_rows,
        low_synthetic_weight=args.low_synthetic_weight,
        pretrain_prior_weight=args.pretrain_prior_weight,
        seed=args.seed,
    )
    results = run_training_arm_experiment(raw, config=config)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results.fold_audit.to_csv(args.output_dir / "fold_audit.csv", index=False)
    results.predictions.to_csv(
        args.output_dir / "real_holdout_predictions.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )
    results.segment_metrics.to_csv(
        args.output_dir / "segment_metrics.csv",
        index=False,
    )
    results.segment_summary.to_csv(
        args.output_dir / "segment_summary.csv",
        index=False,
    )
    results.overall_summary.to_csv(
        args.output_dir / "overall_summary.csv",
        index=False,
    )
    results.paired_comparisons.to_csv(
        args.output_dir / "paired_comparisons.csv",
        index=False,
    )
    manifest = {
        "experiment_version": EXPERIMENT_VERSION,
        "status": "RESEARCH_ONLY_NOT_PROMOTED",
        "config": config.__dict__,
        "arms": ARM_LABELS,
        "source_real_rows": int(
            results.fold_audit.iloc[0]["outer_train_real_rows"]
            + results.fold_audit.iloc[0]["outer_test_real_rows"]
        ),
        "unique_evaluated_real_rows": int(
            results.predictions["evaluation_row_hash"].nunique()
        ),
        "real_fold_evaluation_rows": int(
            results.predictions[["fold_id", "evaluation_row_hash"]]
            .drop_duplicates()
            .shape[0]
        ),
        "prediction_rows": int(len(results.predictions)),
        "folds": int(results.fold_audit["fold_id"].nunique()),
        "synthetic_calibration_rows": int(
            results.fold_audit["synthetic_calibration_rows"].sum()
        ),
        "synthetic_outer_test_rows": int(
            results.fold_audit["synthetic_outer_test_rows"].sum()
        ),
        "features": list(("service_category", "sub_category")),
        "evaluation": "real held-out only",
        "interval_calibration": "real calibration only",
        "evidence_support": "real point-fit rows only",
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_report(config=config, results=results, report_path=args.report)
    print(f"wrote controlled experiment -> {args.output_dir}")
    print(f"aggregate report -> {args.report}")
    print(
        "synthetic evaluation rows="
        f"{manifest['synthetic_outer_test_rows']}; "
        f"synthetic calibration rows={manifest['synthetic_calibration_rows']}"
    )


if __name__ == "__main__":
    main()

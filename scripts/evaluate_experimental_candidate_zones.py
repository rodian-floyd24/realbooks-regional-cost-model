#!/usr/bin/env python3
"""CLI: construct and honestly evaluate experimental cluster-built candidate zones.

Additive, opt-in experiment (ADR 0003). Residual clustering is the primary
method: zones are rebuilt inside each training fold and scored on the held-out
fold with the existing repeated-split protocol (100 splits, test 0.20, seed 42,
min_support 5, k 25, MAE-primary with log-MAE, paired improvement, bootstrap
95% CIs). Cost-behavior clusters are also reported, descriptive-only.

The default resolver path is untouched. A null result (nothing clears the
unchanged promotion bar) is a valid, reportable outcome — this script reports
it plainly rather than tuning until something passes.

Example:
    python scripts/evaluate_experimental_candidate_zones.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation import statistical_validation as sv  # noqa: E402
from realbooks_cost_model.geo import experimental_candidate_zones as ecz  # noqa: E402

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS)
    parser.add_argument("--splits", type=int, default=sv.DEFAULT_SPLITS)
    parser.add_argument("--test-size", type=float, default=sv.DEFAULT_TEST_SIZE)
    parser.add_argument("--random-seed", type=int, default=sv.DEFAULT_SEED)
    parser.add_argument("--min-support", type=int, default=sv.DEFAULT_MIN_SUPPORT)
    parser.add_argument("--k", type=int, default=sv.DEFAULT_K)
    parser.add_argument("--bootstrap", type=int, default=sv.DEFAULT_BOOTSTRAP)
    parser.add_argument("--support-floor", type=int, default=sv.MIN_TRAIN_SUPPORT,
                        help="Support floor for constructed clusters.")
    parser.add_argument("--max-clusters", type=int, default=4)
    parser.add_argument("--categories", nargs="*", default=list(ecz.DEFAULT_CLUSTER_CATEGORIES),
                        help="High-support categories eligible for clustering; all others route to baseline.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    return parser


def _md_table(df, columns, floatfmt: int = 2) -> str:
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, sep]
    for _, row in df.iterrows():
        cells = []
        for col in columns:
            value = row.get(col)
            if isinstance(value, float):
                cells.append("n/a" if value != value else f"{value:.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    config = sv.ValidationConfig(
        n_splits=args.splits, test_size=args.test_size, seed=args.random_seed,
        k=args.k, min_support=args.min_support, n_bootstrap=args.bootstrap,
    )

    try:
        df = sv.load_validation_transactions(transactions_path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Full-data construction (descriptive artifacts: mapping + support flags).
    constructed = ecz.construct_residual_candidate_zones(
        df,
        categories=args.categories,
        support_floor=args.support_floor,
        max_clusters=args.max_clusters,
    )
    cost_behavior = ecz.construct_cost_behavior_clusters(
        df, support_floor=args.support_floor, max_clusters=args.max_clusters
    )

    # Honest evaluation: zones rebuilt per training fold, scored out-of-sample.
    result = ecz.evaluate_residual_candidate_zones(
        df,
        config=config,
        categories=args.categories,
        support_floor=args.support_floor,
        max_clusters=args.max_clusters,
    )

    paths = {
        "mapping": output_dir / "experimental_candidate_zones_mapping.csv",
        "support": output_dir / "experimental_candidate_zones_support.csv",
        "cost_behavior": output_dir / "experimental_cost_behavior_clusters.csv",
        "overall": output_dir / "experimental_candidate_zones_overall.csv",
        "by_category": output_dir / "experimental_candidate_zones_by_category.csv",
        "by_zone": output_dir / "experimental_candidate_zones_by_zone.csv",
        "per_split": output_dir / "experimental_candidate_zones_per_split.csv",
    }
    constructed.mapping.to_csv(paths["mapping"], index=False)
    constructed.support.to_csv(paths["support"], index=False)
    cost_behavior.to_csv(paths["cost_behavior"], index=False)
    result.overall.to_csv(paths["overall"], index=False)
    result.by_category.to_csv(paths["by_category"], index=False)
    result.by_zone.to_csv(paths["by_zone"], index=False)
    result.per_split.to_csv(paths["per_split"], index=False)

    candidate_rows = result.by_zone[
        (result.by_zone["model_name"] != sv.MODEL_CATEGORY)
        & (result.by_zone["candidate_zone"] != "UNZONED")
    ]
    n_pending = int((candidate_rows["validation_status"] == sv.STATUS_PENDING_REVIEW).sum())
    null_result = n_pending == 0

    summary_path = output_dir / "experimental_candidate_zones_summary.md"
    lines = [
        "# Experimental Cluster-Built Candidate Zones — Evaluation (ADR 0003)",
        "",
        f"Run: `python scripts/evaluate_experimental_candidate_zones.py --transactions {args.transactions} "
        f"--splits {args.splits} --test-size {args.test_size} --random-seed {args.random_seed} "
        f"--min-support {args.min_support} --k {args.k} --support-floor {args.support_floor} "
        f"--max-clusters {args.max_clusters}`",
        "",
        "All constructed zones are **experimental and non-canonical**. The default resolver path is "
        "unchanged. The promotion bar is the existing one, unchanged; the strongest automated status "
        "is `meets_statistical_criteria_pending_review` — never `validated`. Learning `k` is a named "
        "separate future experiment (ADR 0003).",
        "",
        "## Headline result",
        "",
    ]
    if null_result:
        lines += [
            "**Null result.** No constructed candidate zone segment met all statistical criteria "
            f"(≥{sv.MIN_EVAL_OBS} held-out obs, avg support ≥{sv.MIN_TRAIN_SUPPORT}, "
            f"≥{sv.MIN_MAE_IMPROVEMENT_PCT:.0f}% MAE improvement, improvement in "
            f"≥{sv.MIN_PCT_SPLITS_IMPROVED:.0f}% of splits, bootstrap 95% CI > 0). "
            "Clustered zones remain experimental and must not influence default pricing. "
            "The service-category baseline remains the strongest conservative method.",
        ]
    else:
        lines += [
            f"{n_pending} candidate zone segment(s) reached `{sv.STATUS_PENDING_REVIEW}`. "
            "This is **not** validation: human review by Aaron, Michael, and Olga is required "
            "before any promotion decision (ADR 0003).",
        ]
    scope_conf = [w for w in result.warnings if "scope" in w.lower()]
    lines += [
        "",
        "## Scope confound (stated explicitly)",
        "",
        (scope_conf[0].split(": ", 1)[-1] if scope_conf else
         "Numeric scope proxies were available and regressed out before clustering."),
        "",
        "## Out-of-scope categories (routed to the service-category baseline)",
        "",
        ", ".join(constructed.out_of_scope_categories) or "none",
        "",
        "## Overall (repeated-split, out-of-sample)",
        "",
        _md_table(result.overall,
                  ["model_name", "n_rows", "mae", "log_mae", "mae_improvement_pct_vs_category",
                   "pct_splits_improved", "bootstrap_ci_low", "bootstrap_ci_high", "validation_status"]),
        "",
        "## By candidate zone",
        "",
        _md_table(result.by_zone[result.by_zone["model_name"] != sv.MODEL_CATEGORY],
                  ["candidate_zone", "model_name", "n_rows", "mae", "log_mae",
                   "mae_improvement_pct_vs_category", "pct_splits_improved",
                   "bootstrap_ci_low", "bootstrap_ci_high", "avg_support_count", "validation_status"]),
        "",
        "## By category",
        "",
        _md_table(result.by_category[result.by_category["model_name"] != sv.MODEL_CATEGORY],
                  ["service_category", "model_name", "n_rows", "mae", "log_mae",
                   "mae_improvement_pct_vs_category", "bootstrap_ci_low", "bootstrap_ci_high",
                   "validation_status"]),
        "",
        "## Full-data constructed zones (descriptive snapshot)",
        "",
        _md_table(constructed.support,
                  ["service_category", "candidate_zone", "n_zips", "support_count",
                   "sparsity_flag", "validation_status"]),
        "",
        "Cost-behavior clusters are descriptive-only "
        "(`experimental_cost_behavior_clusters.csv`); they are not promotion candidates.",
        "",
    ]
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("Experimental candidate-zone evaluation complete. Reports written:")
    print(f"  - {summary_path}")
    for path in paths.values():
        print(f"  - {path}")
    if null_result:
        print("\nHEADLINE: null result — nothing clears the unchanged promotion bar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

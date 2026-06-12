#!/usr/bin/env python3
"""CLI: evaluate geography before and after job-scope residualization.

Additive evaluation layer (ADR 0004). Uses the canonical shared residualizer
(`evaluation.scope_residualization`) on the existing repeated-split protocol:
same splits, seed, and test size; MAE-primary with log-MAE; paired per-row
improvement; bootstrap 95% CIs. It does not change any estimator, resolver,
or app behavior, and it does not alter the promotion criteria.

Honest-reporting note: when the cleaned data carries no numeric scope fields
(the current K5 2023 situation), the residual workflow is a clean no-op and the
report says so explicitly — geography-on-residual equals geography-on-raw.

Example:
    python scripts/evaluate_scope_residual_geography.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation import scope_residualization as sr  # noqa: E402
from realbooks_cost_model.evaluation import statistical_validation as sv  # noqa: E402

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS,
                        help="Cleaned transactions CSV (no raw private workbooks).")
    parser.add_argument("--splits", type=int, default=sv.DEFAULT_SPLITS)
    parser.add_argument("--test-size", type=float, default=sv.DEFAULT_TEST_SIZE)
    parser.add_argument("--random-seed", type=int, default=sv.DEFAULT_SEED)
    parser.add_argument("--min-support", type=int, default=sv.DEFAULT_MIN_SUPPORT)
    parser.add_argument("--k", type=int, default=sv.DEFAULT_K)
    parser.add_argument("--bootstrap", type=int, default=sv.DEFAULT_BOOTSTRAP)
    parser.add_argument("--scope-columns", nargs="*", default=list(sr.NUMERIC_SCOPE_PROXY_COLUMNS),
                        help="Numeric scope proxy columns to consider (private fields rejected).")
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
        result = sr.evaluate_geography_before_after(
            df, config=config, scope_columns=tuple(args.scope_columns)
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    overall_path = output_dir / "scope_residual_geography_overall.csv"
    by_category_path = output_dir / "scope_residual_geography_by_category.csv"
    per_split_path = output_dir / "scope_residual_geography_per_split.csv"
    result.overall.to_csv(overall_path, index=False)
    result.by_category.to_csv(by_category_path, index=False)
    result.per_split.to_csv(per_split_path, index=False)

    summary_path = output_dir / "scope_residual_geography_summary.md"
    noop = not result.scope_adjustment_active
    lines = [
        "# Scope-Residual Geography Evaluation (ADR 0004)",
        "",
        f"Run: `python scripts/evaluate_scope_residual_geography.py --transactions {args.transactions} "
        f"--splits {args.splits} --test-size {args.test_size} --random-seed {args.random_seed} "
        f"--min-support {args.min_support} --k {args.k}`",
        "",
        "Protocol: existing repeated-split harness (identical splits/seed/test size for both phases), "
        "MAE-primary with log-MAE, paired per-row improvement vs the phase baseline, bootstrap 95% CIs. "
        "Promotion bar unchanged; the strongest automated status is "
        "`meets_statistical_criteria_pending_review` — never `validated`.",
        "",
        "## Scope-data availability (honest statement)",
        "",
    ]
    if noop:
        lines += [
            "**No usable numeric job-scope field exists in this dataset.** The scope baseline reduces "
            "exactly to the service-category median, so the residual workflow ran as a clean no-op: "
            "geography-on-residual is identical to geography-on-raw. This run validates the "
            "infrastructure; it cannot demonstrate scope-residual lift on real data until scope "
            "fields are collected (re-evaluation trigger: **Scope-Coverage 30% Recheck**, ADR 0004). "
            "Scope confounding remains, especially for `contractor_labor` and `repairs_maintenance`.",
        ]
    else:
        lines += [
            f"Scope adjustment was active using columns: {', '.join(result.scope_columns_used)}. "
            "Residual geographic effect below is measured against the scope baseline, "
            "not the raw-cost baseline.",
        ]
    lines += [
        "",
        "## Overall results (before = raw cost, after = scope residuals)",
        "",
        _md_table(
            result.overall,
            ["model_name", "phase", "n_rows", "mae", "log_mae",
             "mae_improvement_pct_vs_baseline", "pct_splits_improved",
             "bootstrap_ci_low", "bootstrap_ci_high", "validation_status"],
        ),
        "",
        "## By service category",
        "",
        _md_table(
            result.by_category,
            ["service_category", "model_name", "phase", "n_rows", "mae", "log_mae",
             "mae_improvement_pct_vs_baseline", "bootstrap_ci_low", "bootstrap_ci_high",
             "validation_status"],
        ),
        "",
        "## Warnings",
        "",
    ]
    lines += [f"- {w}" for w in result.warnings] or ["- none"]
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("Scope-residual geography evaluation complete. Reports written:")
    for path in (summary_path, overall_path, by_category_path, per_split_path):
        print(f"  - {path}")
    if noop:
        print("\nNOTE: no numeric scope fields in the data — residual pass was a documented no-op.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

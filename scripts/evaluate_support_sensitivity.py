#!/usr/bin/env python3
"""CLI: k / min-support sensitivity sweep for the geographic evaluation layer.

Sweeps credibility prior k over {10, 25, 50} and uniform min-support over
{5, 10, 25} (defaults) inside the additive evaluation framework and reports
MAE, coverage, fallback-tier distribution, and credibility-label distribution
per setting, plus whether the qualitative geography conclusion is stable.

The canonical resolver's per-level thresholds (zip=10, zone=15, county=20,
cbsa=25, state=30) are NOT modified; this is evaluation-only.

Examples
--------
    python scripts/evaluate_support_sensitivity.py
    python scripts/evaluate_support_sensitivity.py \
        --k-values 10 25 50 --min-support-values 5 10 25 --splits 30
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation.statistical_validation import (  # noqa: E402
    load_validation_transactions,
)
from realbooks_cost_model.evaluation.support_sensitivity import (  # noqa: E402
    DEFAULT_K_VALUES,
    DEFAULT_MIN_SUPPORT_VALUES,
    SensitivityConfig,
    run_support_sensitivity,
    write_sensitivity_csvs,
    write_sensitivity_summary,
)

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS,
                        help="Path to the cleaned transactions CSV (no raw private workbooks).")
    parser.add_argument("--k-values", type=int, nargs="+", default=list(DEFAULT_K_VALUES),
                        help="Credibility prior k values to sweep.")
    parser.add_argument("--min-support-values", type=int, nargs="+", default=list(DEFAULT_MIN_SUPPORT_VALUES),
                        help="Uniform min-support thresholds to sweep (evaluation layer only).")
    parser.add_argument("--splits", type=int, default=30, help="Repeated splits per setting.")
    parser.add_argument("--test-size", type=float, default=0.20, help="Held-out test fraction.")
    parser.add_argument("--random-seed", type=int, default=42, help="Random seed.")
    parser.add_argument("--bootstrap", type=int, default=500, help="Bootstrap resamples for the 95% CI.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Directory for report outputs.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0.0 < args.test_size < 1.0:
        print("error: --test-size must be between 0 and 1.", file=sys.stderr)
        return 2
    if any(v < 1 for v in args.k_values + args.min_support_values):
        print("error: k and min-support values must be >= 1.", file=sys.stderr)
        return 2

    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    config = SensitivityConfig(
        k_values=tuple(args.k_values), min_support_values=tuple(args.min_support_values),
        n_splits=args.splits, test_size=args.test_size, seed=args.random_seed,
        n_bootstrap=args.bootstrap,
    )
    run_command = (
        f"python scripts/evaluate_support_sensitivity.py --transactions {args.transactions} "
        f"--k-values {' '.join(map(str, args.k_values))} "
        f"--min-support-values {' '.join(map(str, args.min_support_values))} "
        f"--splits {args.splits} --random-seed {args.random_seed}"
    )

    try:
        df = load_validation_transactions(transactions_path)
        result = run_support_sensitivity(df, config)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    paths = write_sensitivity_csvs(result, output_dir)
    paths["summary"] = write_sensitivity_summary(result, output_dir, run_command=run_command)

    print("Support sensitivity sweep complete. Reports written:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")
    print(f"\nConclusion stable across settings: {result.conclusion_stable}")
    print(result.conclusion)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

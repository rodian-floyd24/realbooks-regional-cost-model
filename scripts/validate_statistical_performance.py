#!/usr/bin/env python3
"""CLI: validate whether geography improves out-of-sample cost prediction.

Additive validation layer. Compares a conservative service-category median
baseline against geographic-fallback and credibility-weighted geographic models
using repeated out-of-sample splits, and writes demo-safe reports under
``reports/``. It does not change any estimator, resolver, or app behavior.

Examples
--------
    python scripts/validate_statistical_performance.py
    python scripts/validate_statistical_performance.py \
        --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
        --splits 100 --test-size 0.20 --random-seed 42
    python scripts/validate_statistical_performance.py \
        --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
        --splits 200 --test-size 0.25 --min-support 25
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
    DEFAULT_BOOTSTRAP,
    DEFAULT_K,
    DEFAULT_MIN_SUPPORT,
    DEFAULT_SEED,
    DEFAULT_SPLITS,
    DEFAULT_TEST_SIZE,
    ValidationConfig,
    run_and_write,
)

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS,
                        help="Path to the cleaned transactions CSV (no raw private workbooks).")
    parser.add_argument("--splits", type=int, default=DEFAULT_SPLITS, help="Number of repeated splits.")
    parser.add_argument("--test-size", type=float, default=DEFAULT_TEST_SIZE, help="Held-out test fraction.")
    parser.add_argument("--random-seed", type=int, default=DEFAULT_SEED, help="Random seed.")
    parser.add_argument("--min-support", type=int, default=DEFAULT_MIN_SUPPORT,
                        help="Minimum training rows for a geography tier to be selected.")
    parser.add_argument("--k", type=int, default=DEFAULT_K, help="Credibility engineering prior (w=n/(n+k)).")
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP, help="Bootstrap resamples for the 95%% CI.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Directory for report outputs.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0.0 < args.test_size < 1.0:
        print("error: --test-size must be between 0 and 1.", file=sys.stderr)
        return 2
    if args.splits < 1:
        print("error: --splits must be >= 1.", file=sys.stderr)
        return 2

    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    config = ValidationConfig(
        n_splits=args.splits, test_size=args.test_size, seed=args.random_seed,
        k=args.k, min_support=args.min_support, n_bootstrap=args.bootstrap,
    )
    run_command = (
        f"python scripts/validate_statistical_performance.py --transactions {args.transactions} "
        f"--splits {args.splits} --test-size {args.test_size} --random-seed {args.random_seed} "
        f"--min-support {args.min_support} --k {args.k}"
    )

    try:
        paths = run_and_write(transactions_path, config, output_dir, run_command=run_command)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print("Statistical validation complete. Reports written:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")
    print("\nSee statistical_validation_summary.md for the headline conclusion (demo-safe).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

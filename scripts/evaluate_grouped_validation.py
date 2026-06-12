#!/usr/bin/env python3
"""CLI: grouped out-of-sample validation by property, vendor, time, and ZIP.

Additive evaluation layer. Holds out entire properties/vendors/time periods/
ZIPs (instead of only random rows) and compares the service-category baseline,
the additive service-subcategory baseline, the geographic fallback mirror, and
the experimental credibility-weighted model. Writes demo-safe reports under
``reports/``. No estimator, resolver, zone mapping, or demo behavior changes.

Examples
--------
    python scripts/evaluate_grouped_validation.py
    python scripts/evaluate_grouped_validation.py \
        --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
        --folds 5 --k 25 --min-support 5 --random-seed 42
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation.grouped_validation import (  # noqa: E402
    GroupedValidationConfig,
    run_grouped_validation,
    write_grouped_validation_csvs,
    write_grouped_validation_summary,
)
from realbooks_cost_model.evaluation.statistical_validation import (  # noqa: E402
    load_validation_transactions,
)

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS,
                        help="Path to the cleaned transactions CSV (no raw private workbooks).")
    parser.add_argument("--folds", type=int, default=5, help="Grouped K-fold fold count.")
    parser.add_argument("--random-splits", type=int, default=20,
                        help="Random 80/20 splits run alongside for the optimism-gap comparison.")
    parser.add_argument("--test-size", type=float, default=0.20, help="Test fraction for the random mode.")
    parser.add_argument("--time-train-fraction", type=float, default=0.75,
                        help="Fraction of dated rows (chronological) used for time-held-out training.")
    parser.add_argument("--k", type=int, default=25, help="Credibility engineering prior (w=n/(n+k)).")
    parser.add_argument("--min-support", type=int, default=5,
                        help="Minimum training rows for a geography tier to be selected.")
    parser.add_argument("--random-seed", type=int, default=42, help="Random seed.")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Directory for report outputs.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0.0 < args.test_size < 1.0 or not 0.0 < args.time_train_fraction < 1.0:
        print("error: fractions must be between 0 and 1.", file=sys.stderr)
        return 2

    transactions_path = Path(args.transactions)
    if not transactions_path.is_absolute():
        transactions_path = PROJECT_ROOT / transactions_path
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    config = GroupedValidationConfig(
        seed=args.random_seed, k=args.k, min_support=args.min_support,
        n_folds=args.folds, n_random_splits=args.random_splits,
        test_size=args.test_size, time_train_fraction=args.time_train_fraction,
    )
    run_command = (
        f"python scripts/evaluate_grouped_validation.py --transactions {args.transactions} "
        f"--folds {args.folds} --k {args.k} --min-support {args.min_support} "
        f"--random-seed {args.random_seed}"
    )

    try:
        df = load_validation_transactions(transactions_path)
        result = run_grouped_validation(df, config)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    paths = write_grouped_validation_csvs(result, output_dir)
    paths["summary"] = write_grouped_validation_summary(result, output_dir, run_command=run_command)

    print("Grouped validation complete. Reports written:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")
    for warning in result.warnings:
        print(f"  warning: {warning}")
    print("\nSee grouped_validation_summary.md for the headline comparison (demo-safe).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

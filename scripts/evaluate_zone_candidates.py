#!/usr/bin/env python3
"""CLI: evidence-based ZIP -> zone vocabulary candidate evaluation (additive).

Compares candidate ZIP -> zone vocabularies (existing provisional four-zone set,
existing coarse static set, a revised human-designed market-zone candidate, and
optional diagnostic clusters) against the conservative service-category median
baseline using repeated out-of-sample validation. Writes demo-safe reports under
``reports/``. Changes no existing zone mapping, estimator, resolver, or demo.

Examples
--------
    python scripts/evaluate_zone_candidates.py
    python scripts/evaluate_zone_candidates.py \
        --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
        --splits 100 --test-size 0.20 --random-seed 42
    python scripts/evaluate_zone_candidates.py --no-diagnostic-clusters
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
)
from realbooks_cost_model.geo.zone_design import run_and_write_zone_study  # noqa: E402

DEFAULT_TRANSACTIONS = "data/processed/k5_2023_historical_transactions_cleaned.csv"
DEFAULT_OUTPUT_DIR = "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", default=DEFAULT_TRANSACTIONS,
                        help="Path to the cleaned transactions CSV (no raw private workbooks).")
    parser.add_argument("--splits", type=int, default=DEFAULT_SPLITS)
    parser.add_argument("--test-size", type=float, default=DEFAULT_TEST_SIZE)
    parser.add_argument("--random-seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--min-support", type=int, default=DEFAULT_MIN_SUPPORT,
                        help="Minimum training rows for a zone cell to be selected.")
    parser.add_argument("--k", type=int, default=DEFAULT_K, help="Credibility engineering prior (w=n/(n+k)).")
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP)
    parser.add_argument("--no-diagnostic-clusters", action="store_true",
                        help="Skip experimental Candidate D (diagnostic clusters).")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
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

    config = ValidationConfig(n_splits=args.splits, test_size=args.test_size, seed=args.random_seed,
                              k=args.k, min_support=args.min_support, n_bootstrap=args.bootstrap)
    run_command = (
        f"python scripts/evaluate_zone_candidates.py --transactions {args.transactions} "
        f"--splits {args.splits} --test-size {args.test_size} --random-seed {args.random_seed} "
        f"--min-support {args.min_support} --k {args.k}"
        + (" --no-diagnostic-clusters" if args.no_diagnostic_clusters else "")
    )

    try:
        paths = run_and_write_zone_study(
            transactions_path, config, output_dir,
            include_diagnostic=not args.no_diagnostic_clusters, run_command=run_command)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print("Zone-candidate evaluation complete. Reports written:")
    for name, path in paths.items():
        print(f"  - {name}: {path}")
    print("\nSee zone_candidate_evaluation_summary.md for the conservative recommendation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

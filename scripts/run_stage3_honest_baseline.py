"""Run Stage 3 v2 honest log-cost baselines."""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.evaluation import stage3_honest_baseline as s3


DEFAULT_INPUT = "outputs/canonical_expenses/transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--random-splits", type=int, default=20)
    parser.add_argument("--bootstrap", type=int, default=500)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s3.run_stage3(
        df,
        s3.Stage3Config(n_random_splits=args.random_splits, n_bootstrap=args.bootstrap),
    )
    path = s3.write_stage3_report(result, args.output_dir)
    print(f"Stage 3: {result.n_rows} rows; modes={sorted(result.by_mode_model['mode'].unique())}")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()


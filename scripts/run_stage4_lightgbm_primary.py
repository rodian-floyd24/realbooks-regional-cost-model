"""Run Stage 4 v2 LightGBM primary-model promotion test."""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.evaluation import stage4_lightgbm_primary as s4


DEFAULT_INPUT = "outputs/canonical_expenses/transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--random-splits", type=int, default=20)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    config = s4.Stage4Config(
        stage3_config=s4.s3.Stage3Config(n_random_splits=args.random_splits, n_bootstrap=300)
    )
    result = s4.run_stage4(df, config)
    path = s4.write_stage4_report(result, args.output_dir)
    print(f"Stage 4: {result.n_rows} rows; verdict={result.verdict}; promoted={result.promoted}")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()


"""Stage 3 — fit conditional & time-aware intervals; emit report + §5 artifact.

Run:  PYTHONPATH=src python scripts/run_stage3_conditional_intervals.py
"""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.modeling import conditional_intervals as s3

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s3.run_stage3(df)
    paths = s3.write_stage3_report(result, args.output_dir)
    print(
        f"Stage 3: coverage={result.overall_coverage:.4f}; levels={sorted(result.levels_used)}; "
        f"flag={result.artifact.exchangeability_flag}; promotable={result.promotion.promotable}"
    )
    for name, path in paths.items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()

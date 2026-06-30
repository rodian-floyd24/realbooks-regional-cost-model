"""Stage 1 — run the honest baseline under hard splits and write the report.

Run:  PYTHONPATH=src python scripts/run_stage1_baseline.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from realbooks_cost_model.evaluation import stage1_baseline as s1

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s1.run_stage1(df)
    path = s1.write_stage1_report(result, args.output_dir)
    print(f"Stage 1: {result.n_rows} rows; modes={sorted(result.by_mode['mode'])}")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

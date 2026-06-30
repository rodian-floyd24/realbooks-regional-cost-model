"""Stage 2 — fit provisional marginal intervals and emit report + §5 artifact.

Run:  PYTHONPATH=src python scripts/run_stage2_provisional_intervals.py
"""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.modeling import provisional_intervals as s2

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s2.run_stage2(df)
    paths = s2.write_stage2_report(result, args.output_dir)
    print(
        f"Stage 2: coverage={result.overall_coverage:.4f} (nominal {result.coverage_level}); "
        f"flag={result.artifact.exchangeability_flag}; label={result.artifact.label}"
    )
    for name, path in paths.items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()

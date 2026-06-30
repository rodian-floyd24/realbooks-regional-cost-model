"""Stage 4 — benchmark fusion: emit fused estimates + reconciliation residuals.

Run:  PYTHONPATH=src python scripts/run_stage4_benchmark_fusion.py
"""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.modeling import benchmark_fusion as s4

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--no-benchmarks", action="store_true", help="run with benchmarks removed")
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s4.run_stage4(df, benchmark_path=None if args.no_benchmarks else s4.DEFAULT_BENCHMARK_PATH)
    paths = s4.write_stage4_report(result, args.output_dir)
    print(f"Stage 4: benchmarks_used={result.benchmarks_used}; scopes={len(result.fused_by_scope)}")
    for name, path in paths.items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()

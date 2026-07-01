"""Stage 6 — geography×labor interaction test + power report; emit ADR evidence.

Run:  PYTHONPATH=src python scripts/run_stage6_interaction.py
"""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.evaluation import stage6_interaction as s6

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    result = s6.run_stage6(df)
    path = s6.write_stage6_report(result, args.output_dir)
    print(f"Stage 6: verdict={result.verdict}; adr_finalized={result.adr_finalized}; MDE={result.power['mde']}")
    if result.reevaluation_trigger:
        print(f"  re-evaluation trigger: {result.reevaluation_trigger}")
    print(f"  wrote {path}")


if __name__ == "__main__":
    main()

"""Stage 5 — build geography mechanisms (availability-gated); emit profile report.

Run:  PYTHONPATH=src python scripts/run_stage5_geography_mechanisms.py
"""

from __future__ import annotations

import argparse

import pandas as pd

from realbooks_cost_model.features import geography_mechanisms as s5

DEFAULT_INPUT = "data/processed/k5_canonical_transactions.csv"
DEFAULT_OUTPUT_DIR = "outputs/reports"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-csv", default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.input_csv, dtype={"zip_code": str})
    registry = s5.build_geography_mechanisms(df)
    paths = s5.write_stage5_report(registry, args.output_dir)
    built = [p.name for p in registry.built_mechanisms()]
    print(f"Stage 5: built={built}; gated={registry.warnings}")
    for name, path in paths.items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()

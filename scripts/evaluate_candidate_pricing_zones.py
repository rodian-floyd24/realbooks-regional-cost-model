#!/usr/bin/env python
"""Evaluate experimental candidate pricing zones and write versioned reports."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from realbooks_cost_model.evaluation.candidate_zone_evaluation import (
    evaluate_candidate_pricing_zones,
    write_candidate_zone_report,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        default="data/processed/k5_2023_historical_transactions_cleaned.csv",
        help="Cleaned transaction CSV. Raw private files are not accepted.",
    )
    parser.add_argument("--output-dir", default="reports/geography")
    parser.add_argument("--candidate-zone-version", default="sarasota_market_v0_1")
    parser.add_argument("--evaluation-version", default="candidate_zone_eval_v0_1")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise FileNotFoundError(
            f"Cleaned transaction CSV not found: {input_path}. "
            "Run the preparation pipeline or pass --input."
        )
    df = pd.read_csv(input_path, dtype={"zip_code": "string"})
    report = evaluate_candidate_pricing_zones(
        df,
        dataset_version=str(input_path),
        candidate_zone_version=args.candidate_zone_version,
        evaluation_version=args.evaluation_version,
    )
    paths = write_candidate_zone_report(report, args.output_dir)
    print(report.conclusion)
    print(f"Markdown report: {paths['markdown']}")
    print(f"JSON report: {paths['json']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

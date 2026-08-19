"""Run one exact-row Insurance costbook reporting calculation."""

from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import sys

import pandas as pd


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.reporting.insurance_costbook import (  # noqa: E402
    ReportingRequest,
    calculate_reporting_value,
    write_reporting_result,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-record-id", required=True)
    parser.add_argument("--quantity", type=Decimal, required=True)
    parser.add_argument("--report-period", required=True)
    parser.add_argument("--costbook-version", required=True)
    parser.add_argument("--expected-unit")
    parser.add_argument("--expected-scope-id")
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(
            "authorized canonical costbook table is missing; run "
            "scripts/build_insurance_costbook_training.py with the private workbook first"
        )
    frame = pd.read_csv(args.input, dtype="string", keep_default_na=False)
    result = calculate_reporting_value(
        frame,
        ReportingRequest(
            source_record_id=args.source_record_id,
            quantity=args.quantity,
            report_period=args.report_period,
            costbook_version=args.costbook_version,
            expected_unit=args.expected_unit,
            expected_scope_id=args.expected_scope_id,
        ),
    )
    write_reporting_result(result, args.output)
    print(
        f"Wrote {args.output} using {result.calculation_version}; "
        f"amount={result.reported_amount:.2f} {result.normalized_unit}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

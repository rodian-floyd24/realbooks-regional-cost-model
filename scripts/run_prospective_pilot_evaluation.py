"""Render the prospective pilot report without mixing retrospective rows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from realbooks_cost_model.data.estimate_requests import EstimateRequestStore
from realbooks_cost_model.evaluation.prospective_pilot import (
    evaluate_prospective_pilot,
)


REPORT_PATH = Path("outputs/reports/positive_billing_prospective_pilot.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--store",
        default="outputs/estimate_requests/estimate_requests.csv",
        help="Read-only estimate-request CSV.",
    )
    parser.add_argument(
        "--output",
        default=str(REPORT_PATH),
        help="Prospective JSON report path.",
    )
    args = parser.parse_args()
    frame = EstimateRequestStore(args.store).load()
    report = evaluate_prospective_pilot(frame)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"status={report['status']} eligible={report['eligible_completed_outcomes']} "
        f"report={output}"
    )


if __name__ == "__main__":
    main()

"""Score frozen property estimates against scope-aligned prospective outcomes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.evaluation.property_operations import (
    DEFAULT_OPERATIONAL_STORE,
    ApprovedContractRecord,
    ContractorBidRecord,
    FinalOutcomeRecord,
    ProspectiveEstimateRecord,
    UserAdjustedBudgetRecord,
    prospective_property_scorecard,
    read_operational_store,
)


DEFAULT_REPORT_PATH = Path(
    "outputs/reports/property_scope_aligned_prospective_pilot.json"
)


def build_report(store_path: str | Path) -> dict[str, object]:
    """Read an operational store without substituting retrospective evidence."""

    path = Path(store_path)
    if not path.is_file():
        return prospective_property_scorecard([], [])
    rows = read_operational_store(path)
    return prospective_property_scorecard(
        (
            ProspectiveEstimateRecord.model_validate(row)
            for row in rows["estimate"]
        ),
        (FinalOutcomeRecord.model_validate(row) for row in rows["outcome"]),
        budgets=(
            UserAdjustedBudgetRecord.model_validate(row)
            for row in rows["budget"]
        ),
        bids=(
            ContractorBidRecord.model_validate(row) for row in rows["bid"]
        ),
        contracts=(
            ApprovedContractRecord.model_validate(row)
            for row in rows["contract"]
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--store",
        default=str(DEFAULT_OPERATIONAL_STORE),
        help="Read-only append-only property operations SQLite store.",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_REPORT_PATH),
        help="Version-separated JSON scorecard path.",
    )
    args = parser.parse_args()
    report = build_report(args.store)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        f"status={report['status']} "
        f"eligible={report['eligible_scope_aligned_outcomes']} report={output}"
    )


if __name__ == "__main__":
    main()

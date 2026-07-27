"""Load simulated lifecycle events into SQLite and verify outcome assembly."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from realbooks_cost_model.research.operational_features import (  # noqa: E402
    load_operational_tables,
)
from realbooks_cost_model.research.operational_store import (  # noqa: E402
    assemble_job_outcomes,
    assemble_project_outcomes,
    lifecycle_events,
    load_operational_simulation_sqlite,
)

DEFAULT_INPUT = REPO / "outputs/synthetic/rehab_operations_v1"
DEFAULT_DATABASE = (
    REPO
    / "outputs/synthetic/research_estimator_suite_v1/operational_simulation.sqlite"
)
DEFAULT_REPORT = (
    REPO
    / "outputs/synthetic/research_estimator_suite_v1/lifecycle_rehearsal.json"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.database.parent.mkdir(parents=True, exist_ok=True)
    args.database.unlink(missing_ok=True)
    tables = load_operational_tables(args.input)
    connection = load_operational_simulation_sqlite(tables, args.database)
    jobs = assemble_job_outcomes(connection)
    projects = assemble_project_outcomes(connection)
    events = lifecycle_events(connection)
    invoice_match = np.allclose(
        jobs["current_invoice_amount"].fillna(0),
        jobs["final_invoice_total"].fillna(0),
        atol=0.001,
    )
    payment_match = np.allclose(
        jobs["assembled_paid_to_date"],
        jobs["amount_paid_to_date"],
        atol=0.001,
    )
    change_match = np.allclose(
        jobs["assembled_approved_change_total"],
        jobs["approved_change_order_total"],
        atol=0.001,
    )
    if not invoice_match or not payment_match or not change_match:
        raise ValueError("assembled lifecycle outcomes do not reconcile")
    report = {
        "synthetic_context": True,
        "job_rows": len(jobs),
        "project_rows": len(projects),
        "lifecycle_events": len(events),
        "invoice_reconciliation": invoice_match,
        "payment_reconciliation": payment_match,
        "change_order_reconciliation": change_match,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    connection.close()
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()

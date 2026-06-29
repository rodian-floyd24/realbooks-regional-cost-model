"""Promote reconciled line items into a provenance-stamped cost frame.

This is the step demo-stabilize's ingestion deliberately stops short of: turning
triaged receipt lines into model-eligible ground truth. The reconciliation ledger
plus the duplicate diagnostics decide which expense lines are duplicates of an
existing K5 charge (withheld) and which are genuine new economic events (promoted
and appended). This module runs that pipeline and stamps the resulting canonical
frame with demo-stabilize's provenance vocabulary.

Every surviving row is an observed RealBooks transaction, so it carries
``source_type=realbooks_transaction`` / ``cost_role=ground_truth_label`` at full
credibility — the only combination the provenance rules allow to be ground truth
(``data/provenance.py``). High-confidence duplicates never enter the frame.
"""
from __future__ import annotations

import pandas as pd

from realbooks_cost_model.data.provenance import (
    CostRole,
    SourceType,
    validate_cost_frame_provenance,
)
from realbooks_cost_model.reconciliation.diagnostics import (
    diagnose_duplicates,
    withheld_duplicate_ids,
)
from realbooks_cost_model.reconciliation.expense_reconciliation import (
    build_canonical_transactions,
    build_reconciliation_ledger,
)


def stamp_realbooks_provenance(canonical: pd.DataFrame) -> pd.DataFrame:
    """Stamp every canonical row as observed RealBooks ground truth."""
    out = canonical.copy()
    out["source_type"] = SourceType.REALBOOKS_TRANSACTION.value
    out["cost_role"] = CostRole.GROUND_TRUTH_LABEL.value
    out["credibility_weight"] = 1.0
    out["observed_or_benchmark"] = "observed"
    return out


def reconcile_and_promote(
    k5: pd.DataFrame, expense: pd.DataFrame, crosswalk: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Reconcile expense lines against K5 and promote them to a cost frame.

    Returns ``(canonical, ledger, diagnostics)``. The canonical frame is
    deduplicated (high-confidence duplicates withheld), provenance-stamped as
    observed RealBooks ground truth, and validated against the provenance rules.
    """
    ledger = build_reconciliation_ledger(k5, expense, crosswalk)
    diagnostics = diagnose_duplicates(k5, expense, crosswalk, ledger)
    withheld = withheld_duplicate_ids(diagnostics)
    canonical = build_canonical_transactions(k5, expense, ledger, withheld_row_ids=withheld)
    canonical = stamp_realbooks_provenance(canonical)
    validate_cost_frame_provenance(canonical, target_column="amount")  # raises on any violation
    return canonical, ledger, diagnostics

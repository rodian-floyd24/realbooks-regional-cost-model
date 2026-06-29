"""End-to-end: receipt-triage table -> reconciled, scope-bearing ground-truth frame.

The whole fold in one call:

    triage audit table
      -> triage_to_expense_rows   (reuse demo-stabilize's parser / PII / provenance)
      -> reconcile_and_promote     (dedup vs K5, withhold duplicates, stamp RealBooks
                                    ground-truth provenance)
      -> to_scope_frame            (expose scope_quantity for the residualizer)

The output is a deduplicated, provenance-validated, scope-bearing cost frame that
demo-stabilize's scope-primary model (the ADR 0004 residualizer and the
``pricing.resolve_price_for_location`` path) can consume as ground truth.
"""
from __future__ import annotations

import pandas as pd

from realbooks_cost_model.reconciliation.promotion import reconcile_and_promote
from realbooks_cost_model.reconciliation.scope_feed import to_scope_frame
from realbooks_cost_model.reconciliation.triage_adapter import triage_to_expense_rows


def triage_to_scope_frame(
    triage: pd.DataFrame, k5: pd.DataFrame, crosswalk: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run the full receipt-triage -> ground-truth scope-frame pipeline.

    Returns ``(scope_frame, ledger, diagnostics)``.
    """
    expense = triage_to_expense_rows(triage)
    canonical, ledger, diagnostics = reconcile_and_promote(k5, expense, crosswalk)
    return to_scope_frame(canonical), ledger, diagnostics

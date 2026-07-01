"""Scope feed: reconciled quantity -> scope_quantity turns ADR 0004 residualizer live."""
import pandas as pd

from realbooks_cost_model.evaluation.scope_residualization import fit_scope_baseline
from realbooks_cost_model.reconciliation.scope_feed import SCOPE_QUANTITY_COLUMN, to_scope_frame


def _frame(with_quantity: bool) -> pd.DataFrame:
    data = {"service_category": ["materials"] * 6, "amount": [100, 200, 300, 400, 500, 600]}
    if with_quantity:
        data["quantity"] = [1, 2, 3, 4, 5, 6]
    return pd.DataFrame(data)


def test_baseline_becomes_scope_adjusted_when_reconciled_quantity_present():
    fed = to_scope_frame(_frame(with_quantity=True))
    assert fed[SCOPE_QUANTITY_COLUMN].notna().sum() >= 3
    baseline = fit_scope_baseline(fed, cost_col="amount", category_col="service_category")
    assert baseline.is_scope_adjusted is True
    assert SCOPE_QUANTITY_COLUMN in baseline.scope_columns


def test_remains_honest_no_op_without_quantity():
    fed = to_scope_frame(_frame(with_quantity=False))
    assert fed[SCOPE_QUANTITY_COLUMN].isna().all()
    baseline = fit_scope_baseline(fed, cost_col="amount", category_col="service_category")
    assert baseline.is_scope_adjusted is False   # reduces to the service-category median

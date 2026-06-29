"""Triage audit table -> reconciliation expense-row adapter."""
import pandas as pd

from realbooks_cost_model.ingestion.schema import empty_row
from realbooks_cost_model.reconciliation.expense_reconciliation import build_reconciliation_ledger
from realbooks_cost_model.reconciliation.triage_adapter import (
    RECON_EXPENSE_COLUMNS,
    triage_to_expense_rows,
)


def _triage() -> pd.DataFrame:
    def row(**kw):
        return {**empty_row(), **kw}
    return pd.DataFrame([
        row(source_file="RENG.json", report_name="RENG", property_label="englewood",
            transaction_date="2023-06-04", merchant="Lowe's", normalized_vendor="lowes",
            raw_category="materials", normalized_cost_category="materials", amount=76.83,
            project_zip="34293", is_return=False, observed_or_benchmark="observed"),
        row(source_file="RENG.json", report_name="RENG", property_label="englewood",
            transaction_date="2023-06-10", merchant="Lowe's", normalized_vendor="lowes",
            raw_category="materials", normalized_cost_category="materials", amount=25.00,
            project_zip="34293", is_return=True, observed_or_benchmark="observed"),
        row(source_file="GUIDE.json", report_name="CostGuide", raw_category="benchmark",
            amount=999.00, observed_or_benchmark="benchmark"),   # firewalled, must be dropped
    ])


def test_adapter_shape_and_observed_only():
    out = triage_to_expense_rows(_triage())
    assert list(out.columns) == RECON_EXPENSE_COLUMNS
    assert len(out) == 2                                  # benchmark row dropped
    assert set(out["property_id"]) == {"englewood"}       # property_label preserved for crosswalk
    assert out.iloc[0]["vendor"] == "lowes" and out.iloc[0]["grain"] == "line_item"
    assert out.iloc[0]["zip_code"] == "34293"             # project_zip, not billing/purchase


def test_return_is_signed_negative_for_refund_diagnostic():
    out = triage_to_expense_rows(_triage())
    ret = out[out["transaction_date"] == "2023-06-10"].iloc[0]
    assert ret["amount"] == -25.00


def test_transaction_id_is_deterministic_and_unique():
    a = triage_to_expense_rows(_triage())["transaction_id"].tolist()
    b = triage_to_expense_rows(_triage())["transaction_id"].tolist()
    assert a == b
    assert all(t.startswith("exp_") for t in a) and len(set(a)) == len(a)


def test_quantity_absent_degrades_to_null():
    # demo-stabilize's triage schema carries no quantity yet -> scope is a no-op.
    assert triage_to_expense_rows(_triage())["quantity"].isna().all()


def test_adapter_output_feeds_reconciliation():
    exp = triage_to_expense_rows(_triage())
    k5 = pd.DataFrame([{"observation_id": "k5_1", "amount": 76.83, "service_category": "materials",
                        "transaction_date": "2023-06-05", "property_id": "prop_eng",
                        "vendor_id": "vendor_lowe_s"}])
    cw = pd.DataFrame([{"property_id": "englewood", "matched_k5_property_id": "prop_eng"}])
    ledger = build_reconciliation_ledger(k5, exp, cw)
    assert len(ledger) == len(exp)                        # every line classified once
    # The $76.83 line one day from the K5 charge resolves as an exact existing match.
    eng = ledger[ledger["expense_amount_cents"] == 7683].iloc[0]
    assert eng["match_status"] == "exact_existing"

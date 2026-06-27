"""Duplicate diagnostics: tax/rounding, split receipt, refund, many-to-one."""
import pandas as pd

from realbooks_cost_model.reconciliation.diagnostics import (
    diagnose_duplicates,
    summarize_diagnostics,
    withheld_duplicate_ids,
)
from realbooks_cost_model.reconciliation.expense_reconciliation import (
    build_canonical_transactions,
    build_reconciliation_ledger,
)


def _row(rid, tid, prop, amt, date, vendor="Misc"):
    return {"report_id": rid, "transaction_id": tid, "property_id": prop, "amount": amt,
            "transaction_date": date, "vendor": vendor, "category": "materials",
            "grain": "line_item", "source_file": f"{rid}.pdf"}


def _frames():
    k5 = pd.DataFrame([
        {"observation_id": "k5_tax", "amount": 107.00, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_tax", "vendor_id": "vendor_lowe_s"},
        {"observation_id": "k5_round", "amount": 50.01, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_round", "vendor_id": "vendor_lowe_s"},
        {"observation_id": "k5_split", "amount": 80.00, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_split", "vendor_id": "vendor_lowe_s"},
        {"observation_id": "k5_m2o", "amount": 200.00, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_m2o", "vendor_id": "vendor_lowe_s"},
    ])
    crosswalk = pd.DataFrame([
        {"property_id": p, "matched_k5_property_id": p}
        for p in ["prop_tax", "prop_round", "prop_split", "prop_m2o", "prop_refund"]
    ])
    expense = pd.DataFrame([
        _row("RTAX", "RTAX-1", "prop_tax", 100.00, "2023-03-12"),      # +7% tax -> 107 == k5_tax
        _row("RRND", "RRND-1", "prop_round", 50.00, "2023-03-12"),     # rounding -> 50.01 == k5_round
        _row("RSPL", "RSPL-1", "prop_split", 30.00, "2023-03-12"),     # 30 + 50 = 80 == k5_split
        _row("RSPL", "RSPL-2", "prop_split", 50.00, "2023-03-13"),
        _row("RREF", "RREF-1", "prop_refund", -25.00, "2023-03-12"),   # refund (negative line)
        _row("RM2O", "RM2O-1", "prop_m2o", 200.00, "2023-03-11", vendor="Lowe's"),  # exact, claims k5_m2o
        _row("RM2O", "RM2O-2", "prop_m2o", 200.00, "2023-03-12", vendor="Lowe's"),  # tie -> probable
    ])
    return k5, expense, crosswalk


def test_diagnostics_detect_each_pattern():
    k5, expense, cw = _frames()
    led = build_reconciliation_ledger(k5, expense, cw)
    diag = diagnose_duplicates(k5, expense, cw, led)
    assert set(diag["diagnostic"]) == {
        "possible_tax_or_rounding_duplicate", "possible_split_receipt",
        "possible_refund", "many_to_one_competition",
    }

    tax = diag[(diag.source_expense_row_id == "RTAX-1")
               & (diag.diagnostic == "possible_tax_or_rounding_duplicate")].iloc[0]
    assert tax["matched_k5_transaction_id"] == "k5_tax"
    assert "7.0%" in tax["detail"]

    split = diag[diag.diagnostic == "possible_split_receipt"]
    assert set(split["source_expense_row_id"]) == {"RSPL-1", "RSPL-2"}
    assert (split["matched_k5_transaction_id"] == "k5_split").all()

    refund = diag[diag.diagnostic == "possible_refund"].iloc[0]
    assert refund["source_expense_row_id"] == "RREF-1"

    m2o = diag[diag.diagnostic == "many_to_one_competition"]
    assert set(m2o["source_expense_row_id"]) == {"RM2O-1", "RM2O-2"}
    assert (m2o["matched_k5_transaction_id"] == "k5_m2o").all()


def test_rounding_match_detected():
    k5, expense, cw = _frames()
    led = build_reconciliation_ledger(k5, expense, cw)
    diag = diagnose_duplicates(k5, expense, cw, led)
    rnd = diag[(diag.source_expense_row_id == "RRND-1")
               & (diag.diagnostic == "possible_tax_or_rounding_duplicate")].iloc[0]
    assert rnd["matched_k5_transaction_id"] == "k5_round"
    assert "rounding" in rnd["detail"]


def test_summarize_diagnostics_counts_rows():
    k5, expense, cw = _frames()
    led = build_reconciliation_ledger(k5, expense, cw)
    summary = summarize_diagnostics(diagnose_duplicates(k5, expense, cw, led))
    assert {"diagnostic", "rows", "expense_dollars"} <= set(summary.columns)
    assert int(summary["rows"].sum()) >= 5


def test_no_false_positive_on_genuinely_new_row():
    k5 = pd.DataFrame([{"observation_id": "k5_x", "amount": 999.00, "service_category": "materials",
                        "transaction_date": "2023-01-01", "property_id": "prop_z", "vendor_id": "v"}])
    cw = pd.DataFrame([{"property_id": "prop_z", "matched_k5_property_id": "prop_z"}])
    expense = pd.DataFrame([_row("R", "R-1", "prop_z", 12.34, "2023-06-01")])
    led = build_reconciliation_ledger(k5, expense, cw)
    assert diagnose_duplicates(k5, expense, cw, led).empty


def test_empty_diagnostics_summary_is_well_formed():
    summary = summarize_diagnostics(pd.DataFrame(columns=["diagnostic", "severity", "expense_amount"]))
    assert list(summary.columns) == ["diagnostic", "severity", "rows", "expense_dollars"]
    assert summary.empty


def test_high_severity_duplicates_are_withheld_from_canonical():
    k5, expense, cw = _frames()
    led = build_reconciliation_ledger(k5, expense, cw)
    diag = diagnose_duplicates(k5, expense, cw, led)

    # tax, rounding, group-sum split, and refund are all high-severity here;
    # many-to-one (matched rows) is low and never withheld.
    withheld = withheld_duplicate_ids(diag)
    assert withheld == {"RTAX-1", "RRND-1", "RSPL-1", "RSPL-2", "RREF-1"}
    assert "RM2O-1" not in withheld and "RM2O-2" not in withheld

    with_withhold = build_canonical_transactions(k5, expense, led, withheld_row_ids=withheld)
    without = build_canonical_transactions(k5, expense, led)
    assert len(without) == len(k5) + 5            # default appends all five new rows
    assert len(with_withhold) == len(k5)          # all five withheld -> none appended
    appended = with_withhold[with_withhold.primary_source == "k5_expense_report"]
    assert appended.empty

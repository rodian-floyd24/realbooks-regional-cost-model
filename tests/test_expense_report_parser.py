"""Expense-report parser: reconciliation, fallback, schema, and training flow."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.pipelines.build_training_dataset import build_training_dataframe

# Import the parser module from scripts/ (not a package).
import importlib.util

REPO_ROOT = os.path.dirname(os.path.dirname(__file__))
_spec = importlib.util.spec_from_file_location(
    "parse_expense_reports", os.path.join(REPO_ROOT, "scripts", "parse_expense_reports.py")
)
per = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(per)

CSV = os.path.join(REPO_ROOT, "data", "processed", "k5_expense_reports_transactions.csv")

LINE_ITEM_REPORT = """   Closed
Expense Report #RTEST001 (Test Prop)                                  $36.00
   Date
 Jan 5, 2023 to Feb 10, 2023
Materials - $36.00
   DATE        MERCHANT                         TOTAL
  Jan 5        Lowe's                      2    $11.00
  Feb 10       The Home Depot              1    $25.00
                                               $36.00
Receipt Thumbnails
ignored receipt 04/13/23 SUBTOTAL $99.99
"""

ITEMIZED_REPORT = """Expense Report #RTEST002 (Itemized Prop)                              $1,000.00
 Jan 1, 2023 to Mar 1, 2023
Maintenance   $1,000.00
   DATE        MERCHANT
  Jan 12       SOS Septic                  4
  Mar 27       SOS Septic                  ?
Receipt Thumbnails
"""

PARTIAL_REPORT = """Expense Report #RTEST003 (Partial) $100.00
 Jan 1, 2023 to Jan 31, 2023
Materials - $100.00
  Jan 5  Lowe's  1  $40.00
Receipt Thumbnails
"""


def test_line_item_report_reconciles_and_emits_line_items():
    parsed = per.parse_report_text(LINE_ITEM_REPORT)
    assert parsed["total"] == 36.00
    assert len(parsed["items"]) == 2
    rows = per.report_to_rows(parsed)
    assert {r["grain"] for r in rows} == {"line_item"}
    assert round(sum(r["amount"] for r in rows), 2) == 36.00
    assert rows[0]["transaction_date"] == "2023-01-05"
    assert rows[0]["category"] == "materials"


def test_itemized_report_falls_back_to_category_aggregates():
    parsed = per.parse_report_text(ITEMIZED_REPORT)
    assert parsed["items"] == []  # no inline amounts
    rows = per.report_to_rows(parsed)
    assert {r["grain"] for r in rows} == {"category_aggregate"}
    assert round(sum(r["amount"] for r in rows), 2) == 1000.00
    assert rows[0]["validation_status"] == "category_aggregated_needs_review"


def test_non_reconciling_line_items_fall_back_not_dropped():
    parsed = per.parse_report_text(PARTIAL_REPORT)
    rows = per.report_to_rows(parsed)
    # Inline items summed to $40 != $100 total -> fall back to category aggregate.
    assert {r["grain"] for r in rows} == {"category_aggregate"}
    assert round(sum(r["amount"] for r in rows), 2) == 100.00


def test_receipt_noise_after_thumbnails_is_ignored():
    parsed = per.parse_report_text(LINE_ITEM_REPORT)
    # The $99.99 receipt line lives after "Receipt Thumbnails" and must not appear.
    assert all(r["amount"] != 99.99 for r in per.report_to_rows(parsed))


# --------------------------------------------------------------------------- #
# Produced dataset (skip if not generated in this environment)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.path.exists(CSV), reason="expense transactions not generated")
def test_dataset_is_internal_truth_with_provenance():
    df = pd.read_csv(CSV, dtype={"zip_code": "string", "property_id": "string"})
    assert (df["source_type"] == "internal_realbooks").all()
    assert (df["source_name"] == "k5_expense_reports").all()
    assert df["eligible_for_training_truth"].all()
    assert not df["eligible_for_geo_validation"].any()
    # Geography is populated only from the authoritative property crosswalk:
    # any present ZIP is a valid 5-digit code, and ambiguous properties stay null
    # (the no-fabrication guarantee is enforced in test_property_geo_crosswalk).
    present = df["zip_code"].dropna().astype(str)
    if len(present):
        assert present.str.match(r"^\d{5}$").all()
    assert df.loc[df["property_id"] == "sarasota", "zip_code"].isna().all()


@pytest.mark.skipif(not os.path.exists(CSV), reason="expense transactions not generated")
def test_dataset_flows_through_training_pipeline():
    from realbooks_cost_model.data.loaders import load_expense_report_transactions

    raw = load_expense_report_transactions(CSV)
    before = round(raw.loc[raw["amount"] >= 0, "amount"].sum(), 2)
    train = build_training_dataframe(raw)
    assert len(train) >= 1
    assert "region_id" in train.columns
    assert round(train["amount"].sum(), 2) == before

"""Promotion: reconcile, withhold duplicates, stamp RealBooks ground-truth provenance."""
import pandas as pd

from realbooks_cost_model.data.provenance import validate_cost_frame_provenance
from realbooks_cost_model.reconciliation.promotion import (
    reconcile_and_promote,
    stamp_realbooks_provenance,
)


def _frames():
    k5 = pd.DataFrame([
        {"observation_id": "k5_split", "amount": 80.00, "service_category": "materials",
         "transaction_date": "2023-03-10", "property_id": "prop_split", "vendor_id": "vendor_lowe_s"},
    ])
    cw = pd.DataFrame([{"property_id": "prop_split", "matched_k5_property_id": "prop_split"}])

    def row(report, tid, amt, date="2023-03-12"):
        return {"report_id": report, "transaction_id": tid, "property_id": "prop_split",
                "amount": amt, "transaction_date": date, "vendor": "Lowe's",
                "category": "materials", "grain": "line_item", "source_file": f"{report}.pdf"}

    expense = pd.DataFrame([
        row("RSPL", "RSPL-1", 30.00), row("RSPL", "RSPL-2", 50.00),  # 30+50=80 -> split (withheld)
        row("RNEW", "RNEW-1", 999.00),                                # genuine new (promoted)
    ])
    return k5, expense, cw


def test_promote_withholds_split_and_appends_only_genuine_new():
    k5, expense, cw = _frames()
    canon, ledger, diag = reconcile_and_promote(k5, expense, cw)
    new = canon[canon["primary_source"] == "k5_expense_report"]
    assert [round(a, 2) for a in new["amount"]] == [999.00]   # split withheld, only new appended
    assert len(canon) == len(k5) + 1


def test_every_row_is_stamped_realbooks_ground_truth():
    canon, _, _ = reconcile_and_promote(*_frames())
    assert (canon["source_type"] == "realbooks_transaction").all()
    assert (canon["cost_role"] == "ground_truth_label").all()
    assert (canon["credibility_weight"] == 1.0).all()
    assert (canon["observed_or_benchmark"] == "observed").all()


def test_promoted_frame_passes_provenance_validation():
    canon, _, _ = reconcile_and_promote(*_frames())
    # Raises on any rule violation; ground_truth_label is legal only for realbooks_transaction.
    validate_cost_frame_provenance(canon, target_column="amount")


def test_stamp_helper_sets_full_credibility_ground_truth():
    stamped = stamp_realbooks_provenance(pd.DataFrame([{"amount": 100.0}]))
    assert stamped.loc[0, "source_type"] == "realbooks_transaction"
    assert stamped.loc[0, "cost_role"] == "ground_truth_label"
    assert stamped.loc[0, "credibility_weight"] == 1.0

"""End-to-end fold: triage table -> reconciled, scope-bearing ground-truth frame."""
import pandas as pd

from realbooks_cost_model.ingestion.schema import empty_row
from realbooks_cost_model.reconciliation.pipeline import triage_to_scope_frame


def _triage() -> pd.DataFrame:
    def row(**kw):
        return {**empty_row(), **kw}
    return pd.DataFrame([
        row(source_file="R.json", report_name="R", property_label="eng",
            transaction_date="2023-06-05", merchant="Lowe's", normalized_vendor="lowes",
            normalized_cost_category="materials", amount=76.83, project_zip="34293",
            observed_or_benchmark="observed"),                       # exact match to K5 -> enriches
        row(source_file="R.json", report_name="R", property_label="eng",
            transaction_date="2023-07-01", merchant="NewCo", normalized_vendor="newco",
            normalized_cost_category="materials", amount=999.00, project_zip="34293",
            observed_or_benchmark="observed"),                       # genuine new -> appended
        row(source_file="GUIDE.json", report_name="G", raw_category="benchmark",
            amount=500.00, observed_or_benchmark="benchmark"),       # firewalled out
    ])


def _k5():
    return pd.DataFrame([{"observation_id": "k5_1", "amount": 76.83, "service_category": "materials",
                          "transaction_date": "2023-06-05", "property_id": "prop_eng",
                          "vendor_id": "vendor_lowe_s"}])


def _crosswalk():
    return pd.DataFrame([{"property_id": "eng", "matched_k5_property_id": "prop_eng"}])


def test_fold_pipeline_end_to_end():
    scope_frame, ledger, diagnostics = triage_to_scope_frame(_triage(), _k5(), _crosswalk())

    # Benchmark cost-guide line is firewalled before reconciliation.
    assert len(ledger) == 2
    # K5 base enriched by the exact match; only the genuine-new line appended.
    new = scope_frame[scope_frame["primary_source"] == "k5_expense_report"]
    assert [round(a, 2) for a in new["amount"]] == [999.00]
    assert len(scope_frame) == len(_k5()) + 1

    # Provenance: observed RealBooks ground truth across the frame.
    assert (scope_frame["source_type"] == "realbooks_transaction").all()
    assert (scope_frame["cost_role"] == "ground_truth_label").all()
    # Scope proxy is present (null today: triage carries no quantity yet).
    assert "scope_quantity" in scope_frame.columns

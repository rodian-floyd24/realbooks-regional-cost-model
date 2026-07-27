"""Guardrails for the public operational-source discovery map."""

from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "data/reference/rehab_operational_source_catalog.csv"


def test_catalog_is_unique_and_prioritizes_realbooks_paid_outcomes():
    frame = pd.read_csv(CATALOG)
    assert frame["source_id"].is_unique
    first = frame.sort_values("acquisition_priority").iloc[0]
    assert first["source_id"] == "future_realbooks_outcomes"
    assert first["final_invoice_or_paid_outcome"] == "Yes"
    assert first["recommended_role"] == "observed_transaction_truth"


def test_public_sources_are_not_mislabeled_as_residential_truth():
    frame = pd.read_csv(CATALOG)
    public = frame.loc[frame["public_access"].eq("public")]
    assert not public.empty
    assert public["source_url"].str.startswith("https://").all()
    assert not public["recommended_role"].eq("observed_transaction_truth").any()
    assert public["key_limitation"].notna().all()


def test_catalog_covers_every_requested_field_family():
    frame = pd.read_csv(CATALOG)
    fields = [
        "final_invoice_or_paid_outcome",
        "stable_project_job_line_ids",
        "quantity_and_unit",
        "work_action",
        "labor_material_components",
        "room_system_physical_scope",
        "finish_quality_tier",
        "quote_invoice_status",
        "start_completion_dates",
        "change_orders_scope_revisions",
        "large_cost_sampling",
    ]
    for field in fields:
        assert field in frame.columns
        assert frame[field].notna().all()

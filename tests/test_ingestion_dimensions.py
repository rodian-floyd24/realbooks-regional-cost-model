"""Ingestion of quantity / unit / room / system through the canonical schema."""
import pandas as pd

from realbooks_cost_model.data.schema import (
    CANONICAL_COLUMNS,
    CanonicalTransaction,
    normalize_transactions,
)
from realbooks_cost_model.reconciliation.expense_reconciliation import (
    build_canonical_transactions,
    build_reconciliation_ledger,
)


def test_canonical_schema_reserves_room_and_system():
    for field in ("quantity", "unit", "unit_cost", "room", "system"):
        assert field in CANONICAL_COLUMNS
    CanonicalTransaction.model_validate(
        {"transaction_id": "t1", "amount": 10.0, "category": "x",
         "room": "kitchen", "system": "plumbing", "unit": "each", "quantity": 2.0}
    )


def test_expense_quantity_ingested_and_unit_cost_derived():
    df = pd.DataFrame([
        {"transaction_id": "e1", "amount": 100.0, "category": "materials", "quantity": 4},
        {"transaction_id": "e2", "amount": 50.0, "category": "materials", "quantity": 0},  # guard /0
    ])
    out = normalize_transactions(df, "expense_reports")
    assert out.loc[0, "quantity"] == 4
    assert out.loc[0, "unit_cost"] == 25.0          # 100 / 4 derived
    assert pd.isna(out.loc[1, "unit_cost"])         # quantity 0 -> not derived


def test_canonical_dataset_maps_cost_unit_and_room():
    df = pd.DataFrame([
        {"canonical_transaction_id": "c1", "amount": 500.0, "service_category": "repairs_maintenance",
         "cost_unit": "total_project", "room": "bath", "system": "plumbing"},
    ])
    out = normalize_transactions(df, "canonical_dataset")
    row = out.iloc[0]
    assert row["unit"] == "total_project"           # cost_unit -> unit
    assert row["room"] == "bath" and row["system"] == "plumbing"


def test_reconciliation_carries_quantity_into_canonical():
    k5 = pd.DataFrame([{"observation_id": "k5_1", "amount": 999.0, "service_category": "materials",
                        "transaction_date": "2023-01-01", "property_id": "prop_a",
                        "vendor_id": "v", "cost_unit": "total_project"}])
    cw = pd.DataFrame([{"property_id": "prop_a", "matched_k5_property_id": "prop_a"}])
    expense = pd.DataFrame([{"report_id": "R", "transaction_id": "R-1", "property_id": "prop_a",
                             "amount": 60.0, "transaction_date": "2023-06-01", "vendor": "Lowe's",
                             "category": "materials", "grain": "line_item", "source_file": "R.pdf",
                             "quantity": 3}])
    led = build_reconciliation_ledger(k5, expense, cw)
    canon = build_canonical_transactions(k5, expense, led)
    new = canon[canon.primary_source == "k5_expense_report"].iloc[0]
    assert new["quantity"] == 3
    # And it survives the adapter into the canonical schema for the estimator.
    normalized = normalize_transactions(canon, "canonical_dataset")
    appended = normalized[normalized["transaction_id"] == "k5exp_R-1"].iloc[0]
    assert appended["quantity"] == 3
    assert appended["unit_cost"] == 20.0            # 60 / 3

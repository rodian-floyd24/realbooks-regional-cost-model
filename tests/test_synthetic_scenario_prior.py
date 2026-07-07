"""Guards for the synthetic scenario-prior lane (ADR 0010)."""
import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("pydantic")

from realbooks_cost_model.synthetic.schemas import (  # noqa: E402
    SyntheticReceiptLineRecord,
    SyntheticTransactionRecord,
    validate_reconciliation,
)

COMMON = dict(
    synthetic_generator_version="v2",
    source_prior_ids="hvac-repair",
    synthetic_seed=1,
)
TXN = dict(
    canonical_transaction_id="SYNTXN-000001",
    amount=100.00,
    service_category="hvac",
    state="FL",
    zip_code="34236",
    metro_area="North Port-Sarasota-Bradenton",
    transaction_date="2024-01-01",
    finish_tier="standard",
    property_complexity="typical",
    generation_tier="gap_fill_florida",
    basis_prior_cost=100.0,
    state_multiplier=1.0,
    **COMMON,
)


def test_cannot_construct_unlabeled_row():
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "synthetic": False})
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "observed_transaction": True})
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "eligible_as_training_observation": True})
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "model_role": "ground_truth_label"})


def test_no_receipt_evidence_fields_exist():
    fields = set(SyntheticTransactionRecord.model_fields) | set(
        SyntheticReceiptLineRecord.model_fields
    )
    assert not fields & {
        "report_id", "source_file", "expense_report_verified", "source_report_ids"
    }


def test_reconciliation_enforced():
    txn = SyntheticTransactionRecord(**TXN)
    good = [
        SyntheticReceiptLineRecord(
            receipt_line_id="SYNLINE-000001-0",
            canonical_transaction_id="SYNTXN-000001",
            line_kind="materials", amount=60.00, service_category="hvac", **COMMON),
        SyntheticReceiptLineRecord(
            receipt_line_id="SYNLINE-000001-1",
            canonical_transaction_id="SYNTXN-000001",
            line_kind="labor", amount=40.00, service_category="hvac", **COMMON),
    ]
    validate_reconciliation([txn], good)
    with pytest.raises(ValueError):
        validate_reconciliation([txn], good[:1])


def test_negative_and_unrounded_amounts_rejected():
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "amount": -5.0})
    with pytest.raises(Exception):
        SyntheticTransactionRecord(**{**TXN, "amount": 10.001})


def test_modeling_contract_rejects_synthetic_source_type():
    from realbooks_cost_model.data.modeling_contract import (
        REALBOOKS_INTERNAL_SOURCE_TYPES,
    )
    assert "synthetic" not in REALBOOKS_INTERNAL_SOURCE_TYPES

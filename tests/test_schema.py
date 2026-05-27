import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.schema import RehabTransaction


def test_rehab_transaction_accepts_minimum_required_fields():
    transaction = RehabTransaction(
        transaction_id="txn_1",
        amount=2500,
        category="flooring",
        state="FL",
    )

    assert transaction.transaction_id == "txn_1"
    assert transaction.amount == 2500


def test_rehab_transaction_rejects_negative_amount():
    with pytest.raises(ValidationError):
        RehabTransaction(
            transaction_id="txn_1",
            amount=-1,
            category="flooring",
            state="FL",
        )

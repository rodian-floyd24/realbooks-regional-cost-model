import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.schema import RehabTransaction
from realbooks_cost_model.schema import (
    CANONICAL_COLUMNS,
    REQUIRED_COLUMNS,
    VALID_FALLBACK_LEVELS,
    assert_required_columns,
)


# TODO: Confirm whether realbooks_cost_model.data.schema.RehabTransaction is legacy
# after the newer data.schemas models are fully adopted.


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


def test_required_columns_are_in_canonical_columns():
    for col in REQUIRED_COLUMNS:
        assert col in CANONICAL_COLUMNS


def test_fallback_levels_include_expected_order():
    assert "zip" in VALID_FALLBACK_LEVELS
    assert "regional_cost_zone" in VALID_FALLBACK_LEVELS
    assert "county" in VALID_FALLBACK_LEVELS
    assert "state" in VALID_FALLBACK_LEVELS
    assert "global" in VALID_FALLBACK_LEVELS


def test_assert_required_columns_passes_when_all_required_present():
    assert_required_columns(REQUIRED_COLUMNS)


def test_assert_required_columns_raises_when_missing_required_column():
    with pytest.raises(ValueError):
        assert_required_columns(["zip_code", "observed_cost"])

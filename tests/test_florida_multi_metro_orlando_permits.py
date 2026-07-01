from datetime import date

from realbooks_cost_model.external.florida_multi_metro.orlando_permits import (
    is_residential,
    normalize_orlando_permit_row,
    normalize_scope,
    parse_money,
)


def test_parse_money_handles_currency_strings() -> None:
    assert parse_money("$12,345.67") == 12345.67
    assert parse_money("") == 0.0
    assert parse_money("-10") == 0.0


def test_normalize_scope_maps_rehab_work() -> None:
    assert normalize_scope("Interior kitchen remodel") == "kitchen"
    assert normalize_scope("Replace HVAC equipment") == "hvac"
    assert normalize_scope("Unknown") == "other"


def test_normalize_orlando_permit_row_preserves_benchmark_guardrails() -> None:
    record = normalize_orlando_permit_row(
        {
            "permit_number": "BLD2026-1",
            "parcel_id": "0123450000",
            "address": "100 Example Ave",
            "issued_date": "2026-01-15T00:00:00.000",
            "work_type": "Residential Alteration",
            "description": "Kitchen remodel",
            "valuation": "$42,000",
        }
    )

    assert record.source_id == "orlando_permits"
    assert record.issued_date == date(2026, 1, 15)
    assert record.declared_valuation == 42000
    assert record.normalized_scope_category == "kitchen"
    assert record.residential_flag is True
    assert record.training_observation_eligible is False


def test_is_residential_rejects_commercial_rows() -> None:
    assert is_residential({"description": "Commercial office renovation"}) is False

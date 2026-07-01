import pytest

from realbooks_cost_model.external.florida_multi_metro.bls_oews import (
    SUPPORTED_REHAB_OCCUPATIONS,
    normalize_oews_row,
)
from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole


def test_normalize_oews_row_creates_relative_labor_index() -> None:
    record = normalize_oews_row(
        {
            "year": "2025",
            "metro": "Orlando-Kissimmee-Sanford, FL",
            "occupation_code": "47-2111",
            "median_hourly_wage": "32.50",
            "employment": "4,100",
        },
        reference_wage=25.0,
    )

    assert SUPPORTED_REHAB_OCCUPATIONS["47-2111"] == "Electricians"
    assert record.cost_role == FloridaMultiMetroCostRole.LABOR_COST_INDEX
    assert record.relative_labor_cost_index == 1.3
    assert record.employment == 4100


def test_normalize_oews_row_requires_wage() -> None:
    with pytest.raises(ValueError):
        normalize_oews_row(
            {
                "year": "2025",
                "metro": "Orlando-Kissimmee-Sanford, FL",
                "occupation_code": "47-2111",
            }
        )

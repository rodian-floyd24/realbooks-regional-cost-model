import math

import pytest

from realbooks_cost_model.data.validators import (
    normalize_optional_zip_code,
    normalize_required_zip_code,
    normalize_state_abbreviation,
    validate_cost_unit,
    validate_nonnegative_cost,
    validate_source_type,
)


def test_optional_zip_allows_none_and_blank():
    assert normalize_optional_zip_code(None) is None
    assert normalize_optional_zip_code(" ") is None


def test_required_zip_rejects_blank():
    with pytest.raises(ValueError):
        normalize_required_zip_code(" ")


def test_zip_normalization_accepts_valid_formats_and_preserves_leading_zero():
    assert normalize_required_zip_code("03301") == "03301"
    assert normalize_required_zip_code("34232") == "34232"
    assert normalize_required_zip_code("34232-1234") == "34232"
    assert normalize_required_zip_code(34232) == "34232"


@pytest.mark.parametrize(
    "zip_code",
    ["abcde", "3423", "342321", "34232.0", "FL 34232", "12345-abc"],
)
def test_zip_normalization_rejects_invalid_formats(zip_code):
    with pytest.raises(ValueError):
        normalize_required_zip_code(zip_code)


def test_state_validation_uses_real_state_abbreviations():
    assert normalize_state_abbreviation("fl") == "FL"
    assert normalize_state_abbreviation("FL") == "FL"
    assert normalize_state_abbreviation(" dc ") == "DC"


@pytest.mark.parametrize("state", ["ZZ", "F", "FLO", "", None, 12])
def test_state_validation_rejects_invalid_values(state):
    with pytest.raises(ValueError):
        normalize_state_abbreviation(state)


def test_nonnegative_cost_validation_rejects_invalid_numeric_values():
    assert validate_nonnegative_cost(None) is None
    assert validate_nonnegative_cost(0) == 0.0
    assert validate_nonnegative_cost(12.5) == 12.5

    for value in [-1, math.nan, math.inf, -math.inf, True, False, "not-a-number"]:
        with pytest.raises(ValueError):
            validate_nonnegative_cost(value)


def test_nonnegative_cost_validation_accepts_field_name_for_modeling_errors():
    with pytest.raises(ValueError, match="seed_cost cannot be negative"):
        validate_nonnegative_cost(-1, "seed_cost")


def test_source_type_validation_normalizes_and_rejects_invalid_values():
    assert validate_source_type(" External_Benchmark ") == "external_benchmark"
    assert validate_source_type("LIVE_TRANSACTION") == "live_transaction"

    with pytest.raises(ValueError):
        validate_source_type("spreadsheet_import")


def test_cost_unit_validation_normalizes_and_rejects_invalid_values():
    assert validate_cost_unit(" Total_Project ") == "total_project"
    assert validate_cost_unit("per_sqft") == "per_sqft"
    assert validate_cost_unit("per_linear_ft") == "per_linear_ft"
    assert validate_cost_unit("per_item") == "per_item"
    assert validate_cost_unit("hourly") == "hourly"

    with pytest.raises(ValueError):
        validate_cost_unit("job")

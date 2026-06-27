import pytest

from realbooks_cost_model.regions.static_regions import assign_static_region


def test_assign_zip_region():
    assert assign_static_region("FL", zip_code="34205") == "FL_ZIP_34205"


def test_assign_county_region():
    assert assign_static_region("FL", county="Manatee") == "FL_COUNTY_manatee"


def test_assign_metro_region():
    assert (
        assign_static_region("FL", metro_area="Tampa St Petersburg Clearwater")
        == "FL_MSA_tampa_st_petersburg_clearwater"
    )


def test_assign_state_region():
    assert assign_static_region("FL") == "FL_STATE"


# --------------------------------------------------------------------------- #
# Normalization (finding #8): no malformed identifiers leave this function.
# --------------------------------------------------------------------------- #
def test_float_string_zip_is_normalized():
    assert assign_static_region("FL", zip_code="34205.0") == "FL_ZIP_34205"


def test_float_value_zip_is_normalized():
    assert assign_static_region("FL", zip_code=34205.0) == "FL_ZIP_34205"


def test_zip_plus_four_is_truncated_to_five():
    assert assign_static_region("FL", zip_code="34205-1234") == "FL_ZIP_34205"


def test_leading_zero_zip_is_recovered():
    assert assign_static_region("MA", zip_code="2155") == "MA_ZIP_02155"


def test_malformed_zip_falls_through_to_county():
    assert assign_static_region("FL", county="Manatee", zip_code="N/A") == "FL_COUNTY_manatee"


def test_state_is_uppercased_and_trimmed():
    assert assign_static_region("  fl ", zip_code="34205") == "FL_ZIP_34205"


def test_missing_county_falls_through_to_state():
    assert assign_static_region("FL", county=float("nan")) == "FL_STATE"


def test_empty_state_raises():
    with pytest.raises(ValueError):
        assign_static_region("   ", zip_code="34205")


def test_missing_state_raises():
    with pytest.raises(ValueError):
        assign_static_region(None, zip_code="34205")

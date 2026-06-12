from dataclasses import dataclass

import pandas as pd
import pytest

from realbooks_cost_model.geo.zipcodes import (
    coerce_zip_records_to_dataframe,
    compute_zip_distance_matrix,
    find_nearest_zip_with_data,
    inherit_zone_from_nearest_zip,
    normalize_zone_assignments,
    normalize_zip_code,
)


@dataclass
class SyntheticZipRecord:
    zip_code: str
    latitude: float | None
    longitude: float | None


def test_normalize_zip_code_handles_strings_zip_plus_four_and_ints():
    assert normalize_zip_code("03301") == "03301"
    assert normalize_zip_code("34232") == "34232"
    assert normalize_zip_code(" 34232 ") == "34232"
    assert normalize_zip_code("34232-1234") == "34232"
    assert normalize_zip_code("34236-1234") == "34236"
    assert normalize_zip_code(34232) == "34232"
    assert normalize_zip_code(3301) == "03301"
    assert normalize_zip_code(1234) == "01234"
    assert normalize_zip_code(34232.0) == "34232"


@pytest.mark.parametrize(
    "bad_zip",
    [
        None,
        "",
        "123",
        "1234",
        "3423",
        "342321",
        "34232.0",
        34232.5,
        "abcde",
        "FL 34232",
        "12345-abc",
        "3423a",
        "123456",
        True,
        False,
    ],
)
def test_normalize_zip_code_rejects_invalid_values(bad_zip):
    with pytest.raises(ValueError):
        normalize_zip_code(bad_zip)


def test_coerce_zip_records_to_dataframe_supports_dicts_objects_and_dataframes():
    dict_df = coerce_zip_records_to_dataframe(
        [{"zip_code": "03301", "latitude": 43.2081, "longitude": -71.5376}]
    )
    object_df = coerce_zip_records_to_dataframe(
        [SyntheticZipRecord(zip_code="03302", latitude=43.21, longitude=-71.54)]
    )
    dataframe_df = coerce_zip_records_to_dataframe(
        pd.DataFrame([{"zip_code": 1234, "latitude": 43.2, "longitude": -71.5}])
    )

    assert dict_df.loc[0, "zip_code"] == "03301"
    assert object_df.loc[0, "zip_code"] == "03302"
    assert dataframe_df.loc[0, "zip_code"] == "01234"


def test_find_nearest_zip_with_data_returns_target_when_it_has_data():
    zip_records = _synthetic_zip_records()

    nearest = find_nearest_zip_with_data(
        target_zip="34232",
        zip_records=zip_records,
        zips_with_data={"34232", "34285"},
    )

    assert nearest == "34232"


def test_find_nearest_zip_with_data_returns_nearest_valid_candidate():
    zip_records = _synthetic_zip_records()

    nearest = find_nearest_zip_with_data(
        target_zip="34233",
        zip_records=zip_records,
        zips_with_data={"34285", "34287", "34232"},
    )

    assert nearest == "34232"
    assert isinstance(nearest, str)


def test_find_nearest_zip_with_data_handles_missing_target_and_candidate_coordinates():
    zip_records = [
        {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
        {"zip_code": "34233", "latitude": None, "longitude": -82.48},
        {"zip_code": "34285", "latitude": None, "longitude": None},
        {"zip_code": "34287", "latitude": 27.05, "longitude": -82.25},
    ]

    assert (
        find_nearest_zip_with_data(
            target_zip="34233",
            zip_records=zip_records,
            zips_with_data={"34232"},
        )
        is None
    )
    assert (
        find_nearest_zip_with_data(
            target_zip="34232",
            zip_records=zip_records,
            zips_with_data={"34285"},
        )
        is None
    )


def test_find_nearest_zip_with_data_preserves_leading_zero_zip_codes():
    zip_records = [
        {"zip_code": "03301", "latitude": 43.2081, "longitude": -71.5376},
        {"zip_code": "03302", "latitude": 43.21, "longitude": -71.54},
    ]

    nearest = find_nearest_zip_with_data(
        target_zip="03301",
        zip_records=zip_records,
        zips_with_data={"03302"},
    )

    assert nearest == "03302"
    assert nearest.startswith("0")


def test_inherit_zone_from_nearest_zip_returns_existing_or_nearest_zone():
    zip_records = _synthetic_zip_records()
    zone_assignments = {
        "34232": "SRQ_CENTRAL_LWR_ADJACENT",
        "34285": "SRQ_VENICE_OSPREY_NOKOMIS",
    }

    assert (
        inherit_zone_from_nearest_zip("34232", zip_records, zone_assignments)
        == "SRQ_CENTRAL_LWR_ADJACENT"
    )
    assert (
        inherit_zone_from_nearest_zip("34233", zip_records, zone_assignments)
        == "SRQ_CENTRAL_LWR_ADJACENT"
    )


def test_normalize_zone_assignments_strips_zone_ids_and_validates_inputs():
    assignments = normalize_zone_assignments(
        {
            "34232": " ZONE_A ",
            "34232-1234": "ZONE_B",
            3301: " ZERO_PADDED ",
        }
    )

    assert assignments["34232"] == "ZONE_B"
    assert assignments["03301"] == "ZERO_PADDED"

    with pytest.raises(ValueError):
        normalize_zone_assignments({"34232": "   "})

    with pytest.raises(ValueError):
        normalize_zone_assignments({"invalid": "ZONE"})


def test_normalize_zone_assignments_normalizes_zip_keys_and_strips_zone_ids():
    assignments = normalize_zone_assignments(
        {
            "34232-1234": " SRQ_CENTRAL ",
            3301: " NH_ZONE ",
        }
    )

    assert assignments == {
        "34232": "SRQ_CENTRAL",
        "03301": "NH_ZONE",
    }


def test_normalize_zone_assignments_rejects_blank_zone_ids():
    with pytest.raises(ValueError, match="zone_id"):
        normalize_zone_assignments({"34232": "   "})


def test_normalize_zone_assignments_rejects_invalid_zip_keys():
    with pytest.raises(ValueError):
        normalize_zone_assignments({"34232.0": "ZONE"})


def test_normalize_zone_assignments_duplicate_normalized_zip_keeps_last_value():
    assignments = normalize_zone_assignments(
        {
            "34232": "ZONE_A",
            "34232-1234": "ZONE_B",
        }
    )

    assert assignments["34232"] == "ZONE_B"


def test_inherit_zone_from_nearest_zip_returns_none_when_no_candidate_is_valid():
    zip_records = [
        {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
        {"zip_code": "34285", "latitude": None, "longitude": None},
    ]

    assert inherit_zone_from_nearest_zip("34232", zip_records, {"34285": "ZONE"}) is None


def test_inherit_zone_from_nearest_zip_rejects_invalid_assignment_zip():
    with pytest.raises(ValueError):
        inherit_zone_from_nearest_zip(
            target_zip="34233",
            zip_records=_synthetic_zip_records(),
            zone_assignments={"bad_zip": "ZONE"},
        )


def test_inherit_zone_from_nearest_zip_rejects_blank_zone_id():
    with pytest.raises(ValueError, match="zone_id"):
        inherit_zone_from_nearest_zip(
            target_zip="34233",
            zip_records=_synthetic_zip_records(),
            zone_assignments={"34232": "   "},
        )


def test_inherit_zone_from_nearest_zip_direct_assignment_takes_precedence():
    result = inherit_zone_from_nearest_zip(
        target_zip="34233",
        zip_records=_synthetic_zip_records(),
        zone_assignments={
            "34233": "DIRECT_ZONE",
            "34232": "NEAREST_ZONE",
        },
    )

    assert result == "DIRECT_ZONE"


def test_compute_zip_distance_matrix_returns_square_dataframe_with_nan_for_missing():
    zip_records = [
        {"zip_code": "03301", "latitude": 43.2081, "longitude": -71.5376},
        {"zip_code": "03302", "latitude": 43.21, "longitude": -71.54},
        {"zip_code": "03303", "latitude": None, "longitude": None},
    ]

    matrix = compute_zip_distance_matrix(zip_records)

    assert isinstance(matrix, pd.DataFrame)
    assert list(matrix.index) == ["03301", "03302", "03303"]
    assert list(matrix.columns) == ["03301", "03302", "03303"]
    assert matrix.shape == (3, 3)
    assert matrix.loc["03301", "03301"] == 0.0
    assert matrix.loc["03302", "03302"] == 0.0
    assert matrix.loc["03303", "03303"] == 0.0
    assert matrix.loc["03301", "03302"] == pytest.approx(matrix.loc["03302", "03301"])
    assert pd.isna(matrix.loc["03301", "03303"])
    assert pd.isna(matrix.loc["03303", "03301"])
    assert all(isinstance(zip_code, str) for zip_code in matrix.index)
    assert list(matrix.index) == list(matrix.columns)


def _synthetic_zip_records():
    return [
        {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
        {"zip_code": "34233", "latitude": 27.27, "longitude": -82.48},
        {"zip_code": "34285", "latitude": 27.10, "longitude": -82.45},
        {"zip_code": "34287", "latitude": 27.05, "longitude": -82.25},
    ]

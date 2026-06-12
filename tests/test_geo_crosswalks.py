import pandas as pd
import pytest

from realbooks_cost_model.geo.geo_crosswalks import (
    built_in_k5_zip_crosswalk,
    load_zip_crosswalk,
    normalize_county_name,
    normalize_zip_crosswalk,
    summarize_zip_crosswalk,
    validate_zip_crosswalk,
)


def test_builtin_crosswalk_normalizes_zips_and_flags_multi_county():
    crosswalk = built_in_k5_zip_crosswalk()

    assert "34243" in set(crosswalk["zip_code"])
    assert crosswalk.loc[crosswalk["zip_code"] == "34243", "is_multi_county_zip"].all()
    assert all(crosswalk["zip_code"].str.fullmatch(r"\d{5}"))


def test_primary_county_selection_uses_allocation_or_documented_primary():
    summary = summarize_zip_crosswalk(built_in_k5_zip_crosswalk())
    row = summary.loc[summary["zip_code"] == "34224"].iloc[0]

    assert row["is_multi_county_zip"]
    assert row["primary_county"] == "Sarasota"
    assert "Charlotte" in row["county_values"]


def test_load_zip_crosswalk_from_csv_preserves_source_metadata(tmp_path):
    path = tmp_path / "crosswalk.csv"
    pd.DataFrame(
        [
            {
                "zip_code": "03301",
                "state": "nh",
                "county": "Merrimack County",
                "source_name": "test_source",
                "source_vintage": "2024Q4",
                "source_file": "test.csv",
                "allocation_ratio": 1.0,
            }
        ]
    ).to_csv(path, index=False)

    crosswalk = load_zip_crosswalk(path)

    assert crosswalk.loc[0, "zip_code"] == "03301"
    assert crosswalk.loc[0, "state"] == "NH"
    assert crosswalk.loc[0, "county"] == "Merrimack"
    assert crosswalk.loc[0, "source_vintage"] == "2024Q4"


def test_normalize_zip_crosswalk_rejects_missing_required_columns():
    with pytest.raises(ValueError):
        normalize_zip_crosswalk(pd.DataFrame([{"zip_code": "34293"}]))


def test_default_crosswalk_loads_external_reference_file():
    crosswalk = load_zip_crosswalk()

    assert "34232" in set(crosswalk["zip_code"])
    assert crosswalk["source_file"].notna().all()


def test_validate_zip_crosswalk_rejects_bad_allocation_sum():
    crosswalk = pd.DataFrame(
        [
            {
                "zip_code": "03301",
                "state": "NH",
                "county": "Merrimack",
                "source_name": "manual_test",
                "source_vintage": "2026-01-01",
                "source_file": "test.csv",
                "allocation_ratio": 0.50,
            }
        ]
    )

    with pytest.raises(ValueError, match="sum to 1.0"):
        validate_zip_crosswalk(crosswalk)


def test_county_name_normalization_removes_county_suffix():
    assert normalize_county_name(" sarasota county ") == "Sarasota"

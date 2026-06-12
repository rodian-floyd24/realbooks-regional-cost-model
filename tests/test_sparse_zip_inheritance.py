import pandas as pd

from realbooks_cost_model.geo.proximity import find_nearest_zip_with_credible_support
from realbooks_cost_model.pricing.geographic_support import build_geographic_support_table


def _zip_reference():
    return pd.DataFrame(
        [
            {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "34233", "latitude": 27.29, "longitude": -82.47},
            {"zip_code": "33101", "latitude": 25.77, "longitude": -80.19},
        ]
    )


def _support(service="painting", zip_code="34232", n=12):
    return build_geographic_support_table(
        pd.DataFrame(
            [
                {"service_category": service, "zip_code": zip_code, "observed_cost": 100 + idx}
                for idx in range(n)
            ]
        )
    )


def test_nearest_credible_zip_returned_with_warning():
    result = find_nearest_zip_with_credible_support("34233", _support(), _zip_reference(), "painting", min_support=10)

    assert result["matched_zip"] == "34232"
    assert result["method"] == "nearest_zip_credible_support"
    assert "inherited" in result["warning"]


def test_noncredible_or_different_service_zip_ignored():
    assert find_nearest_zip_with_credible_support("34233", _support(n=2), _zip_reference(), "painting", 10) is None
    assert find_nearest_zip_with_credible_support("34233", _support(service="plumbing"), _zip_reference(), "painting", 10) is None


def test_no_credible_zip_and_max_distance_enforced():
    assert find_nearest_zip_with_credible_support("34233", pd.DataFrame(), _zip_reference(), "painting", 10) is None
    assert find_nearest_zip_with_credible_support("33101", _support(), _zip_reference(), "painting", 10, max_distance_miles=5) is None

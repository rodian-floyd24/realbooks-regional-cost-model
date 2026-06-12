import pandas as pd

from realbooks_cost_model.pricing.credibility import compute_credibility_weight
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


def _reference(far=False):
    return pd.DataFrame(
        [
            {"zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "latitude": 27.30, "longitude": -82.47, "coordinate_precision": "zip_centroid"},
            {"zip_code": "34233", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "latitude": 25.00 if far else 27.29, "longitude": -80.00 if far else -82.47, "coordinate_precision": "zip_centroid"},
        ]
    )


def _rows(zip_code="34232", n=1, costs=None, county="12115"):
    costs = costs or [1000 + idx for idx in range(n)]
    return [{"service_category": "flooring", "zip_code": zip_code, "county_fips": county, "cbsa_code": "35840", "state": "FL", "observed_cost": cost} for cost in costs]


def test_zip_below_threshold_not_high_confidence_or_selected_as_zip():
    result = resolve_price_for_location("flooring", "34232", pd.DataFrame(_rows(n=2)), _reference())

    assert result["confidence"] != "high"
    assert result["selected_geo_level"] != "zip"


def test_extreme_outlier_does_not_override_baseline_fully():
    transactions = pd.DataFrame(_rows(costs=[1000] * 11 + [100000]))
    result = resolve_price_for_location("flooring", "34232", transactions, _reference())

    assert result["credibility_weight"] < 1.0
    assert result["final_estimate"] != result["local_estimate"]


def test_county_low_support_does_not_override_baseline_fully():
    transactions = pd.DataFrame(_rows(zip_code="99999", n=5, county="12115"))
    result = resolve_price_for_location("flooring", "34232", transactions, _reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert result["credibility_weight"] == 0


def test_finite_support_weight_remains_less_than_one():
    assert compute_credibility_weight(1000, 10) < 1.0


def test_inherited_nearest_zip_warning_and_method_recorded():
    transactions = pd.DataFrame(_rows(zip_code="34233", n=12))
    result = resolve_price_for_location("flooring", "34232", transactions, _reference())

    assert result["selected_geo_level"] == "nearest_zip"
    assert result["assignment_method"] == "nearest_zip_inherited"
    assert any("inherited" in warning.lower() for warning in result["warnings"])


def test_inherited_nearest_zip_rejected_when_distance_exceeds_max():
    transactions = pd.DataFrame(_rows(zip_code="34233", n=12))
    result = resolve_price_for_location("flooring", "34232", transactions, _reference(far=True), min_support_config={"max_distance_miles": 5})

    assert result["selected_geo_level"] != "nearest_zip"


def test_zero_support_never_selected_as_zip_or_nearest_without_method():
    result = resolve_price_for_location("flooring", "34232", pd.DataFrame(_rows(zip_code="99999", n=2)), _reference())

    assert result["selected_geo_level"] != "zip"
    if result["selected_geo_level"] == "nearest_zip":
        assert result["assignment_method"] == "nearest_zip_inherited"

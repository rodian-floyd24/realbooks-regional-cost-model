import pytest
import pandas as pd

from realbooks_cost_model.modeling.grouped_estimator import (
    GroupedCostEstimate,
    GroupedMedianEstimator,
)


def _observations() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "record_id": f"zip_{index}",
                "item_category": "flooring_install",
                "zip_code": "34232",
                "county": "Sarasota",
                "state": "FL",
                "regional_cost_zone": None,
                "observed_cost": cost,
                "source_type": "internal_realbooks",
                "validation_status": "passed",
            }
            for index, cost in enumerate([1000, 1100, 1200, 1300, 1400], start=1)
        ]
        + [
            {
                "record_id": f"zone_{index}",
                "item_category": "painting",
                "zip_code": zip_code,
                "county": "Sarasota",
                "state": "FL",
                "regional_cost_zone": None,
                "observed_cost": cost,
                "source_type": "internal_realbooks",
                "validation_status": "passed",
            }
            for index, (zip_code, cost) in enumerate(
                [
                    ("34232", 500),
                    ("34233", 600),
                    ("34235", 700),
                    ("34237", 800),
                    ("34239", 900),
                ],
                start=1,
            )
        ]
        + [
            {
                "record_id": f"state_{index}",
                "item_category": "drywall_install",
                "zip_code": zip_code,
                "county": county,
                "state": "FL",
                "regional_cost_zone": None,
                "observed_cost": cost,
                "source_type": "internal_realbooks",
                "validation_status": "passed",
            }
            for index, (zip_code, county, cost) in enumerate(
                [
                    ("33101", "Miami-Dade", 2000),
                    ("33102", "Miami-Dade", 2100),
                    ("33103", "Miami-Dade", 2200),
                    ("33601", "Hillsborough", 2300),
                    ("33602", "Hillsborough", 2400),
                ],
                start=1,
            )
        ]
        + [
            {
                "record_id": "external_1",
                "item_category": "fixture_install",
                "zip_code": "34232",
                "county": "Sarasota",
                "state": "FL",
                "regional_cost_zone": None,
                "observed_cost": 300,
                "source_type": "external_benchmark",
                "validation_status": "passed",
            }
        ]
    )


def test_grouped_cost_estimate_to_dict_is_json_serializable_contract():
    estimate = GroupedCostEstimate(
        zip_code="03301",
        item_category="painting",
        predicted_cost=100.0,
        low_estimate=90.0,
        high_estimate=110.0,
        fallback_level_used="zip_code",
        regional_cost_zone=None,
        county="Merrimack",
        state="NH",
        observation_count=5,
        credibility_score=0.25,
        credibility_label="moderate",
        source_mix={"internal_realbooks": 1.0, "external_benchmark": 0.0},
    )

    assert estimate.to_dict()["zip_code"] == "03301"
    assert estimate.to_dict()["credibility_label"] == "moderate"
    assert estimate.to_dict()["source_mix"]["internal_realbooks"] == 1.0


def test_predict_uses_zip_level_grouped_median_when_enough_observations():
    estimator = GroupedMedianEstimator(min_observations=5).fit(_observations())

    result = estimator.predict(item_category=" FLOORING_INSTALL ", zip_code="34232-1234", state="FL")

    assert result["zip_code"] == "34232"
    assert result["item_category"] == "flooring_install"
    assert result["predicted_cost"] == 1200.0
    assert result["low_estimate"] == 1100.0
    assert result["high_estimate"] == 1300.0
    assert result["fallback_level_used"] == "zip_code"
    assert result["regional_cost_zone"] == "SRQ_CENTRAL_LWR_ADJACENT"
    assert result["county"] is None
    assert result["state"] == "FL"
    assert result["observation_count"] == 5
    assert result["credibility_score"] > 0
    assert result["credibility_label"] in {"low", "moderate", "moderate_high", "high"}
    assert result["source_mix"] == {"internal_realbooks": 1.0, "external_benchmark": 0.0}
    assert "estimated_cost" not in result
    assert {
        "predicted_cost",
        "source_mix",
        "credibility_score",
        "credibility_label",
        "county",
        "state",
        "warnings",
    }.issubset(result)


def test_predict_falls_back_to_regional_cost_zone_before_state():
    estimator = GroupedMedianEstimator(min_observations=5).fit(_observations())

    result = estimator.predict(item_category="painting", zip_code="34241", county="Sarasota", state="FL")

    assert result["predicted_cost"] == 700.0
    assert result["fallback_level_used"] == "regional_cost_zone"
    assert result["observation_count"] == 5


def test_predict_falls_back_to_state_when_zip_zone_and_county_are_sparse():
    estimator = GroupedMedianEstimator(min_observations=5).fit(_observations())

    result = estimator.predict(item_category="drywall_install", zip_code="33101", county="Miami-Dade", state="FL")

    assert result["predicted_cost"] == 2200.0
    assert result["fallback_level_used"] == "state"
    assert result["observation_count"] == 5


def test_predict_uses_global_item_median_when_available_but_below_threshold_everywhere():
    estimator = GroupedMedianEstimator(min_observations=5).fit(_observations())

    result = estimator.predict(item_category="fixture_install", zip_code="99999", state="FL")

    assert result["predicted_cost"] == 300.0
    assert result["fallback_level_used"] == "global"
    assert result["observation_count"] == 1
    assert result["source_mix"] == {"internal_realbooks": 0.0, "external_benchmark": 1.0}


def test_predict_returns_none_contract_when_item_has_no_observations():
    estimator = GroupedMedianEstimator(min_observations=5).fit(_observations())

    result = estimator.predict(item_category="roofing", zip_code="34232", state="FL")

    assert result["predicted_cost"] is None
    assert result["fallback_level_used"] == "none"
    assert result["observation_count"] == 0
    assert result["credibility_score"] == 0.0
    assert result["credibility_label"] == "low"
    assert result["warnings"] == ["No valid observations for item_category."]


def test_estimator_rejects_missing_required_columns_and_unfit_prediction():
    with pytest.raises(ValueError, match="Missing required estimator columns"):
        GroupedMedianEstimator().fit(pd.DataFrame([{"item_category": "paint"}]))

    with pytest.raises(ValueError, match="fit before predict"):
        GroupedMedianEstimator().predict(item_category="paint", zip_code="34232")

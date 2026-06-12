import pytest

from realbooks_cost_model.models.credibility import (
    classify_support,
    credibility_weight,
    credibility_weighted_estimate,
)
from realbooks_cost_model.models.prediction_result import PredictionResult


def test_classify_support_thresholds():
    assert classify_support(25) == "high support"
    assert classify_support(10) == "medium support"
    assert classify_support(3) == "low support"
    assert classify_support(2) == "sparse"


def test_credibility_formula_uses_k_25_engineering_prior():
    assert credibility_weight(0, k=25) == 0.0
    assert credibility_weight(25, k=25) == pytest.approx(0.5)
    assert credibility_weight(100, k=25) == pytest.approx(0.8)


def test_credibility_weighted_estimate_returns_diagnostics():
    result = credibility_weighted_estimate(
        local_estimate=200,
        prior_estimate=100,
        local_support_count=25,
        fallback_level="service_zip",
        k=25,
    )

    assert result.credibility_weight == pytest.approx(0.5)
    assert result.estimate == pytest.approx(150)
    assert result.local_estimate == 200
    assert result.prior_estimate == 100
    assert result.to_dict()["fallback_level"] == "service_zip"


@pytest.mark.parametrize("bad_n", [-1, True, float("nan"), float("inf")])
def test_credibility_weight_rejects_invalid_support(bad_n):
    with pytest.raises(ValueError):
        credibility_weight(bad_n)


def test_prediction_result_serializes_to_dictionary():
    result = PredictionResult(
        predicted_cost=100,
        item_category="painting",
        zip_code="34232",
        low_estimate=75,
        high_estimate=125,
        county="Sarasota",
        state="FL",
        regional_cost_zone="ZONE",
        regional_cost_zone_name="Zone",
        observation_count=12,
        credibility_score=0.324,
        credibility_label="moderate",
        source_mix={"internal_realbooks": 1.0, "external_benchmark": 0.0},
        method="credibility_weighted",
        support_count=12,
        support_class="medium support",
        credibility_weight=0.324,
        fallback_level_used="service_region",
        fallback_path=["service_zip", "service_region"],
        geo_assignment_method="zip_exact",
        warnings=["review"],
        limitations=["not a quote"],
    )

    payload = result.to_dict()

    assert payload["predicted_cost"] == 100
    assert "estimated_cost" not in payload
    assert result.estimated_cost == 100
    assert payload["fallback_path"] == ["service_zip", "service_region"]
    assert payload["warnings"] == ["review"]

import pytest
from pydantic import ValidationError

from realbooks_cost_model.pricing.resolution import GeographicPricingResolution


def test_valid_zip_level_resolution():
    result = GeographicPricingResolution(
        input_zip="34232",
        normalized_zip="34232",
        service_category="Painting",
        selected_geo_level="zip",
        selected_geo_id="34232",
        selected_geo_label="34232",
        assignment_method="zip_exact_credible",
        support_count=20,
        baseline_estimate=100.0,
        local_estimate=120.0,
        final_estimate=110.0,
        credibility_weight=0.5,
        confidence="medium",
    )

    assert result.service_category == "painting"
    assert result.warnings == []


def test_valid_nearest_zip_and_baseline_resolution():
    nearest = GeographicPricingResolution(
        input_zip="34233",
        normalized_zip="34233",
        service_category="plumbing",
        selected_geo_level="nearest_zip",
        selected_geo_id="34232",
        selected_geo_label="Nearest credible ZIP 34232",
        assignment_method="nearest_zip_inherited",
        support_count=12,
        baseline_estimate=100.0,
        local_estimate=130.0,
        final_estimate=115.0,
        credibility_weight=0.5,
        confidence="medium",
    )
    baseline = GeographicPricingResolution(
        input_zip=None,
        normalized_zip=None,
        service_category="plumbing",
        selected_geo_level="service_category_baseline",
        selected_geo_id="plumbing",
        selected_geo_label="plumbing",
        assignment_method="service_category_baseline",
        support_count=0,
        baseline_estimate=100.0,
        local_estimate=None,
        final_estimate=100.0,
        credibility_weight=0.0,
        confidence="low",
    )

    assert nearest.selected_geo_level == "nearest_zip"
    assert baseline.final_estimate == 100.0


@pytest.mark.parametrize(
    "field,value",
    [("support_count", -1), ("credibility_weight", 1.2), ("final_estimate", -1)],
)
def test_invalid_values_fail(field, value):
    payload = {
        "service_category": "paint",
        "selected_geo_level": "zip",
        "assignment_method": "zip_exact_credible",
        "support_count": 1,
        "final_estimate": 1.0,
        "credibility_weight": 0.5,
        "confidence": "low",
    }
    payload[field] = value

    with pytest.raises(ValidationError):
        GeographicPricingResolution(**payload)


def test_unresolved_result_carries_confidence_none():
    result = GeographicPricingResolution(
        service_category="paint",
        selected_geo_level="unresolved",
        assignment_method="unresolved",
        support_count=0,
        final_estimate=None,
        credibility_weight=0,
        confidence="none",
    )

    assert result.confidence == "none"

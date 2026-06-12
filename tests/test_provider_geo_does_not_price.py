import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location
from realbooks_cost_model.pricing.provider_geo_support import build_provider_geo_support_features


def test_provider_geo_support_does_not_output_pricing_columns():
    features = build_provider_geo_support_features(
        pd.DataFrame([{"provider_entity_id": "p1", "service_categories": ["flooring"], "listing_instance_count": 1, "flags": [], "evidence_listing_ids": []}]),
        pd.DataFrame(),
    )

    forbidden = {"final_estimate", "price_estimate", "local_cost_factor", "final_price"}
    assert forbidden.isdisjoint(features.columns)


def test_resolver_final_estimate_identical_with_provider_support():
    transactions = pd.DataFrame([{"service_category": "flooring", "zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "observed_cost": 1000 + idx} for idx in range(30)])
    reference = pd.DataFrame([{"zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "latitude": 27.3, "longitude": -82.47, "coordinate_precision": "zip_centroid"}])
    provider = pd.DataFrame([{"provider_entity_id": "p1", "provider_geo_confidence_score": 0.0, "provider_geo_risk_score": 1.0, "support_signal_only": True}])

    base = resolve_price_for_location("flooring", "34232", transactions, reference)
    with_provider = resolve_price_for_location("flooring", "34232", transactions, reference, provider_geo_support=provider)

    assert with_provider["final_estimate"] == base["final_estimate"]
    assert "provider_geo_support_summary" in with_provider
    assert with_provider["provider_geo_support_summary"]["support_signal_only"]
    assert with_provider["metadata"]["provider_geo_ignored"]


def test_provider_geo_scores_are_not_multiplied_into_final_price():
    transactions = pd.DataFrame([{"service_category": "flooring", "zip_code": "34232", "observed_cost": 1000 + idx} for idx in range(30)])
    reference = pd.DataFrame([{"zip_code": "34232", "latitude": 27.3, "longitude": -82.47, "coordinate_precision": "zip_centroid"}])
    high = pd.DataFrame([{"provider_geo_confidence_score": 1.0, "provider_geo_risk_score": 0.0, "support_signal_only": True}])
    low = pd.DataFrame([{"provider_geo_confidence_score": 0.0, "provider_geo_risk_score": 1.0, "support_signal_only": True}])

    high_result = resolve_price_for_location("flooring", "34232", transactions, reference, provider_geo_support=high)
    low_result = resolve_price_for_location("flooring", "34232", transactions, reference, provider_geo_support=low)

    assert high_result["final_estimate"] == low_result["final_estimate"]

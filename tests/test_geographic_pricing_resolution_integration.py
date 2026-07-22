import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


def _geo_reference():
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47, "coordinate_precision": "zip_centroid"},
            {"zip_code": "34233", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.29, "longitude": -82.47, "coordinate_precision": "zip_centroid"},
            {"zip_code": "34234", "zone_id": "ZONE_B", "zone_name": "North", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.35, "longitude": -82.54, "coordinate_precision": "zip_centroid"},
        ]
    )


def _rows(service="flooring", zip_code="34232", zone="ZONE_A", county="12115", cbsa="35840", n=12, cost=1000):
    return [
        {
            "service_category": service,
            "zip_code": zip_code,
            "zone_id": zone,
            "county_fips": county,
            "county_name": "Sarasota County",
            "cbsa_code": cbsa,
            "state": "FL",
            "observed_cost": cost + idx,
        }
        for idx in range(n)
    ]


def test_exact_zip_support_wins_when_credible():
    transactions = pd.DataFrame(_rows(n=30, cost=1200) + _rows(zip_code="34234", n=30, cost=800))

    result = resolve_price_for_location("flooring", "34232", transactions, _geo_reference())

    assert result["selected_geo_level"] == "zip"
    assert "zip" in result["assignment_method"]
    assert result["confidence"] == "low"
    assert result["credibility_weight"] == 0
    assert result["final_estimate"] == result["baseline_estimate"]
    assert result["metadata"]["support_diagnostics"]["research_credibility_weight"] > 0


def test_sparse_zip_falls_back_to_nearest_credible_zip():
    transactions = pd.DataFrame(_rows(zip_code="34232", n=12, cost=1200) + _rows(service="painting", zip_code="34233", n=12, cost=500))

    result = resolve_price_for_location("flooring", "34233", transactions, _geo_reference())

    assert result["selected_geo_level"] == "nearest_zip"
    assert any("Nearest ZIP" in warning or "inherited" in warning for warning in result["warnings"])
    assert any(item["geo_level"] == "zip" and item["decision"] == "rejected" for item in result["fallback_trace"])
    assert any(item["geo_level"] == "nearest_zip" and item["decision"] == "accepted" for item in result["fallback_trace"])


def test_zip_falls_back_to_county_for_diagnostics_only():
    transactions = pd.DataFrame(_rows(zip_code="99999", zone="OTHER", county="12115", n=22, cost=1300) + _rows(zip_code="33101", zone="OTHER", county="99999", cbsa="99999", n=2, cost=800))

    result = resolve_price_for_location("flooring", "34232", transactions, _geo_reference())

    assert result["selected_geo_level"] == "county"
    assert result["local_estimate"] is not None
    assert result["credibility_weight"] == 0
    assert result["final_estimate"] == result["baseline_estimate"]


def test_service_category_baseline_wins_when_geography_is_weak():
    transactions = pd.DataFrame(_rows(zip_code="99999", zone="OTHER", county="99999", cbsa="99999", n=3, cost=900))

    result = resolve_price_for_location("flooring", "34232", transactions, _geo_reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert result["credibility_weight"] == 0
    assert any("Geography was not credible" in warning for warning in result["warnings"])


def test_unresolved_when_no_baseline_exists():
    result = resolve_price_for_location("roofing", "34232", pd.DataFrame(_rows(service="flooring", n=3)), _geo_reference())

    assert result["selected_geo_level"] == "unresolved"
    assert result["confidence"] == "none"
    assert result["final_estimate"] is None
    assert any("No estimate available" in warning for warning in result["warnings"])


def test_provider_geolocation_support_is_ignored_for_final_pricing():
    transactions = pd.DataFrame(_rows(n=30, cost=1200))
    provider_support = pd.DataFrame([{"provider_entity_id": "p1", "provider_geo_confidence_score": 1.0, "provider_geo_risk_score": 0.0, "support_signal_only": True}])

    without_provider = resolve_price_for_location("flooring", "34232", transactions, _geo_reference())
    with_provider = resolve_price_for_location("flooring", "34232", transactions, _geo_reference(), provider_geo_support=provider_support)

    assert with_provider["final_estimate"] == without_provider["final_estimate"]
    assert with_provider["selected_geo_level"] == without_provider["selected_geo_level"]
    assert with_provider["provider_geo_support_summary"]["support_signal_only"]


def test_zip_centroid_metadata_does_not_imply_rooftop_precision():
    result = resolve_price_for_location("flooring", "34232", pd.DataFrame(_rows(n=30)), _geo_reference())

    assert result["metadata"]["coordinate"]["coordinate_precision"] == "zip_centroid"
    assert "rooftop" not in str(result["metadata"]["coordinate"]).lower()
    assert any("ZIP centroid" in warning for warning in result["warnings"])

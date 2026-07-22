import pandas as pd
import pytest

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location
from realbooks_cost_model.pricing.geographic_resolver import resolve_geographic_price


def _geo_reference():
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "34233", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.29, "longitude": -82.47},
            {"zip_code": "34234", "zone_id": "ZONE_B", "zone_name": "North", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 28.50, "longitude": -83.50},
            {"zip_code": "33901", "zone_id": "ZONE_E", "zone_name": "Fort Myers", "county_fips": "12071", "county_name": "Lee County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 26.64, "longitude": -81.87},
            {"zip_code": "33101", "zone_id": "ZONE_C", "zone_name": "Miami", "county_fips": "12086", "county_name": "Miami-Dade County", "cbsa_code": "33100", "cbsa_name": "Miami", "state": "FL", "latitude": 25.78, "longitude": -80.20},
            {"zip_code": "30301", "zone_id": "ZONE_D", "zone_name": "Atlanta", "county_fips": "13121", "county_name": "Fulton County", "cbsa_code": "12060", "cbsa_name": "Atlanta", "state": "GA", "latitude": 33.75, "longitude": -84.39},
        ]
    )


def _rows(zip_code="34232", n=12, cost=120.0, service="painting", costs=None, date=None):
    values = costs if costs is not None else [cost + idx for idx in range(n)]
    return [
        {
            "service_category": service,
            "zip_code": zip_code,
            "observed_cost": value,
            **({"transaction_date": date} if date else {}),
        }
        for value in values
    ]


def test_legacy_resolver_removed_in_favor_of_canonical_path():
    with pytest.raises(NotImplementedError, match="resolve_price_for_location"):
        resolve_geographic_price()


def test_exact_zip_credible_support_selected():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())

    assert result["selected_geo_level"] == "zip"
    assert result["assignment_method"] == "zip_exact_credible"
    assert result["support_count"] == 12


def test_zip_below_threshold_is_rejected():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=2)), _geo_reference())

    assert result["selected_geo_level"] != "zip"
    assert any(item["geo_level"] == "zip" and item["decision"] == "rejected" for item in result["fallback_trace"])
    assert "ZIP-level support below threshold." in result["warnings"]


def test_nearest_credible_zip_inheritance_selected():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(zip_code="34233", n=12)), _geo_reference())

    assert result["selected_geo_level"] == "nearest_zip"
    assert result["selected_geo_id"] == "34233"
    assert result["assignment_method"] == "nearest_zip_inherited"


def test_nearest_zip_uses_explicit_nearest_threshold_before_zone_fallback():
    transactions = pd.DataFrame(_rows(zip_code="34232", n=2) + _rows(zip_code="34233", n=16))

    # Zone pricing now requires explicit validation results (conservative by
    # default); a canonical_validated pair keeps this test on the zone path.
    result = resolve_price_for_location(
        "painting",
        "34232",
        transactions,
        _geo_reference(),
        min_support_config={"nearest_zip": 20},
        zone_validation_results=[
            {
                "zone_id": "ZONE_A",
                "service_category": "painting",
                "validation_status": "canonical_validated",
            }
        ],
    )

    assert result["selected_geo_level"] == "zone"
    assert result["selected_geo_id"] == "ZONE_A"


def test_county_fallback_uses_reference_enrichment_from_transaction_zips():
    result = resolve_price_for_location(
        "painting",
        "34232",
        pd.DataFrame(_rows(zip_code="34234", n=22)),
        _geo_reference(),
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "county"
    assert result["selected_geo_id"] == "12115"


def test_cbsa_fallback_uses_reference_enrichment_from_transaction_zips():
    result = resolve_price_for_location(
        "painting",
        "34232",
        pd.DataFrame(_rows(zip_code="33901", n=26)),
        _geo_reference(),
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "cbsa"
    assert result["selected_geo_id"] == "35840"


def test_state_fallback_uses_reference_enrichment_from_transaction_zips():
    reference = _geo_reference()
    reference.loc[reference["zip_code"] == "33101", "cbsa_code"] = "99999"
    result = resolve_price_for_location(
        "painting",
        "34232",
        pd.DataFrame(_rows(zip_code="33101", n=31)),
        reference,
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "state"
    assert result["selected_geo_id"] == "FL"


def test_broad_fallback_confidence_is_capped_at_medium():
    """A big n at state tier must not read 'high': geography below state was
    not credible, so the label is capped (no-overclaiming policy)."""
    reference = _geo_reference()
    reference.loc[reference["zip_code"] == "33101", "cbsa_code"] = "99999"
    result = resolve_price_for_location(
        "painting",
        "34232",
        pd.DataFrame(_rows(zip_code="33101", n=300)),
        reference,
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "state"
    assert result["credibility_weight"] == 0
    assert result["credibility_breakdown"]["research_credibility_weight"] >= 0.65
    assert result["confidence"] == "low"


def test_service_category_baseline_fallback_when_geography_not_credible():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(zip_code="30301", n=3)), _geo_reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert result["final_estimate"] == result["baseline_estimate"]


def test_invalid_zip_uses_baseline_and_records_warning():
    result = resolve_price_for_location("painting", "bad", pd.DataFrame(_rows(n=12)), _geo_reference())

    assert result["normalized_zip"] is None
    assert result["selected_geo_level"] == "service_category_baseline"
    assert "Invalid ZIP." in result["warnings"]


def test_zip_missing_from_reference_data_warns_and_avoids_geo_fallbacks():
    result = resolve_price_for_location("painting", "99998", pd.DataFrame(_rows(zip_code="34232", n=12)), _geo_reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert "ZIP not found in reference data." in result["warnings"]


def test_reference_zip_int_string_and_zip_plus_four_are_normalized_before_matching():
    reference = pd.DataFrame(
        [
            {"zip_code": 1234, "zone_id": "ZONE_X", "county_fips": "00001", "cbsa_code": "00010", "state": "MA", "latitude": 42.0, "longitude": -71.0},
            {"zip_code": "01235-6789", "zone_id": "ZONE_Y", "county_fips": "00001", "cbsa_code": "00010", "state": "MA", "latitude": 42.1, "longitude": -71.1},
        ]
    )
    transactions = pd.DataFrame(_rows(zip_code="01235-0000", n=22))

    result = resolve_price_for_location("painting", "01234", transactions, reference, min_support_config={"nearest_zip": 100})

    assert result["normalized_zip"] == "01234"
    assert result["selected_geo_level"] == "county"
    assert result["selected_geo_id"] == "00001"


def test_high_coefficient_of_variation_rejects_local_support():
    transactions = pd.DataFrame(_rows(costs=[10.0] * 10 + [10000.0] * 10))

    result = resolve_price_for_location("painting", "34232", transactions, _geo_reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert any(item["geo_level"] == "zip" and item["reason"] == "cost_cv_too_high" for item in result["fallback_trace"])


def test_stale_recency_penalty_lowers_credibility_weight():
    fresh = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12, date="2026-06-01")), _geo_reference())
    stale = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12, date="2023-01-01")), _geo_reference())

    assert stale["selected_geo_level"] == "zip"
    assert stale["credibility_weight"] == fresh["credibility_weight"] == 0
    assert stale["credibility_breakdown"]["research_credibility_weight"] < (
        fresh["credibility_breakdown"]["research_credibility_weight"]
    )


def test_provider_geo_support_is_diagnostic_only():
    transactions = pd.DataFrame(_rows(n=12))
    provider = pd.DataFrame([{"provider_entity_id": "p1", "provider_geo_confidence_score": 0.0, "provider_geo_risk_score": 1.0}])

    base = resolve_price_for_location("painting", "34232", transactions, _geo_reference())
    with_provider = resolve_price_for_location("painting", "34232", transactions, _geo_reference(), provider_geo_support=provider)

    assert with_provider["selected_geo_level"] == base["selected_geo_level"]
    assert with_provider["support_count"] == base["support_count"]
    assert with_provider["final_estimate"] == base["final_estimate"]
    assert with_provider["provider_geo_support_summary"]["support_signal_only"]
    assert with_provider["metadata"]["provider_geo_ignored"]

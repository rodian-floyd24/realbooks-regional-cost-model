import math

import pandas as pd

from realbooks_cost_model.evaluation.geography_resolution_evaluation import (
    MODEL_CANDIDATE_ZONE,
    MODEL_SERVICE_CATEGORY,
    evaluate_geography_models,
)
from realbooks_cost_model.geo.candidate_pricing_zones import (
    assign_candidate_pricing_zone,
    get_local_candidate_pricing_zones,
)
from realbooks_cost_model.geo.distance_features import (
    distance_between_coordinates_miles,
    nearest_transaction_zip,
)
from realbooks_cost_model.geo.geographic_resolution import resolve_geography_stack
from realbooks_cost_model.geo.official_geography import resolve_official_geography
from realbooks_cost_model.geo.taxonomy import GeoPricingRole, GeoValidationStatus
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


def test_official_geography_payload_is_separate_from_candidate_zone_payload():
    reference = pd.DataFrame(
        [
            {
                "zip_code": "34243",
                "city": "Sarasota",
                "county_name": "Manatee",
                "state": "FL",
                "cbsa_code": "35840",
                "cbsa_name": "North Port-Bradenton-Sarasota, FL",
                "latitude": 27.39,
                "longitude": -82.45,
                "source_name": "test_crosswalk",
                "source_vintage": "2026",
            }
        ]
    )

    stack = resolve_geography_stack("34243", geo_reference=reference)
    payload = stack.to_dict()

    assert payload["official_geography"]["normalized_zip"] == "34243"
    assert payload["official_geography"]["geo_pricing_role"] == GeoPricingRole.REFERENCE_GEOGRAPHY.value
    assert payload["candidate_pricing_zone"]["zone_id"] == "CAND_LAKEWOOD_RANCH_EAST_MANATEE"
    assert payload["candidate_pricing_zone"]["pricing_role"] == GeoPricingRole.CANDIDATE_FEATURE.value
    assert payload["candidate_pricing_zone"]["validation_status"] == GeoValidationStatus.EXPERIMENTAL.value


def test_candidate_pricing_zones_default_to_experimental_not_canonical():
    zones = get_local_candidate_pricing_zones()

    assert zones
    assert assign_candidate_pricing_zone("34293").zone_name == "Venice / South Sarasota"
    for zone in zones:
        assert zone.validation_status != GeoValidationStatus.CANONICAL_VALIDATED.value
        assert zone.pricing_role != GeoPricingRole.CANONICAL_PRICING_ZONE.value


def test_distance_features_find_nearest_transaction_zip_from_static_centroids():
    reference = pd.DataFrame(
        [
            {"zip_code": "34233", "latitude": 27.30, "longitude": -82.45},
            {"zip_code": "34232", "latitude": 27.31, "longitude": -82.46},
            {"zip_code": "34293", "latitude": 27.05, "longitude": -82.40},
        ]
    )
    transactions = pd.DataFrame(
        [
            {"service_category": "flooring", "zip_code": "34232"},
            {"service_category": "flooring", "zip_code": "34232"},
            {"service_category": "flooring", "zip_code": "34293"},
        ]
    )

    assert math.isclose(distance_between_coordinates_miles(27.30, -82.45, 27.30, -82.45), 0.0)
    result = nearest_transaction_zip("34233", transactions, reference, service_category="flooring")

    assert result.nearest_known_zip == "34232"
    assert result.nearest_transaction_support_count == 2
    assert result.nearest_known_transaction_distance_miles is not None


def test_resolver_metadata_and_trace_identify_experimental_zone_without_changing_estimate():
    transactions = pd.DataFrame(
        [
            {
                "service_category": "flooring",
                "zip_code": "34232",
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "observed_cost": 1000 + index,
            }
            for index in range(16)
        ]
    )
    reference = pd.DataFrame(
        [
            {"zip_code": "34233", "zone_id": "CAND_SARASOTA_CORE_COASTAL", "state": "FL"},
            {"zip_code": "34232", "zone_id": "CAND_SARASOTA_CORE_COASTAL", "state": "FL"},
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "34233",
        transactions,
        reference,
        min_support_config={"nearest_zip": 100},
    )

    # Conservative by default: with no zone-validation results supplied the
    # candidate zone is diagnostic only — it appears in the trace and
    # metadata but never prices, and the resolver falls through to the
    # service-category baseline.
    assert result["selected_geo_level"] == "service_category_baseline"
    assert any(
        item["geo_level"] == "zone"
        and item["decision"] == "rejected"
        and item["reason"] == "zone_validation_not_supplied"
        for item in result["fallback_trace"]
    )
    assert any(
        item["geo_pricing_role"] == GeoPricingRole.CANDIDATE_FEATURE.value
        for item in result["fallback_trace"]
    )
    assert "no zone-validation results were supplied" in " ".join(result["warnings"])
    assert "ZONE_VALIDATION_NOT_SUPPLIED" in result["warning_codes"]


def test_missing_lat_lon_and_candidate_zone_do_not_break_county_fallback():
    transactions = pd.DataFrame(
        [
            {
                "service_category": "flooring",
                "zip_code": "99998",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "observed_cost": 1000 + index,
            }
            for index in range(21)
        ]
    )
    reference = pd.DataFrame(
        [
            {"zip_code": "99999", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
            {"zip_code": "99998", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "99999",
        transactions,
        reference,
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "county"
    assert result["latitude"] is None
    assert result["longitude"] is None
    assert result["candidate_pricing_zone"] is None
    assert result["geo_validation_status"] == GeoValidationStatus.CROSSWALK_VALIDATED.value


def test_evaluation_keeps_candidate_zones_experimental_unless_they_outperform_baseline():
    rows = []
    for index in range(20):
        rows.append({"amount": 100 + index, "service_category": "flooring", "zip_code": "34232", "county": "Sarasota", "cbsa_code": "35840"})
        rows.append({"amount": 120 + index, "service_category": "flooring", "zip_code": "34293", "county": "Sarasota", "cbsa_code": "35840"})
    result = evaluate_geography_models(pd.DataFrame(rows), min_support=5)
    metrics = result.metrics.set_index("model_name")

    assert MODEL_SERVICE_CATEGORY in metrics.index
    assert MODEL_CANDIDATE_ZONE in metrics.index
    assert "experimental" in result.candidate_zone_answer
    assert any("vendor-held-out" in limitation for limitation in result.limitations)

import pandas as pd

from realbooks_cost_model.pricing.provider_geo_support import build_provider_geo_support_features


def _entity(provider_id="provider_1", flags=None, precision="street"):
    return {
        "provider_entity_id": provider_id,
        "service_categories": ["plumbing"],
        "observed_search_areas": ["Sarasota"],
        "listing_instance_count": 1,
        "canonical_zip": "34232",
        "coordinate_precision": precision,
        "flags": flags or [],
        "evidence_listing_ids": ["listing_1"],
    }


def _listing(flags=None, precision="street"):
    return {
        "listing_id": "listing_1",
        "service_categories": ["plumbing"],
        "search_area": "Sarasota",
        "public_contact_zip": "34232",
        "coordinate_precision": precision,
        "flags": flags or [],
    }


def test_empty_input_handled_gracefully():
    result = build_provider_geo_support_features(pd.DataFrame(), pd.DataFrame())

    assert result.empty
    assert "support_signal_only" in result.columns


def test_support_signal_only_is_always_true():
    result = build_provider_geo_support_features(pd.DataFrame([_entity()]), pd.DataFrame([_listing()]))

    assert result["support_signal_only"].all()


def test_conflicts_increase_risk_score():
    clean = build_provider_geo_support_features(pd.DataFrame([_entity("clean")]), pd.DataFrame([_listing()]))
    conflict = build_provider_geo_support_features(
        pd.DataFrame([_entity("conflict", flags=["address_conflict", "suite_conflict"])]),
        pd.DataFrame([_listing(flags=["address_conflict", "suite_conflict"])]),
    )

    assert conflict.loc[0, "provider_geo_risk_score"] > clean.loc[0, "provider_geo_risk_score"]
    assert conflict.loc[0, "has_address_conflict"]
    assert conflict.loc[0, "has_suite_conflict"]


def test_service_area_and_zip_centroid_lower_confidence():
    clean = build_provider_geo_support_features(pd.DataFrame([_entity("clean")]), pd.DataFrame([_listing()]))
    risky = build_provider_geo_support_features(
        pd.DataFrame([_entity("risky", flags=["service_area_only", "zip_centroid_approximation"], precision="zip_centroid")]),
        pd.DataFrame([_listing(flags=["service_area_only", "zip_centroid_approximation"], precision="zip_centroid")]),
    )

    assert risky.loc[0, "provider_geo_confidence_score"] < clean.loc[0, "provider_geo_confidence_score"]
    assert risky.loc[0, "has_service_area_only"]
    assert risky.loc[0, "has_zip_centroid_only"]


def test_out_of_metro_hq_increases_risk():
    clean = build_provider_geo_support_features(pd.DataFrame([_entity("clean")]), pd.DataFrame([_listing()]))
    out_of_metro = build_provider_geo_support_features(
        pd.DataFrame([_entity("remote", flags=["out_of_metro_hq"])]),
        pd.DataFrame([_listing(flags=["out_of_metro_hq"])]),
    )

    assert out_of_metro.loc[0, "provider_geo_risk_score"] > clean.loc[0, "provider_geo_risk_score"]
    assert out_of_metro.loc[0, "has_out_of_metro_hq"]


def test_function_does_not_emit_pricing_or_zone_columns():
    result = build_provider_geo_support_features(pd.DataFrame([_entity()]), pd.DataFrame([_listing()]))

    forbidden = {"final_price", "price_estimate", "local_cost_factor", "zone_assignment", "region_zone_id"}
    assert forbidden.isdisjoint(result.columns)

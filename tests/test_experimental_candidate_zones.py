import pandas as pd
import pytest

from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo.experimental_candidate_zones import (
    construct_cost_behavior_clusters,
    construct_residual_candidate_zones,
    evaluate_residual_candidate_zones,
)
from realbooks_cost_model.geo.zone_registry import get_zone_vocabulary
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    DEFAULT_MIN_SUPPORT_CONFIG,
    resolve_price_for_location,
)


def test_administrative_geography_is_not_automatically_pricing_zone():
    data = _clusterable_transactions()
    data["county"] = "Sarasota"
    data["region_zone_id"] = "ADMIN_STATIC_ZONE"

    result = construct_residual_candidate_zones(
        data,
        support_floor=10,
        min_category_support=10,
        max_clusters=2,
    )

    assert not result.mapping.empty
    assert "county" not in result.mapping.columns
    assert "region_zone_id" not in result.mapping.columns
    assert set(result.mapping["candidate_zone"]).isdisjoint({"Sarasota", "ADMIN_STATIC_ZONE"})
    assert all(zone.startswith("EXP_RESIDUAL_") for zone in result.mapping["candidate_zone"])


def test_constructed_residual_clusters_are_experimental_not_canonical():
    result = construct_residual_candidate_zones(
        _clusterable_transactions(),
        support_floor=10,
        min_category_support=10,
        max_clusters=2,
    )

    assert not result.mapping.empty
    assert set(result.mapping["zone_status"]) == {"experimental"}
    assert set(result.mapping["validation_status"]) == {"not_validated"}
    assert set(result.mapping["canonical_for_pricing"]) == {False}

    registry_entry = get_zone_vocabulary("experimental_residual_candidate_zones")
    assert registry_entry is not None
    assert registry_entry.status == "experimental"
    assert registry_entry.canonical_for_pricing is False


def test_low_support_residual_cluster_is_flagged_sparse():
    result = construct_residual_candidate_zones(
        _clusterable_transactions(rows_per_zip=3),
        support_floor=25,
        min_category_support=1,
        max_clusters=2,
    )

    assert not result.support.empty
    assert "sparse" in set(result.support["sparsity_flag"])
    assert set(result.support["validation_status"]) == {"not_validated"}


def test_cost_behavior_clusters_are_descriptive_only():
    clusters = construct_cost_behavior_clusters(
        _clusterable_transactions(),
        support_floor=10,
        max_clusters=2,
    )

    assert not clusters.empty
    assert set(clusters["cluster_status"]) == {"descriptive_only"}
    assert set(clusters["canonical_for_pricing"]) == {False}


def test_candidate_generation_leaves_default_resolver_behavior_unchanged():
    transactions = pd.DataFrame(
        [
            {
                "service_category": "painting",
                "zip_code": "34232",
                "amount": 100.0 + idx,
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "zone_id": "SRQ_TEST",
            }
            for idx in range(12)
        ]
    )
    geo_reference = pd.DataFrame(
        [
            {
                "zip_code": "34232",
                "latitude": 27.3,
                "longitude": -82.47,
                "zone_id": "SRQ_TEST",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
            }
        ]
    )

    before_config = dict(DEFAULT_MIN_SUPPORT_CONFIG)
    baseline = resolve_price_for_location("painting", "34232", transactions, geo_reference)

    with_candidate_columns = transactions.assign(
        candidate_pricing_zone="EXP_RESIDUAL_PAINTING_0",
        experimental_candidate_zone="EXP_RESIDUAL_PAINTING_0",
    )
    experimental = resolve_price_for_location("painting", "34232", with_candidate_columns, geo_reference)

    assert DEFAULT_MIN_SUPPORT_CONFIG == before_config
    assert experimental["selected_geo_level"] == baseline["selected_geo_level"] == "zip"
    assert experimental["final_estimate"] == pytest.approx(baseline["final_estimate"])
    assert experimental["support_count"] == baseline["support_count"]


def test_evaluation_routes_out_of_scope_categories_to_baseline():
    data = _clusterable_transactions(rows_per_zip=15)
    low_support = pd.DataFrame(
        [
            {
                "observation_id": f"electrical_{idx}",
                "amount": 50.0 + idx,
                "service_category": "electrical",
                "zip_code": "34232",
            }
            for idx in range(6)
        ]
    )
    data = pd.concat([data, low_support], ignore_index=True)

    result = evaluate_residual_candidate_zones(
        data,
        config=sv.ValidationConfig(n_splits=3, test_size=0.5, seed=42, k=25, min_support=5, n_bootstrap=20),
        support_floor=10,
        min_category_support=20,
        max_clusters=2,
    )

    electrical = result.residuals[result.residuals["service_category"] == "electrical"]
    assert not electrical.empty
    assert set(electrical["candidate_zone"]) == {"UNZONED"}
    assert electrical["residual_zone_median"].equals(electrical[sv.MODEL_CATEGORY])
    assert "log_mae" in result.overall.columns


def _clusterable_transactions(rows_per_zip: int = 12) -> pd.DataFrame:
    rows = []
    specs = {
        "34232": 100.0,
        "34233": 110.0,
        "34285": 300.0,
        "34287": 320.0,
    }
    for zip_code, base in specs.items():
        for idx in range(rows_per_zip):
            rows.append(
                {
                    "observation_id": f"{zip_code}_{idx}",
                    "amount": base + (idx % 3),
                    "service_category": "repairs_maintenance",
                    "zip_code": zip_code,
                    "scope_quantity": float((idx % 4) + 1),
                }
            )
    return pd.DataFrame(rows)

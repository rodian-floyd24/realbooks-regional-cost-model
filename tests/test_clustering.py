from dataclasses import dataclass

import pandas as pd
import pytest

from realbooks_cost_model.geo.clustering import (
    build_geo_feature_matrix,
    build_hybrid_feature_matrix,
    cluster_zipcodes_agglomerative,
    cluster_zipcodes_dbscan,
    cluster_zipcodes_kmeans,
    _prepare_clustering_matrix,
)


@dataclass
class ClusterZipRecord:
    zip_code: str
    latitude: float | None
    longitude: float | None
    median_home_value: float | None = None
    label: str | None = None


def test_build_geo_feature_matrix_accepts_dicts_and_preserves_zip_strings():
    features = build_geo_feature_matrix(
        [
            {
                "zip_code": "03301",
                "latitude": 43.2081,
                "longitude": -71.5376,
                "median_home_value": 425000,
                "population_density": 700,
                "market_name": "Concord",
            }
        ]
    )

    assert list(features.columns) == [
        "zip_code",
        "latitude",
        "longitude",
        "median_home_value",
        "population_density",
    ]
    assert features.loc[0, "zip_code"] == "03301"
    assert isinstance(features.loc[0, "zip_code"], str)


def test_build_geo_feature_matrix_accepts_dataframe_and_excludes_nonnumeric_columns():
    features = build_geo_feature_matrix(
        pd.DataFrame(
            [
                {
                    "zip_code": "34232",
                    "latitude": 27.30,
                    "longitude": -82.47,
                    "distance_to_supplier": 5.5,
                    "zone_name": "Central",
                }
            ]
        )
    )

    assert "distance_to_supplier" in features.columns
    assert "zone_name" not in features.columns


def test_build_geo_feature_matrix_raises_on_missing_required_columns():
    with pytest.raises(ValueError):
        build_geo_feature_matrix(pd.DataFrame([{"zip_code": "34232", "latitude": 27.30}]))


def test_build_geo_feature_matrix_accepts_dataclass_objects():
    features = build_geo_feature_matrix(
        [ClusterZipRecord("34232", 27.30, -82.47, 500000, "Central")]
    )

    assert features.loc[0, "zip_code"] == "34232"
    assert "median_home_value" in features.columns
    assert "label" not in features.columns


def test_build_hybrid_feature_matrix_works_geo_only():
    features = build_hybrid_feature_matrix(_sample_zip_records())

    assert list(features["zip_code"]) == ["34232", "34233", "34285", "34287"]
    assert "latitude" in features.columns


def test_build_hybrid_feature_matrix_merges_cost_features_by_normalized_zip():
    features = build_hybrid_feature_matrix(
        _sample_zip_records(),
        cost_features=[
            {
                "zip_code": "34232-1234",
                "avg_painting_cost_per_sqft": 2.0,
                "transaction_count": 10,
                "ignored_text": "x",
            }
        ],
        geo_weight=2.0,
        cost_weight=0.5,
    )

    row = features.loc[features["zip_code"] == "34232"].iloc[0]

    assert row["latitude"] == pytest.approx(27.30)
    assert row["avg_painting_cost_per_sqft"] == pytest.approx(2.0)
    assert row["transaction_count"] == pytest.approx(10)
    assert "ignored_text" not in features.columns


def test_build_hybrid_feature_matrix_rejects_negative_geo_weight():
    with pytest.raises(ValueError):
        build_hybrid_feature_matrix(_sample_zip_records(), geo_weight=-1)


def test_build_hybrid_feature_matrix_rejects_negative_cost_weight():
    with pytest.raises(ValueError):
        build_hybrid_feature_matrix(_sample_zip_records(), cost_weight=-1)


def test_cluster_zipcodes_kmeans_returns_expected_shape_and_is_deterministic():
    features = build_geo_feature_matrix(_sample_zip_records())

    first = cluster_zipcodes_kmeans(features, n_clusters=2, random_state=42)
    second = cluster_zipcodes_kmeans(features, n_clusters=2, random_state=42)

    assert list(first.columns) == ["zip_code", "cluster_id"]
    assert len(first) == 4
    assert first.equals(second)
    assert all(isinstance(zip_code, str) for zip_code in first["zip_code"])


def test_clustering_accepts_numeric_looking_string_features():
    features = pd.DataFrame(
        {
            "zip_code": ["34232", "34233", "34285"],
            "latitude": ["27.30", "27.27", "27.10"],
            "longitude": ["-82.47", "-82.48", "-82.45"],
        }
    )

    clustered = cluster_zipcodes_kmeans(features, n_clusters=2, random_state=42)

    assert list(clustered.columns) == ["zip_code", "cluster_id"]
    assert len(clustered) == 3
    assert all(isinstance(zip_code, str) for zip_code in clustered["zip_code"])


def test_cluster_zipcodes_kmeans_rejects_invalid_cluster_count():
    features = build_geo_feature_matrix(_sample_zip_records())

    with pytest.raises(ValueError):
        cluster_zipcodes_kmeans(features, n_clusters=0)

    with pytest.raises(ValueError):
        cluster_zipcodes_kmeans(features, n_clusters=5)


def test_cluster_zipcodes_agglomerative_returns_rows_and_rejects_invalid_count():
    features = build_geo_feature_matrix(_sample_zip_records())
    clustered = cluster_zipcodes_agglomerative(features, n_clusters=2)

    assert len(clustered) == 4
    assert list(clustered.columns) == ["zip_code", "cluster_id"]

    with pytest.raises(ValueError):
        cluster_zipcodes_agglomerative(features, n_clusters=0)


def test_cluster_zipcodes_dbscan_returns_rows_and_validates_parameters():
    features = build_geo_feature_matrix(_sample_zip_records())
    clustered = cluster_zipcodes_dbscan(features, eps=2.0, min_samples=1)

    assert len(clustered) == 4
    assert list(clustered.columns) == ["zip_code", "cluster_id"]
    assert -1 in set(clustered["cluster_id"]) or all(clustered["cluster_id"] >= 0)

    with pytest.raises(ValueError):
        cluster_zipcodes_dbscan(features, eps=0, min_samples=1)

    with pytest.raises(ValueError):
        cluster_zipcodes_dbscan(features, eps=1, min_samples=0)


def test_missing_values_do_not_crash_clustering_when_median_imputation_is_possible():
    features = build_geo_feature_matrix(
        [
            {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "34233", "latitude": None, "longitude": -82.48},
            {"zip_code": "34285", "latitude": 27.10, "longitude": None},
        ]
    )

    clustered = cluster_zipcodes_kmeans(features, n_clusters=2)

    assert len(clustered) == 3


def test_prepare_clustering_matrix_rejects_zip_only_or_missing_zip_features():
    with pytest.raises(ValueError):
        _prepare_clustering_matrix(pd.DataFrame({"zip_code": ["34232"]}))

    with pytest.raises(ValueError):
        _prepare_clustering_matrix(pd.DataFrame({"latitude": [27.30]}))


def test_prepare_clustering_matrix_accepts_numeric_looking_string_columns():
    zip_codes, matrix = _prepare_clustering_matrix(
        pd.DataFrame(
            {
                "zip_code": ["34232", "34233"],
                "numeric_string": ["1.0", "2.0"],
                "ignored_text": ["a", "b"],
            }
        )
    )

    assert list(zip_codes) == ["34232", "34233"]
    assert matrix.shape == (2, 1)


def test_prepare_clustering_matrix_converts_numeric_looking_strings_and_excludes_zip():
    zip_codes, matrix = _prepare_clustering_matrix(
        pd.DataFrame(
            {
                "zip_code": ["34232", "34233", "34285"],
                "latitude": ["27.30", "27.27", "27.10"],
                "longitude": ["-82.47", "-82.48", "-82.45"],
            }
        )
    )

    assert list(zip_codes) == ["34232", "34233", "34285"]
    assert matrix.shape == (3, 2)


def test_prepare_clustering_matrix_never_uses_zip_code_as_numeric_feature():
    with pytest.raises(ValueError):
        _prepare_clustering_matrix(pd.DataFrame({"zip_code": ["34232", "34233"]}))


def test_hybrid_feature_group_weights_apply_after_standardization():
    features = build_hybrid_feature_matrix(
        _sample_zip_records(),
        cost_features=[
            {"zip_code": "34232", "avg_painting_cost_per_sqft": 1.0},
            {"zip_code": "34233", "avg_painting_cost_per_sqft": 2.0},
            {"zip_code": "34285", "avg_painting_cost_per_sqft": 3.0},
            {"zip_code": "34287", "avg_painting_cost_per_sqft": 4.0},
        ],
        geo_weight=1.0,
        cost_weight=0.0,
    )

    _, matrix = _prepare_clustering_matrix(features)

    assert matrix[:, -1].tolist() == pytest.approx([0.0, 0.0, 0.0, 0.0])


def test_geo_weight_zero_gives_geography_features_zero_influence_after_standardization():
    features = build_hybrid_feature_matrix(
        _sample_zip_records(),
        cost_features=[
            {"zip_code": "34232", "avg_painting_cost_per_sqft": 1.0},
            {"zip_code": "34233", "avg_painting_cost_per_sqft": 2.0},
            {"zip_code": "34285", "avg_painting_cost_per_sqft": 3.0},
            {"zip_code": "34287", "avg_painting_cost_per_sqft": 4.0},
        ],
        geo_weight=0.0,
        cost_weight=1.0,
    )

    _, matrix = _prepare_clustering_matrix(features)

    assert matrix[:, 0].tolist() == pytest.approx([0.0, 0.0, 0.0, 0.0])
    assert matrix[:, 1].tolist() == pytest.approx([0.0, 0.0, 0.0, 0.0])


def _sample_zip_records():
    return [
        {"zip_code": "34232", "latitude": 27.30, "longitude": -82.47},
        {"zip_code": "34233", "latitude": 27.27, "longitude": -82.48},
        {"zip_code": "34285", "latitude": 27.10, "longitude": -82.45},
        {"zip_code": "34287", "latitude": 27.05, "longitude": -82.25},
    ]

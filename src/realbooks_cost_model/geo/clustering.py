from collections.abc import Iterable, Mapping
from dataclasses import asdict, is_dataclass
from typing import Any

import pandas as pd
from sklearn.cluster import AgglomerativeClustering, DBSCAN, KMeans
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


ZIP_CODE_COLUMN = "zip_code"
REQUIRED_GEO_COLUMNS = [ZIP_CODE_COLUMN, "latitude", "longitude"]
OPTIONAL_GEO_NUMERIC_COLUMNS = [
    "median_home_value",
    "population_density",
    "distance_to_supplier",
    "distance_to_home_depot",
    "distance_to_lowes",
]
DEFAULT_COST_NUMERIC_COLUMNS = [
    "avg_drywall_labor_cost",
    "avg_painting_cost_per_sqft",
    "avg_flooring_cost_per_sqft",
    "avg_hvac_cost",
    "material_cost_index",
    "labor_cost_index",
    "transaction_count",
]
FEATURE_GROUP_WEIGHTS_ATTR = "feature_group_weights"
GEO_FEATURE_COLUMNS = {"latitude", "longitude", *OPTIONAL_GEO_NUMERIC_COLUMNS}
FEATURE_GROUP_GEO = "geo"
FEATURE_GROUP_COST = "cost"


def build_geo_feature_matrix(zip_records: Iterable[Any] | pd.DataFrame) -> pd.DataFrame:
    """
    Build geography-first ZIP feature matrix for exploratory clustering.

    ZIP code is preserved as a string identifier and is never used as a numeric
    feature. Nonnumeric columns other than `zip_code` are excluded.
    """
    records = _coerce_records_to_dataframe(zip_records)
    _validate_required_columns(records, REQUIRED_GEO_COLUMNS)

    feature_df = pd.DataFrame()
    feature_df[ZIP_CODE_COLUMN] = records[ZIP_CODE_COLUMN].map(normalize_zip_code)

    candidate_columns = [
        "latitude",
        "longitude",
        *OPTIONAL_GEO_NUMERIC_COLUMNS,
    ]

    for column in candidate_columns:
        if column in records.columns:
            numeric_values = pd.to_numeric(records[column], errors="coerce")

            if _has_numeric_signal(numeric_values):
                feature_df[column] = numeric_values

    return feature_df


def build_hybrid_feature_matrix(
    zip_records: Iterable[Any] | pd.DataFrame,
    cost_features: Iterable[Any] | pd.DataFrame | None = None,
    geo_weight: float = 1.0,
    cost_weight: float = 0.0,
) -> pd.DataFrame:
    """
    Build geography plus optional cost-behavior feature matrix.

    Geographic and cost feature groups are tracked so clustering preparation can
    apply weights after imputation and standardization. ZIP code is never
    weighted or included in the numeric clustering matrix.
    """
    if geo_weight < 0:
        raise ValueError("geo_weight must be nonnegative.")

    if cost_weight < 0:
        raise ValueError("cost_weight must be nonnegative.")

    geo_features = build_geo_feature_matrix(zip_records)
    result = geo_features.copy()
    feature_group_weights = {
        column: geo_weight
        for column in result.columns
        if column != ZIP_CODE_COLUMN
    }

    if cost_features is None:
        result.attrs[FEATURE_GROUP_WEIGHTS_ATTR] = feature_group_weights
        return result

    cost_df = _coerce_records_to_dataframe(cost_features)
    _validate_required_columns(cost_df, [ZIP_CODE_COLUMN])
    cost_df = cost_df.copy()
    cost_df[ZIP_CODE_COLUMN] = cost_df[ZIP_CODE_COLUMN].map(normalize_zip_code)

    cost_numeric_columns = [
        column
        for column in DEFAULT_COST_NUMERIC_COLUMNS
        if column in cost_df.columns
    ]

    for column in cost_numeric_columns:
        cost_df[column] = pd.to_numeric(cost_df[column], errors="coerce")

    cost_numeric_columns = [
        column
        for column in cost_numeric_columns
        if _has_numeric_signal(cost_df[column])
    ]

    cost_subset = cost_df[[ZIP_CODE_COLUMN, *cost_numeric_columns]].copy()
    for column in cost_numeric_columns:
        feature_group_weights[column] = cost_weight

    merged = result.merge(cost_subset, on=ZIP_CODE_COLUMN, how="left")
    merged.attrs[FEATURE_GROUP_WEIGHTS_ATTR] = feature_group_weights
    return merged


def cluster_zipcodes_kmeans(
    zip_features: pd.DataFrame,
    n_clusters: int,
    random_state: int = 42,
) -> pd.DataFrame:
    """Cluster ZIP codes with deterministic KMeans."""
    _validate_cluster_count(n_clusters, len(zip_features))
    zip_codes, matrix = _prepare_clustering_matrix(zip_features)
    model = KMeans(n_clusters=n_clusters, random_state=random_state, n_init=10)
    cluster_ids = model.fit_predict(matrix)

    return pd.DataFrame({ZIP_CODE_COLUMN: zip_codes, "cluster_id": cluster_ids})


def cluster_zipcodes_agglomerative(
    zip_features: pd.DataFrame,
    n_clusters: int,
) -> pd.DataFrame:
    """Cluster ZIP codes with agglomerative clustering."""
    _validate_cluster_count(n_clusters, len(zip_features))
    zip_codes, matrix = _prepare_clustering_matrix(zip_features)
    model = AgglomerativeClustering(n_clusters=n_clusters)
    cluster_ids = model.fit_predict(matrix)

    return pd.DataFrame({ZIP_CODE_COLUMN: zip_codes, "cluster_id": cluster_ids})


def cluster_zipcodes_dbscan(
    zip_features: pd.DataFrame,
    eps: float,
    min_samples: int,
) -> pd.DataFrame:
    """Cluster ZIP codes with DBSCAN; cluster ID -1 may indicate noise."""
    if eps <= 0:
        raise ValueError("eps must be positive.")

    if min_samples < 1:
        raise ValueError("min_samples must be at least 1.")

    zip_codes, matrix = _prepare_clustering_matrix(zip_features)
    model = DBSCAN(eps=eps, min_samples=min_samples)
    cluster_ids = model.fit_predict(matrix)

    return pd.DataFrame({ZIP_CODE_COLUMN: zip_codes, "cluster_id": cluster_ids})


def _prepare_clustering_matrix(zip_features: pd.DataFrame) -> tuple[pd.Series, Any]:
    """
    Prepare ZIP clustering features with median imputation and standardization.

    `zip_code` is validated and returned separately; it is never part of the
    numeric clustering matrix.
    """
    if ZIP_CODE_COLUMN not in zip_features.columns:
        raise ValueError("zip_features must contain a zip_code column.")

    zip_codes = zip_features[ZIP_CODE_COLUMN].map(normalize_zip_code)
    candidate_columns = [
        column
        for column in zip_features.columns
        if column != ZIP_CODE_COLUMN
    ]

    if not candidate_columns:
        raise ValueError("At least one numeric feature column is required.")

    numeric_features = zip_features[candidate_columns].apply(pd.to_numeric, errors="coerce")

    usable_columns = [
        column
        for column in numeric_features.columns
        if _has_numeric_signal(numeric_features[column])
    ]

    if not usable_columns:
        raise ValueError("At least one numeric feature column must contain a valid value.")

    numeric_features = numeric_features[usable_columns]
    imputed = SimpleImputer(strategy="median").fit_transform(numeric_features)
    transformed = pd.DataFrame(
        StandardScaler().fit_transform(imputed),
        columns=usable_columns,
        index=numeric_features.index,
    )
    transformed = _apply_post_standardization_weights(transformed, zip_features)

    return zip_codes, transformed.to_numpy()


def _coerce_records_to_dataframe(records: Iterable[Any] | pd.DataFrame) -> pd.DataFrame:
    if isinstance(records, pd.DataFrame):
        return records.copy()

    return pd.DataFrame([_record_to_dict(record) for record in records])


def _record_to_dict(record: Any) -> dict[str, Any]:
    if isinstance(record, Mapping):
        return dict(record)

    if is_dataclass(record):
        return asdict(record)

    if hasattr(record, "model_dump"):
        return record.model_dump()

    return dict(vars(record))


def _validate_required_columns(records: pd.DataFrame, required_columns: list[str]) -> None:
    missing_columns = [column for column in required_columns if column not in records.columns]

    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")


def _numeric_feature_columns(features: pd.DataFrame) -> list[str]:
    return [
        column
        for column in features.columns
        if column != ZIP_CODE_COLUMN and pd.api.types.is_numeric_dtype(features[column])
    ]


def _apply_post_standardization_weights(
    transformed_features: pd.DataFrame,
    source_features: pd.DataFrame,
) -> pd.DataFrame:
    weights = source_features.attrs.get(FEATURE_GROUP_WEIGHTS_ATTR, {})

    if not weights:
        return transformed_features

    weighted_features = transformed_features.copy()

    for column in weighted_features.columns:
        weighted_features[column] = weighted_features[column] * float(weights.get(column, 1.0))

    return weighted_features


def _has_numeric_signal(values: pd.Series) -> bool:
    return values.notna().any()


def _validate_cluster_count(n_clusters: int, n_rows: int) -> None:
    if n_clusters < 1:
        raise ValueError("n_clusters must be at least 1.")

    if n_clusters > n_rows:
        raise ValueError("n_clusters cannot exceed the number of ZIP rows.")

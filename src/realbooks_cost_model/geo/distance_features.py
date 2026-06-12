"""Distance-based geography features for sparse fallback diagnostics."""

from __future__ import annotations

from typing import Any

import pandas as pd

from realbooks_cost_model.geo.distance import haversine_distance_miles, safe_haversine_distance_miles
from realbooks_cost_model.geo.geography_schema import DistanceFeatureResult
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


def distance_between_coordinates_miles(
    lat1: Any,
    lon1: Any,
    lat2: Any,
    lon2: Any,
) -> float:
    """Return haversine distance in miles between two coordinates."""
    return haversine_distance_miles(lat1, lon1, lat2, lon2)


def nearest_transaction_zip(
    query_zip: Any,
    transactions: pd.DataFrame,
    zip_reference: pd.DataFrame,
    service_category: str | None = None,
    max_distance_miles: float | None = None,
) -> DistanceFeatureResult:
    """Find nearest transaction ZIP by ZIP-centroid distance.

    This diagnostic uses only local fixture/reference coordinates. It does not
    call geocoding APIs and returns an empty result when coordinates are absent.
    """
    try:
        normalized_query = normalize_zip_code(query_zip)
    except ValueError:
        return DistanceFeatureResult(warning="invalid_query_zip")
    if transactions.empty or zip_reference.empty:
        return DistanceFeatureResult(warning="missing_transaction_or_reference_data")
    required = {"zip_code", "latitude", "longitude"}
    if not required.issubset(zip_reference.columns) or "zip_code" not in transactions.columns:
        return DistanceFeatureResult(warning="zip_centroid_reference_unavailable")

    reference = _normalized_reference(zip_reference)
    query_rows = reference[reference["zip_code"] == normalized_query]
    if query_rows.empty:
        return DistanceFeatureResult(warning="query_zip_missing_from_reference")
    query = query_rows.iloc[0]

    tx = transactions.copy()
    tx["_zip"] = tx["zip_code"].map(_zip_or_none)
    if service_category is not None and "service_category" in tx.columns:
        service = str(service_category).strip().lower()
        tx = tx[tx["service_category"].astype(str).str.lower() == service]
    counts = tx.dropna(subset=["_zip"]).groupby("_zip").size().to_dict()
    best_zip = None
    best_distance = None
    for candidate_zip, support_count in counts.items():
        if candidate_zip == normalized_query or support_count <= 0:
            continue
        rows = reference[reference["zip_code"] == candidate_zip]
        if rows.empty:
            continue
        row = rows.iloc[0]
        distance = safe_haversine_distance_miles(
            query["latitude"],
            query["longitude"],
            row["latitude"],
            row["longitude"],
        )
        if distance is None:
            continue
        if max_distance_miles is not None and distance > max_distance_miles:
            continue
        if best_distance is None or distance < best_distance:
            best_zip = candidate_zip
            best_distance = float(distance)

    if best_zip is None or best_distance is None:
        return DistanceFeatureResult(warning="no_transaction_zip_with_distance")
    warning = None
    if best_distance > 25:
        warning = "nearest_transaction_zip_is_more_than_25_miles_away"
    return DistanceFeatureResult(
        nearest_known_zip=best_zip,
        nearest_known_transaction_distance_miles=best_distance,
        nearest_transaction_support_count=int(counts.get(best_zip, 0)),
        warning=warning,
    )


def _normalized_reference(zip_reference: pd.DataFrame) -> pd.DataFrame:
    reference = zip_reference.copy()
    reference["zip_code"] = reference["zip_code"].map(_zip_or_none)
    return reference[reference["zip_code"].notna()].drop_duplicates("zip_code")


def _zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None

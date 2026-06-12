from __future__ import annotations

from typing import Any

import pandas as pd

from realbooks_cost_model.geo.distance import safe_haversine_distance_miles
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


def find_nearest_zip_with_credible_support(
    query_zip: str,
    support_table: pd.DataFrame,
    zip_reference: pd.DataFrame,
    service_category: str,
    min_support: int,
    max_distance_miles: float = 25.0,
) -> dict[str, Any] | None:
    """Find the nearest ZIP with credible same-service support."""
    try:
        normalized_query = normalize_zip_code(query_zip)
    except ValueError:
        return None
    required = {"zip_code", "latitude", "longitude"}
    if support_table.empty or not required.issubset(zip_reference.columns):
        return None
    service = str(service_category).strip().lower()
    candidates = support_table[
        (support_table["service_category"] == service)
        & (support_table["geo_level"] == "zip")
        & (support_table["is_credible"].astype(bool))
        & (support_table["support_count"] >= min_support)
    ].copy()
    if candidates.empty:
        return None

    reference = zip_reference.copy()
    reference["zip_code"] = reference["zip_code"].map(_zip_or_none)
    query_rows = reference[reference["zip_code"] == normalized_query]
    if query_rows.empty:
        return None
    query_row = query_rows.iloc[0]
    best: dict[str, Any] | None = None
    for _, candidate in candidates.iterrows():
        candidate_zip = _zip_or_none(candidate["geo_id"])
        if candidate_zip is None or candidate_zip == normalized_query:
            continue
        candidate_rows = reference[reference["zip_code"] == candidate_zip]
        if candidate_rows.empty:
            continue
        candidate_row = candidate_rows.iloc[0]
        distance = safe_haversine_distance_miles(
            query_row["latitude"],
            query_row["longitude"],
            candidate_row["latitude"],
            candidate_row["longitude"],
        )
        if distance is None or distance > max_distance_miles:
            continue
        if best is None or distance < best["distance_miles"]:
            best = {
                "query_zip": normalized_query,
                "matched_zip": candidate_zip,
                "distance_miles": float(distance),
                "support_count": int(candidate["support_count"]),
                "method": "nearest_zip_credible_support",
                "warning": "ZIP-level price inherited from nearest ZIP with credible support.",
            }
    return best


def _zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None

"""Multi-resolution geography stack assembly for resolver/reporting payloads."""

from __future__ import annotations

from typing import Any

import pandas as pd

from realbooks_cost_model.geo.candidate_pricing_zones import (
    assert_not_canonical,
    assign_candidate_pricing_zone,
)
from realbooks_cost_model.geo.distance_features import nearest_transaction_zip
from realbooks_cost_model.geo.geography_schema import DistanceFeatureResult, GeographyResolution
from realbooks_cost_model.geo.official_geography import resolve_official_geography


def resolve_geography_stack(
    zip_code: Any = None,
    geo_reference: pd.DataFrame | None = None,
    transactions: pd.DataFrame | None = None,
    service_category: str | None = None,
    latitude: Any = None,
    longitude: Any = None,
    city: str | None = None,
    county: str | None = None,
    state: str | None = None,
    cbsa_code: str | None = None,
    cbsa_name: str | None = None,
    fallback_trace: list[dict[str, Any]] | None = None,
) -> GeographyResolution:
    """Build a full geography metadata payload for one sparse location input."""
    official = resolve_official_geography(
        zip_code=zip_code,
        geo_reference=geo_reference,
        latitude=latitude,
        longitude=longitude,
        city=city,
        county=county,
        state=state,
        cbsa_code=cbsa_code,
        cbsa_name=cbsa_name,
    )
    candidate = assign_candidate_pricing_zone(official.normalized_zip)
    assert_not_canonical(candidate)
    distance = (
        nearest_transaction_zip(
            official.normalized_zip,
            transactions,
            geo_reference,
            service_category=service_category,
        )
        if transactions is not None and geo_reference is not None and official.normalized_zip
        else None
    )
    return GeographyResolution(
        official_geography=official,
        candidate_pricing_zone=candidate,
        distance_features=distance if distance is not None else DistanceFeatureResult(),
        fallback_trace=tuple(fallback_trace or ()),
    )

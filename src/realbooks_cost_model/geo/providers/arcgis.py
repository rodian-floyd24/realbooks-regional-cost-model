"""Shared ArcGIS REST helpers (county GIS and FEMA NFHL adapters).

Point-in-polygon feature queries against live ArcGIS FeatureServer/MapServer
layers. Service URLs were discovered from each host's REST services directory
(``.../rest/services?f=json``) and verified live — never guessed — and every
base URL can be overridden via environment variable.
"""

from __future__ import annotations

import json
from typing import Any

from realbooks_cost_model.geo.providers import http


def query_point_features(
    layer_url: str,
    *,
    latitude: float,
    longitude: float,
    out_fields: str = "*",
    buffer_meters: float = 0.0,
    rate_key: str | None = None,
    result_record_count: int = 3,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Query an ArcGIS layer for features intersecting a WGS84 point.

    ``buffer_meters`` adds a small search distance — some county parcel layers
    (e.g. Sarasota, stored in EPSG:2882 feet) miss exact-point intersects at
    their tolerance, so a few meters of buffer makes point lookups reliable.
    Returns ``(features, warnings)``; never raises.
    """
    geometry = json.dumps(
        {"x": longitude, "y": latitude, "spatialReference": {"wkid": 4326}}
    )
    params: dict[str, Any] = {
        "geometry": geometry,
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": out_fields,
        "returnGeometry": "false",
        "resultRecordCount": result_record_count,
        "f": "json",
    }
    if buffer_meters > 0:
        params["distance"] = buffer_meters
        params["units"] = "esriSRUnit_Meter"

    payload, warnings = http.fetch_json(
        f"{layer_url.rstrip('/')}/query", params, rate_key=rate_key or layer_url
    )
    if payload is None:
        return [], warnings
    if isinstance(payload, dict) and payload.get("error"):
        message = (payload["error"] or {}).get("message", "unknown ArcGIS error")
        return [], warnings + [f"{rate_key or layer_url}: ArcGIS error ({message})"]
    features = payload.get("features", []) if isinstance(payload, dict) else []
    return features, warnings


def first_attributes(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Attributes of the first feature, or empty dict."""
    if not features:
        return {}
    return features[0].get("attributes", {}) or {}


def pick(attributes: dict[str, Any], *candidates: str) -> Any:
    """First non-empty attribute among case-insensitive candidate keys."""
    lowered = {str(k).lower(): v for k, v in attributes.items()}
    for name in candidates:
        value = lowered.get(name.lower())
        if value not in (None, "", " ", -9999, -9999.0):
            return value
    return None

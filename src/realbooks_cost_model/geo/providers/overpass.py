"""OSM Overpass adapter — building-supply access context (keyless).

Live endpoint verified near Sarasota (returned Home Depot, Lowe's, Ace):
``POST https://overpass-api.de/api/interpreter``.

Fair-use policy honored: one bounded query per lookup (10-mile radius,
25 s server timeout), a minimum interval between live calls, and aggressive
on-disk caching in the shared HTTP layer. Heavy/uncached querying is
prohibited; live queries never run in the default test suite.

Supplier proximity is access **context** only — never a price observation.
"""

from __future__ import annotations

import os

from realbooks_cost_model.geo.providers import http
from realbooks_cost_model.geo.providers.base import GeoProvider, haversine_miles
from realbooks_cost_model.geo.schemas import LocationQuery, ProviderResult, SupplierContext

DEFAULT_BASE_URL = "https://overpass-api.de/api/interpreter"
BASE_URL_ENV_VAR = "OVERPASS_BASE_URL"
RADIUS_METERS_10MI = 16093
MIN_INTERVAL_SECONDS = 2.0

BIG_BOX_BRANDS = ("the home depot", "home depot", "lowe's", "lowes", "menards")


class OverpassSupplierProvider(GeoProvider):
    name = "overpass_suppliers"
    required_env_vars: tuple[str, ...] = ()  # keyless

    @property
    def base_url(self) -> str:
        return os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not query.has_point:
            return self.unavailable("requires a lat/lon point (geocode first)")
        lat, lon = query.latitude, query.longitude

        overpass_query = (
            f"[out:json][timeout:25];("
            f'node["shop"~"doityourself|hardware|trade"](around:{RADIUS_METERS_10MI},{lat},{lon});'
            f'way["shop"~"doityourself|hardware|trade"](around:{RADIUS_METERS_10MI},{lat},{lon});'
            f");out center 100;"
        )
        payload, warnings = http.fetch_json(
            self.base_url,
            method="POST",
            form_data={"data": overpass_query},
            rate_key=self.name,
            min_interval=MIN_INTERVAL_SECONDS,
            timeout=40.0,
        )
        if payload is None:
            return ProviderResult(provider=self.name, ok=False, warnings=warnings)

        suppliers: list[tuple[float, bool]] = []  # (distance_miles, is_big_box)
        for element in payload.get("elements", []):
            element_lat = element.get("lat") or (element.get("center") or {}).get("lat")
            element_lon = element.get("lon") or (element.get("center") or {}).get("lon")
            if element_lat is None or element_lon is None:
                continue
            tags = element.get("tags") or {}
            label = f"{tags.get('brand', '')} {tags.get('name', '')}".lower()
            is_big_box = any(brand in label for brand in BIG_BOX_BRANDS)
            distance = haversine_miles(lat, lon, element_lat, element_lon)
            suppliers.append((distance, is_big_box))

        big_box_distances = sorted(d for d, big in suppliers if big)
        context = SupplierContext(
            nearest_big_box_supplier_miles=(
                round(big_box_distances[0], 2) if big_box_distances else None
            ),
            supplier_count_5mi=sum(1 for d, _ in suppliers if d <= 5.0),
            supplier_count_10mi=sum(1 for d, _ in suppliers if d <= 10.0),
            provider=self.name,
            warnings=(
                [] if suppliers else ["no building-supply locations found within 10 miles"]
            ),
        )
        return ProviderResult(provider=self.name, supplier_context=context, warnings=warnings)

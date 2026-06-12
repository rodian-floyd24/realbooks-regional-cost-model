"""Paid/optional provider adapters: Regrid, ATTOM, Google Geocoding, Places.

Real clients against each vendor's documented endpoint, but strictly
env-gated: ``is_configured()`` is False without credentials, the MVP never
requires them, and unit tests mock the HTTP layer. Never hard-code keys
(Invariant 2); all are read from the environment at call time.

One module for all four keeps the optional surface small — each adapter is
~40 lines and they share nothing beyond the base class.
"""

from __future__ import annotations

import os

from realbooks_cost_model.geo.providers import http
from realbooks_cost_model.geo.providers.base import GeoProvider, haversine_miles
from realbooks_cost_model.geo.schemas import (
    CanonicalLocation,
    LocationQuery,
    PropertyContext,
    ProviderResult,
    SupplierContext,
)

REGRID_TOKEN_ENV = "REGRID_API_TOKEN"
ATTOM_KEY_ENV = "ATTOM_API_KEY"
GOOGLE_KEY_ENV = "GOOGLE_MAPS_API_KEY"


class RegridParcelProvider(GeoProvider):
    """Regrid parcel API: https://app.regrid.com/api/v2/parcels/point"""

    name = "regrid"
    required_env_vars = (REGRID_TOKEN_ENV,)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not self.is_configured():
            return self.not_configured()
        if not query.has_point:
            return self.unavailable("requires a lat/lon point")
        payload, warnings = http.fetch_json(
            os.environ.get("REGRID_BASE_URL", "https://app.regrid.com/api/v2/parcels/point"),
            {
                "lat": query.latitude,
                "lon": query.longitude,
                "token": os.environ[REGRID_TOKEN_ENV],
            },
            rate_key=self.name,
        )
        features = ((payload or {}).get("parcels") or {}).get("features") or []
        if not features:
            return ProviderResult(
                provider=self.name, ok=False,
                warnings=warnings + [f"{self.name}: no parcel at point"],
            )
        fields = (features[0].get("properties") or {}).get("fields") or {}
        context = PropertyContext(
            parcel_id=fields.get("parcelnumb"),
            property_type=fields.get("usedesc"),
            land_use=fields.get("zoning_description") or fields.get("lbcs_activity_desc"),
            zoning=fields.get("zoning"),
            year_built=_to_int(fields.get("yearbuilt")),
            building_area_sqft=_to_float(fields.get("ll_bldg_footprint_sqft")),
            lot_area_sqft=_to_float(fields.get("ll_gissqft")),
            subdivision=fields.get("subdivision"),
            neighborhood=fields.get("neighborhood"),
            provider=self.name,
        )
        return ProviderResult(provider=self.name, property_context=context, warnings=warnings)


class AttomPropertyProvider(GeoProvider):
    """ATTOM property API: /propertyapi/v1.0.0/property/basicprofile"""

    name = "attom"
    required_env_vars = (ATTOM_KEY_ENV,)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not self.is_configured():
            return self.not_configured()
        if not query.has_point:
            return self.unavailable("requires a lat/lon point")
        payload, warnings = http.fetch_json(
            os.environ.get(
                "ATTOM_BASE_URL",
                "https://api.gateway.attomdata.com/propertyapi/v1.0.0/property/basicprofile",
            ),
            {"latitude": query.latitude, "longitude": query.longitude, "radius": 0.05},
            headers={"apikey": os.environ[ATTOM_KEY_ENV]},
            rate_key=self.name,
        )
        properties = (payload or {}).get("property") or []
        if not properties:
            return ProviderResult(
                provider=self.name, ok=False,
                warnings=warnings + [f"{self.name}: no property at point"],
            )
        record = properties[0]
        summary = record.get("summary") or {}
        building = (record.get("building") or {}).get("size") or {}
        lot = record.get("lot") or {}
        context = PropertyContext(
            parcel_id=((record.get("identifier") or {}).get("apn")),
            property_type=summary.get("proptype") or summary.get("propclass"),
            land_use=summary.get("propLandUse"),
            year_built=_to_int(summary.get("yearbuilt")),
            building_area_sqft=_to_float(building.get("universalsize")),
            lot_area_sqft=_to_float(lot.get("lotsize2")),
            provider=self.name,
        )
        return ProviderResult(provider=self.name, property_context=context, warnings=warnings)


class GoogleGeocodingProvider(GeoProvider):
    """Google Geocoding API — secondary geocoder behind the keyless Census one."""

    name = "google_geocoding"
    required_env_vars = (GOOGLE_KEY_ENV,)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not self.is_configured():
            return self.not_configured()
        if not query.address:
            return self.unavailable("requires an address")
        payload, warnings = http.fetch_json(
            os.environ.get(
                "GOOGLE_GEOCODING_BASE_URL",
                "https://maps.googleapis.com/maps/api/geocode/json",
            ),
            {"address": query.address, "key": os.environ[GOOGLE_KEY_ENV]},
            rate_key=self.name,
        )
        results = (payload or {}).get("results") or []
        if not results:
            status = (payload or {}).get("status", "no response")
            return ProviderResult(
                provider=self.name, ok=False,
                warnings=warnings + [f"{self.name}: no geocode result ({status})"],
            )
        top = results[0]
        components = {
            t: component.get("short_name")
            for component in top.get("address_components", [])
            for t in component.get("types", [])
        }
        geometry = (top.get("geometry") or {}).get("location") or {}
        location_type = (top.get("geometry") or {}).get("location_type", "")
        location = CanonicalLocation(
            input_address=query.address,
            normalized_address=top.get("formatted_address"),
            latitude=geometry.get("lat"),
            longitude=geometry.get("lng"),
            zip_code=components.get("postal_code"),
            city=components.get("locality"),
            county=(components.get("administrative_area_level_2") or "").replace(
                " County", ""
            ) or None,
            state=components.get("administrative_area_level_1"),
            match_quality="exact" if location_type == "ROOFTOP" else "approximate",
            provider=self.name,
        )
        return ProviderResult(provider=self.name, canonical_location=location, warnings=warnings)


class GooglePlacesSupplierProvider(GeoProvider):
    """Google Places Nearby Search — paid alternative to the Overpass adapter."""

    name = "google_places"
    required_env_vars = (GOOGLE_KEY_ENV,)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not self.is_configured():
            return self.not_configured()
        if not query.has_point:
            return self.unavailable("requires a lat/lon point")
        payload, warnings = http.fetch_json(
            os.environ.get(
                "GOOGLE_PLACES_BASE_URL",
                "https://maps.googleapis.com/maps/api/place/nearbysearch/json",
            ),
            {
                "location": f"{query.latitude},{query.longitude}",
                "radius": 16093,
                "type": "hardware_store",
                "key": os.environ[GOOGLE_KEY_ENV],
            },
            rate_key=self.name,
        )
        results = (payload or {}).get("results") or []
        distances = []
        for place in results:
            location = ((place.get("geometry") or {}).get("location")) or {}
            if "lat" in location and "lng" in location:
                distances.append(
                    haversine_miles(
                        query.latitude, query.longitude, location["lat"], location["lng"]
                    )
                )
        context = SupplierContext(
            nearest_big_box_supplier_miles=round(min(distances), 2) if distances else None,
            supplier_count_5mi=sum(1 for d in distances if d <= 5.0),
            supplier_count_10mi=sum(1 for d in distances if d <= 10.0),
            provider=self.name,
            warnings=[] if distances else ["no hardware stores returned"],
        )
        return ProviderResult(provider=self.name, supplier_context=context, warnings=warnings)


def _to_int(value: object) -> int | None:
    try:
        return int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _to_float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None

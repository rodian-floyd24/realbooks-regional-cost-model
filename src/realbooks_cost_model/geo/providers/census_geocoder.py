"""US Census Geocoder adapter — the primary, keyless geocoder.

Live endpoints (verified against 1660 Ringling Blvd, Sarasota FL 34236):

- ``GET geocoding.geo.census.gov/geocoder/geographies/onelineaddress``
- ``GET geocoding.geo.census.gov/geocoder/geographies/coordinates``

Normalizes to ``CanonicalLocation``: matched address, WGS84 point, ZIP, city,
county, state, ZCTA, census tract, block group, and CBSA (``layers=all``).
"""

from __future__ import annotations

import os
from typing import Any

from realbooks_cost_model.geo.providers import http
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import CanonicalLocation, LocationQuery, ProviderResult

DEFAULT_BASE_URL = "https://geocoding.geo.census.gov/geocoder"
BASE_URL_ENV_VAR = "CENSUS_GEOCODER_BASE_URL"
BENCHMARK = "Public_AR_Current"
VINTAGE = "Current_Current"


class CensusGeocoderProvider(GeoProvider):
    name = "census_geocoder"
    required_env_vars: tuple[str, ...] = ()  # keyless

    @property
    def base_url(self) -> str:
        return os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL).rstrip("/")

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if query.address:
            return self._by_address(query)
        if query.has_point:
            return self._by_point(query)
        if query.zip_code:
            # The Census geocoder cannot geocode a bare ZIP; return a
            # ZIP-precision location so downstream pricing still works.
            return ProviderResult(
                provider=self.name,
                canonical_location=CanonicalLocation(
                    zip_code=query.zip_code,
                    match_quality="zip_centroid",
                    provider=self.name,
                    warnings=["bare ZIP input: location known only to ZIP precision"],
                ),
                warnings=[f"{self.name}: bare ZIP input; no address/point geocode attempted"],
            )
        return self.unavailable("empty location query")

    # -- endpoint calls ------------------------------------------------------
    def _by_address(self, query: LocationQuery) -> ProviderResult:
        params = {
            "address": query.address,
            "benchmark": BENCHMARK,
            "vintage": VINTAGE,
            "layers": "all",
            "format": "json",
        }
        payload, warnings = http.fetch_json(
            f"{self.base_url}/geographies/onelineaddress", params, rate_key=self.name
        )
        if payload is None:
            return ProviderResult(provider=self.name, ok=False, warnings=warnings)
        matches = ((payload.get("result") or {}).get("addressMatches")) or []
        if not matches:
            return ProviderResult(
                provider=self.name,
                canonical_location=CanonicalLocation(
                    input_address=query.address,
                    zip_code=query.zip_code,
                    match_quality="no_match",
                    provider=self.name,
                ),
                warnings=warnings + [f"{self.name}: no address match"],
            )
        match = matches[0]
        coordinates = match.get("coordinates") or {}
        components = match.get("addressComponents") or {}
        location = self._location_from_geographies(
            match.get("geographies") or {},
            input_address=query.address,
            normalized_address=match.get("matchedAddress"),
            latitude=coordinates.get("y"),
            longitude=coordinates.get("x"),
            zip_code=components.get("zip") or query.zip_code,
            city=(components.get("city") or "").title() or None,
            state=components.get("state"),
            match_quality="exact",
        )
        return ProviderResult(
            provider=self.name, canonical_location=location, warnings=warnings
        )

    def _by_point(self, query: LocationQuery) -> ProviderResult:
        params = {
            "x": query.longitude,
            "y": query.latitude,
            "benchmark": BENCHMARK,
            "vintage": VINTAGE,
            "layers": "all",
            "format": "json",
        }
        payload, warnings = http.fetch_json(
            f"{self.base_url}/geographies/coordinates", params, rate_key=self.name
        )
        if payload is None:
            return ProviderResult(provider=self.name, ok=False, warnings=warnings)
        geographies = ((payload.get("result") or {}).get("geographies")) or {}
        if not geographies:
            return ProviderResult(
                provider=self.name,
                ok=False,
                warnings=warnings + [f"{self.name}: no geographies for point"],
            )
        location = self._location_from_geographies(
            geographies,
            input_address=query.address,
            normalized_address=None,
            latitude=query.latitude,
            longitude=query.longitude,
            zip_code=query.zip_code,
            city=None,
            state=None,
            match_quality="approximate",
        )
        return ProviderResult(
            provider=self.name, canonical_location=location, warnings=warnings
        )

    # -- normalization -------------------------------------------------------
    def _location_from_geographies(
        self,
        geographies: dict[str, Any],
        **fields: Any,
    ) -> CanonicalLocation:
        def first(layer_fragment: str) -> dict[str, Any]:
            for layer_name, entries in geographies.items():
                if layer_fragment.lower() in layer_name.lower() and entries:
                    return entries[0]
            return {}

        county = first("Counties")
        tract = first("Census Tracts")
        block = first("Census Blocks")
        state = first("States")
        msa = first("Metropolitan Statistical Areas")
        zcta = first("ZIP Code Tabulation Areas")

        block_geoid = str(block.get("GEOID") or "")
        block_group = block_geoid[:12] if len(block_geoid) >= 12 else None
        location_warnings: list[str] = []
        if not tract:
            location_warnings.append("census tract not resolved")

        return CanonicalLocation(
            input_address=fields.get("input_address"),
            normalized_address=fields.get("normalized_address"),
            latitude=fields.get("latitude"),
            longitude=fields.get("longitude"),
            zip_code=fields.get("zip_code"),
            city=fields.get("city"),
            county=county.get("BASENAME"),
            state=fields.get("state") or state.get("STUSAB"),
            zcta=zcta.get("GEOID") or zcta.get("ZCTA5"),
            census_tract=tract.get("GEOID"),
            census_block_group=block_group,
            cbsa=msa.get("GEOID") or msa.get("CBSA"),
            match_quality=fields.get("match_quality", "approximate"),
            provider=self.name,
            warnings=location_warnings,
        )

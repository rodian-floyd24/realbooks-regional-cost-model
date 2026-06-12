"""FEMA National Flood Hazard Layer adapter (keyless).

Live endpoint verified for downtown Sarasota (returned zone ``X`` /
``0.2 PCT ANNUAL CHANCE FLOOD HAZARD``):

``https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28``
(layer 28 = "Flood Hazard Zones", id confirmed from the live service
directory, not guessed).

Flood zone is hazard **context** only — never a price observation.
``hazard_score`` is a coarse engineering heuristic for sorting/diagnostics,
not an actuarial flood-risk model.
"""

from __future__ import annotations

import os

from realbooks_cost_model.geo.providers import arcgis
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import HazardContext, LocationQuery, ProviderResult

DEFAULT_BASE_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer"
BASE_URL_ENV_VAR = "FEMA_NFHL_BASE_URL"
FLOOD_HAZARD_ZONES_LAYER = 28

# Coarse ordering heuristic only (diagnostics, never pricing): coastal
# velocity zones > special flood hazard areas > moderate > minimal.
_ZONE_SCORES = {"V": 1.0, "VE": 1.0, "A": 0.8, "AE": 0.8, "AH": 0.7, "AO": 0.7, "D": 0.5}


class FemaFloodProvider(GeoProvider):
    name = "fema_nfhl"
    required_env_vars: tuple[str, ...] = ()  # keyless

    @property
    def base_url(self) -> str:
        return os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL).rstrip("/")

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not query.has_point:
            return self.unavailable("requires a lat/lon point (geocode first)")

        features, warnings = arcgis.query_point_features(
            f"{self.base_url}/{FLOOD_HAZARD_ZONES_LAYER}",
            latitude=query.latitude,
            longitude=query.longitude,
            out_fields="FLD_ZONE,ZONE_SUBTY,SFHA_TF,DFIRM_ID",
            rate_key=self.name,
        )
        attributes = arcgis.first_attributes(features)
        if not attributes:
            return ProviderResult(
                provider=self.name,
                ok=False,
                warnings=warnings + [f"{self.name}: no NFHL flood polygon at point"],
            )

        zone = str(attributes.get("FLD_ZONE") or "").strip() or None
        subtype = str(attributes.get("ZONE_SUBTY") or "").strip() or None
        in_sfha = str(attributes.get("SFHA_TF") or "").strip().upper() == "T"

        score = _ZONE_SCORES.get(zone or "", 0.2)
        if zone == "X" and subtype and "0.2 PCT" in subtype.upper():
            score = 0.4
        if in_sfha:
            score = max(score, 0.8)

        hazard = HazardContext(
            flood_zone=f"{zone} ({subtype})" if subtype else zone,
            flood_source=f"FEMA NFHL (DFIRM {attributes.get('DFIRM_ID')})",
            effective_map_date=None,
            hazard_score=score,
            provider=self.name,
            warnings=["hazard_score is a coarse diagnostic heuristic, not actuarial risk"],
        )
        return ProviderResult(provider=self.name, hazard_context=hazard, warnings=warnings)

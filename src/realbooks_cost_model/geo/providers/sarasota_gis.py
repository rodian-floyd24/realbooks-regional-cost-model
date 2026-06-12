"""Sarasota County GIS adapter (parcel, zoning, land use, flood context).

Live ArcGIS REST services discovered from the county services directory
``https://ags3.scgov.net/server/rest/services?f=json`` (folder ``Hosted``,
207 services) and verified live with a point query:

- ``Hosted/Parcels/FeatureServer/0``        — county parcels (EPSG:2882;
  point queries need a small buffer, verified returning features)
- ``Hosted/CountyZoning/FeatureServer/0``   — zoning districts
- ``Hosted/FutureLandUse/FeatureServer/0``  — future land use
- ``Hosted/FEMAFloodZone/FeatureServer/0``  — county-published FEMA zones

All output is parcel/flood **context** (``cost_role=context_feature``);
assessed/just values present on the parcel layer are intentionally NOT
exposed — they are valuations, not rehab-cost observations.
"""

from __future__ import annotations

import os

from realbooks_cost_model.geo.providers import arcgis
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import (
    HazardContext,
    LocationQuery,
    PropertyContext,
    ProviderResult,
)

DEFAULT_BASE_URL = "https://ags3.scgov.net/server/rest/services/Hosted"
BASE_URL_ENV_VAR = "SARASOTA_GIS_BASE_URL"
PARCEL_BUFFER_METERS = 25.0


class SarasotaCountyGISProvider(GeoProvider):
    name = "sarasota_county_gis"
    required_env_vars: tuple[str, ...] = ()  # keyless public county service
    counties = ("sarasota",)

    @property
    def base_url(self) -> str:
        return os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL).rstrip("/")

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not query.has_point:
            return self.unavailable("requires a lat/lon point (geocode first)")
        warnings: list[str] = []

        parcel_features, parcel_warnings = arcgis.query_point_features(
            f"{self.base_url}/Parcels/FeatureServer/0",
            latitude=query.latitude,
            longitude=query.longitude,
            buffer_meters=PARCEL_BUFFER_METERS,
            rate_key=self.name,
        )
        warnings.extend(parcel_warnings)
        attributes = arcgis.first_attributes(parcel_features)

        property_context = None
        if attributes:
            living_area = arcgis.pick(attributes, "living", "livarea", "grnd_area")
            lot_area = arcgis.pick(attributes, "SHAPE__Area", "lot_size", "acreage")
            year_built = arcgis.pick(attributes, "yrbl", "yr_built", "year_built", "actyrblt")
            property_context = PropertyContext(
                parcel_id=_text(arcgis.pick(attributes, "account", "parid", "parcel_id")),
                property_type=_text(arcgis.pick(attributes, "proptype", "dor_uc", "use_code")),
                land_use=_text(arcgis.pick(attributes, "landuse", "use_desc", "dor_desc")),
                zoning=_text(arcgis.pick(attributes, "zoning", "zone_code")),
                year_built=int(year_built) if year_built is not None else None,
                building_area_sqft=float(living_area) if living_area is not None else None,
                lot_area_sqft=float(lot_area) if lot_area is not None else None,
                subdivision=_text(arcgis.pick(attributes, "subd", "subdivision", "legal1")),
                neighborhood=_text(arcgis.pick(attributes, "nbhd", "neighborhood")),
                provider=self.name,
                warnings=[],
            )
            if property_context.zoning is None:
                zoning_features, zoning_warnings = arcgis.query_point_features(
                    f"{self.base_url}/CountyZoning/FeatureServer/0",
                    latitude=query.latitude,
                    longitude=query.longitude,
                    rate_key=self.name,
                )
                warnings.extend(zoning_warnings)
                zoning_attributes = arcgis.first_attributes(zoning_features)
                property_context.zoning = _text(
                    arcgis.pick(zoning_attributes, "zoning", "zone_", "district", "code")
                )
        else:
            warnings.append(f"{self.name}: no parcel found at point")

        hazard_context = None
        flood_features, flood_warnings = arcgis.query_point_features(
            f"{self.base_url}/FEMAFloodZone/FeatureServer/0",
            latitude=query.latitude,
            longitude=query.longitude,
            rate_key=self.name,
        )
        warnings.extend(flood_warnings)
        flood_attributes = arcgis.first_attributes(flood_features)
        flood_zone = _text(arcgis.pick(flood_attributes, "fld_zone", "floodzone", "zone"))
        if flood_zone:
            hazard_context = HazardContext(
                flood_zone=flood_zone,
                flood_source="Sarasota County GIS (FEMA NFHL mirror)",
                provider=self.name,
            )

        return ProviderResult(
            provider=self.name,
            ok=bool(property_context or hazard_context),
            property_context=property_context,
            hazard_context=hazard_context,
            warnings=warnings,
        )


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None

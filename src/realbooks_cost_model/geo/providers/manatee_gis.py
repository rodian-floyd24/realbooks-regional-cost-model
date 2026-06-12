"""Manatee County GIS adapter (Bradenton/Manatee pilot).

Live ArcGIS REST root discovered via the county's published service
references and verified live: ``https://www.mymanatee.org/gisits/rest/services``.
The parcel layer ``opendata/General/FeatureServer/0`` was verified with a
Bradenton point query and is unusually rich: one record carries parcel id,
census tract/block group, FEMA flood zone, future land use, and acreage —
so this single layer supplies both property and hazard context.

Charlotte County and North Port follow this same adapter shape when added.
Assessed values on the layer are intentionally NOT exposed (valuations are
not rehab-cost observations).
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

DEFAULT_BASE_URL = "https://www.mymanatee.org/gisits/rest/services"
BASE_URL_ENV_VAR = "MANATEE_GIS_BASE_URL"
SQFT_PER_ACRE = 43560.0


class ManateeCountyGISProvider(GeoProvider):
    name = "manatee_county_gis"
    required_env_vars: tuple[str, ...] = ()  # keyless public county service
    counties = ("manatee",)

    @property
    def base_url(self) -> str:
        return os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL).rstrip("/")

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not query.has_point:
            return self.unavailable("requires a lat/lon point (geocode first)")

        features, warnings = arcgis.query_point_features(
            f"{self.base_url}/opendata/General/FeatureServer/0",
            latitude=query.latitude,
            longitude=query.longitude,
            rate_key=self.name,
        )
        attributes = arcgis.first_attributes(features)
        if not attributes:
            return ProviderResult(
                provider=self.name,
                ok=False,
                warnings=warnings + [f"{self.name}: no parcel found at point"],
            )

        acres = arcgis.pick(attributes, "ACRES", "acreage")
        year_built = arcgis.pick(attributes, "YRBLT_RES", "YRBLT_COM", "YRBLT", "YEAR_BUILT")
        building_area = arcgis.pick(attributes, "TOT_LVG_AREA", "LIVING_AREA", "BLDG_SQFT")
        property_context = PropertyContext(
            parcel_id=_text(arcgis.pick(attributes, "PARCEL_ID", "PARID", "PIN", "ACCOUNT")),
            property_type=_text(arcgis.pick(attributes, "DOR_UC", "PROP_TYPE", "USE_CODE")),
            land_use=_text(arcgis.pick(attributes, "FUTURE_LAND_USE", "LAND_USE", "DOR_DESC")),
            zoning=_text(arcgis.pick(attributes, "ZONING", "ZONE_CODE")),
            year_built=int(year_built) if year_built is not None else None,
            building_area_sqft=float(building_area) if building_area is not None else None,
            lot_area_sqft=float(acres) * SQFT_PER_ACRE if acres is not None else None,
            subdivision=_text(arcgis.pick(attributes, "SUBDIVISION", "SUBD_NAME", "BLOCK")),
            neighborhood=_text(arcgis.pick(attributes, "NBHD", "NEIGHBORHOOD", "BASIN_NAME")),
            provider=self.name,
        )

        flood_zone = _text(arcgis.pick(attributes, "FLOOD_ZONE", "FLD_ZONE"))
        hazard_context = (
            HazardContext(
                flood_zone=flood_zone,
                flood_source="Manatee County parcel layer (FEMA-derived)",
                provider=self.name,
            )
            if flood_zone
            else None
        )

        return ProviderResult(
            provider=self.name,
            property_context=property_context,
            hazard_context=hazard_context,
            context_attributes={
                key: attributes.get(key)
                for key in ("CENSUS_TRACT", "CENSUS_BLOCK_GROUP", "EVACUATION_ZONE")
                if attributes.get(key) not in (None, "")
            },
            warnings=warnings,
        )


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None

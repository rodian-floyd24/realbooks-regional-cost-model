"""Internal geospatial schemas — one schema per concept (provider-agnostic).

Provider-specific payloads (Census, county ArcGIS, FEMA, Overpass, Regrid,
ATTOM, Google) are normalized into these shapes at the adapter boundary in
``geo/providers/`` and never leak further into the codebase.

Everything here is **location/property context**, never a cost observation:
context never enters the cost target variable (see ``data/provenance.py``).
Geographic identifiers (ZIP, county, CBSA, tract, block group, parcel, flood
zone, supplier proximity) are candidate features — not validated pricing
zones unless out-of-sample evaluation proves lift.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class LocationQuery(BaseModel):
    """Input to enrichment: a free-form address and/or ZIP and/or a point."""

    address: Optional[str] = None
    zip_code: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    @property
    def has_point(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def is_empty(self) -> bool:
        return not (self.address or self.zip_code or self.has_point)


class CanonicalLocation(BaseModel):
    """Normalized location identity returned by a geocoding provider."""

    input_address: Optional[str] = None
    normalized_address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    zip_code: Optional[str] = None
    city: Optional[str] = None
    county: Optional[str] = None
    state: Optional[str] = None
    zcta: Optional[str] = None
    census_tract: Optional[str] = None
    census_block_group: Optional[str] = None
    cbsa: Optional[str] = None
    match_quality: str = "no_match"  # exact | approximate | zip_centroid | no_match
    provider: str = "none"
    warnings: list[str] = Field(default_factory=list)


class PropertyContext(BaseModel):
    """Parcel/property attributes from a county GIS or parcel provider.

    Context features only — never cost labels (``cost_role=context_feature``).
    """

    parcel_id: Optional[str] = None
    property_type: Optional[str] = None
    land_use: Optional[str] = None
    zoning: Optional[str] = None
    year_built: Optional[int] = None
    building_area_sqft: Optional[float] = None
    lot_area_sqft: Optional[float] = None
    subdivision: Optional[str] = None
    neighborhood: Optional[str] = None
    provider: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class HazardContext(BaseModel):
    """Flood/hazard attributes (FEMA NFHL or county flood layers)."""

    flood_zone: Optional[str] = None
    flood_source: Optional[str] = None
    effective_map_date: Optional[str] = None
    hazard_score: Optional[float] = None
    provider: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class SupplierContext(BaseModel):
    """Building-supply access context (OSM/Overpass or Places providers)."""

    nearest_big_box_supplier_miles: Optional[float] = None
    supplier_count_5mi: Optional[int] = None
    supplier_count_10mi: Optional[int] = None
    provider: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class GeoEnrichmentResult(BaseModel):
    """One combined enrichment output for a location query.

    ``enrichment_level`` is a coarse honesty label:
      - ``none``      — nothing resolved beyond the raw input
      - ``location``  — canonical location only
      - ``partial``   — location plus some context blocks
      - ``full``      — location + property + hazard + supplier context
    """

    canonical_location: CanonicalLocation
    property_context: Optional[PropertyContext] = None
    hazard_context: Optional[HazardContext] = None
    supplier_context: Optional[SupplierContext] = None
    market_context: dict[str, object] = Field(default_factory=dict)
    enrichment_level: str = "none"
    providers_used: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ProviderResult(BaseModel):
    """What one provider adapter returns: zero or more normalized blocks.

    Adapters never raise on timeout/error/empty-match — they return a partial
    (possibly empty) result with warnings so orchestration degrades gracefully.
    """

    provider: str
    ok: bool = True
    canonical_location: Optional[CanonicalLocation] = None
    property_context: Optional[PropertyContext] = None
    hazard_context: Optional[HazardContext] = None
    supplier_context: Optional[SupplierContext] = None
    context_attributes: dict[str, object] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

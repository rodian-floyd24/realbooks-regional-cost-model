"""Enrichment orchestration: one call, one ``GeoEnrichmentResult``.

Flow: normalize input → Census Geocoder for canonical location (county,
tract, block group, CBSA, ZCTA) → county GIS parcel context when the point
falls in a covered county (Sarasota/Manatee pilots) → FEMA flood/hazard →
Overpass supplier access → optional keyed providers (ACS covariates, paid
parcel/geocoding) when configured.

Degrades gracefully at every step: provider failures become warnings on the
result, never exceptions. With nothing resolvable the result still returns a
ZIP-precision location so the MVP pricing path keeps working (Invariant 5).

Everything produced here is location/property **context** — candidate
features for later evaluation, never validated pricing zones and never cost
observations.
"""

from __future__ import annotations

from realbooks_cost_model.geo.providers import GeoProvider, default_providers
from realbooks_cost_model.geo.schemas import (
    CanonicalLocation,
    GeoEnrichmentResult,
    LocationQuery,
    ProviderResult,
)
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


def enrich_location(
    address: str | None = None,
    zip_code: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    providers: list[GeoProvider] | None = None,
) -> GeoEnrichmentResult:
    """Resolve one location and attach whatever optional context is available."""
    warnings: list[str] = []
    normalized_zip = _safe_zip(zip_code, warnings)
    query = LocationQuery(
        address=address, zip_code=normalized_zip, latitude=lat, longitude=lon
    )
    if query.is_empty:
        return GeoEnrichmentResult(
            canonical_location=CanonicalLocation(provider="none"),
            enrichment_level="none",
            warnings=["empty location query: provide an address, ZIP, or lat/lon"],
        )

    stack = providers if providers is not None else default_providers()
    result = GeoEnrichmentResult(
        canonical_location=CanonicalLocation(
            input_address=address,
            zip_code=normalized_zip,
            latitude=lat,
            longitude=lon,
            match_quality="zip_centroid" if normalized_zip and not address else "no_match",
            provider="input",
        ),
        warnings=warnings,
    )

    for provider in stack:
        if not provider.is_configured():
            result.warnings.append(f"{provider.name}: not configured; skipped")
            continue
        if not _provider_applies(provider, result):
            continue
        provider_result = _safe_enrich(provider, _query_for(result, query))
        _merge(result, provider_result)

    result.enrichment_level = _level(result)
    return result


# -- helpers ------------------------------------------------------------------
def _safe_zip(zip_code: str | None, warnings: list[str]) -> str | None:
    if zip_code in (None, ""):
        return None
    try:
        return normalize_zip_code(zip_code)
    except Exception:
        warnings.append(f"unusable ZIP input {zip_code!r}; ignored")
        return None


def _safe_enrich(provider: GeoProvider, query: LocationQuery) -> ProviderResult:
    try:
        return provider.enrich(query)
    except Exception as exc:  # adapters shouldn't raise; belt-and-braces anyway
        return ProviderResult(
            provider=provider.name,
            ok=False,
            warnings=[f"{provider.name}: unexpected error ({exc}); skipped"],
        )


def _query_for(result: GeoEnrichmentResult, original: LocationQuery) -> LocationQuery:
    """Downstream providers get the best-known point/identity so far."""
    location = result.canonical_location
    return LocationQuery(
        address=original.address,
        zip_code=location.zip_code or original.zip_code,
        latitude=location.latitude if location.latitude is not None else original.latitude,
        longitude=location.longitude if location.longitude is not None else original.longitude,
    )


def _provider_applies(provider: GeoProvider, result: GeoEnrichmentResult) -> bool:
    """County GIS adapters only run for their counties (when county is known)."""
    counties = getattr(provider, "counties", None)
    if not counties:
        return True
    county = (result.canonical_location.county or "").strip().lower()
    if not county:
        return True  # unknown county: let the adapter try; it degrades safely
    return any(c in county for c in counties)


def _merge(result: GeoEnrichmentResult, provider_result: ProviderResult) -> None:
    result.warnings.extend(provider_result.warnings)
    if provider_result.canonical_location is not None:
        incoming = provider_result.canonical_location
        current = result.canonical_location
        # Prefer the richer geocoded identity but never lose known fields.
        merged = incoming.model_copy(
            update={
                field: getattr(current, field)
                for field in (
                    "input_address", "zip_code", "city", "county", "state",
                    "latitude", "longitude",
                )
                if getattr(incoming, field) in (None, "") and getattr(current, field) not in (None, "")
            }
        )
        result.canonical_location = merged
    if provider_result.property_context is not None and result.property_context is None:
        result.property_context = provider_result.property_context
    if provider_result.hazard_context is not None and result.hazard_context is None:
        result.hazard_context = provider_result.hazard_context
    if provider_result.supplier_context is not None and result.supplier_context is None:
        result.supplier_context = provider_result.supplier_context
    if provider_result.context_attributes:
        result.market_context.update(provider_result.context_attributes)
    if provider_result.ok or any(
        (
            provider_result.canonical_location,
            provider_result.property_context,
            provider_result.hazard_context,
            provider_result.supplier_context,
            provider_result.context_attributes,
        )
    ):
        if provider_result.provider not in result.providers_used:
            result.providers_used.append(provider_result.provider)


def _level(result: GeoEnrichmentResult) -> str:
    location = result.canonical_location
    has_location = location.match_quality not in ("no_match",) and (
        location.latitude is not None or location.zip_code
    )
    blocks = [result.property_context, result.hazard_context, result.supplier_context]
    if not has_location:
        return "none"
    if all(block is not None for block in blocks):
        return "full"
    if any(block is not None for block in blocks) or result.market_context:
        return "partial"
    return "location"

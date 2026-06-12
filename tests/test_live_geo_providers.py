"""Opt-in LIVE integration suite — skipped by default.

Run with::

    REALBOOKS_LIVE_TESTS=1 pytest tests/test_live_geo_providers.py -q

Each free provider's coded connection is exercised against its real public
endpoint with one known Florida location and must return a normalized result.
Paid-provider live tests additionally require their credentials and stay
skipped without them. These tests respect provider rate limits via the
shared HTTP layer and write to the gitignored on-disk cache.
"""

from __future__ import annotations

import os

import pytest

from realbooks_cost_model.geo.schemas import LocationQuery

LIVE = os.environ.get("REALBOOKS_LIVE_TESTS") == "1"
pytestmark = pytest.mark.skipif(
    not LIVE, reason="live integration tests are opt-in (REALBOOKS_LIVE_TESTS=1)"
)

SARASOTA_ADDRESS = "1660 Ringling Blvd, Sarasota, FL 34236"
SARASOTA_RESIDENTIAL = LocationQuery(latitude=27.2936, longitude=-82.4877)
BRADENTON_POINT = LocationQuery(latitude=27.4989, longitude=-82.5749)
DOWNTOWN_SARASOTA = LocationQuery(latitude=27.3364, longitude=-82.5307)


def test_live_census_geocoder_resolves_sarasota_address():
    from realbooks_cost_model.geo.providers.census_geocoder import CensusGeocoderProvider

    result = CensusGeocoderProvider().enrich(LocationQuery(address=SARASOTA_ADDRESS))
    location = result.canonical_location
    assert location is not None and location.match_quality == "exact"
    assert location.county == "Sarasota"
    assert location.census_tract and location.census_tract.startswith("12115")


def test_live_sarasota_gis_returns_parcel_context():
    from realbooks_cost_model.geo.providers.sarasota_gis import SarasotaCountyGISProvider

    result = SarasotaCountyGISProvider().enrich(SARASOTA_RESIDENTIAL)
    assert result.property_context is not None
    assert result.property_context.parcel_id


def test_live_manatee_gis_returns_parcel_context():
    from realbooks_cost_model.geo.providers.manatee_gis import ManateeCountyGISProvider

    result = ManateeCountyGISProvider().enrich(BRADENTON_POINT)
    assert result.property_context is not None
    assert result.property_context.parcel_id


def test_live_fema_returns_flood_zone():
    from realbooks_cost_model.geo.providers.fema import FemaFloodProvider

    result = FemaFloodProvider().enrich(DOWNTOWN_SARASOTA)
    assert result.hazard_context is not None
    assert result.hazard_context.flood_zone


def test_live_overpass_returns_supplier_context():
    from realbooks_cost_model.geo.providers.overpass import OverpassSupplierProvider

    result = OverpassSupplierProvider().enrich(DOWNTOWN_SARASOTA)
    assert result.supplier_context is not None
    assert result.supplier_context.supplier_count_10mi >= 1


def test_live_end_to_end_enrichment():
    from realbooks_cost_model.geo.enrichment import enrich_location

    result = enrich_location(address=SARASOTA_ADDRESS)
    assert result.canonical_location.county == "Sarasota"
    assert result.enrichment_level in ("location", "partial", "full")
    assert "census_geocoder" in result.providers_used


@pytest.mark.skipif(
    not os.environ.get("CENSUS_API_KEY"), reason="CENSUS_API_KEY not configured"
)
def test_live_census_data_api_tract_covariates():
    from realbooks_cost_model.geo.providers.census_api import CensusDataAPIProvider

    result = CensusDataAPIProvider().enrich_tract("12115000102")
    assert result.context_attributes.get("tract_population")


@pytest.mark.skipif(
    not os.environ.get("GOOGLE_MAPS_API_KEY"), reason="GOOGLE_MAPS_API_KEY not configured"
)
def test_live_google_geocoding():
    from realbooks_cost_model.geo.providers.paid import GoogleGeocodingProvider

    result = GoogleGeocodingProvider().enrich(LocationQuery(address=SARASOTA_ADDRESS))
    assert result.canonical_location is not None

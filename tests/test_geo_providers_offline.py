"""Offline provider tests: recorded fixtures replayed with HTTP mocked.

No test here touches the network or needs credentials. Fixtures under
``tests/fixtures/geo/`` are trimmed real responses captured live from each
provider (Sarasota/Bradenton locations) during adapter development.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from realbooks_cost_model.geo.providers import http
from realbooks_cost_model.geo.providers.census_geocoder import CensusGeocoderProvider
from realbooks_cost_model.geo.providers.fema import FemaFloodProvider
from realbooks_cost_model.geo.providers.manatee_gis import ManateeCountyGISProvider
from realbooks_cost_model.geo.providers.overpass import OverpassSupplierProvider
from realbooks_cost_model.geo.providers.paid import (
    AttomPropertyProvider,
    GoogleGeocodingProvider,
    GooglePlacesSupplierProvider,
    RegridParcelProvider,
)
from realbooks_cost_model.geo.providers.sarasota_gis import SarasotaCountyGISProvider
from realbooks_cost_model.geo.schemas import LocationQuery

FIXTURES = Path(__file__).parent / "fixtures" / "geo"
SARASOTA_POINT = LocationQuery(latitude=27.2936, longitude=-82.4877)
BRADENTON_POINT = LocationQuery(latitude=27.4989, longitude=-82.5749)


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _mock_http(monkeypatch, payload, warnings=None):
    calls: list[str] = []

    def fake_fetch_json(url, params=None, **kwargs):
        calls.append(url)
        return payload, list(warnings or [])

    monkeypatch.setattr(http, "fetch_json", fake_fetch_json)
    return calls


def test_census_address_fixture_normalizes_to_canonical_location(monkeypatch):
    _mock_http(monkeypatch, _fixture("census_onelineaddress.json"))
    result = CensusGeocoderProvider().enrich(
        LocationQuery(address="1660 Ringling Blvd, Sarasota, FL 34236")
    )
    location = result.canonical_location
    assert location is not None
    assert location.provider == "census_geocoder"
    assert location.match_quality == "exact"
    assert location.zip_code == "34236"
    assert location.county == "Sarasota"
    assert location.state == "FL"
    assert location.census_tract == "12115000102"
    assert location.census_block_group == "121150001023"  # block GEOID[:12]
    assert location.latitude == pytest.approx(27.3349, abs=0.001)


def test_census_coordinates_fixture_normalizes(monkeypatch):
    _mock_http(monkeypatch, _fixture("census_coordinates.json"))
    result = CensusGeocoderProvider().enrich(SARASOTA_POINT)
    location = result.canonical_location
    assert location is not None
    assert location.county == "Sarasota"
    assert location.census_tract is not None
    assert location.match_quality == "approximate"


def test_census_bare_zip_returns_zip_precision_location_without_network(monkeypatch):
    def explode(*args, **kwargs):  # any HTTP call is a test failure
        raise AssertionError("bare-ZIP path must not call the network")

    monkeypatch.setattr(http, "fetch_json", explode)
    result = CensusGeocoderProvider().enrich(LocationQuery(zip_code="34236"))
    assert result.canonical_location.match_quality == "zip_centroid"
    assert result.canonical_location.zip_code == "34236"


def test_sarasota_parcel_fixture_normalizes(monkeypatch):
    _mock_http(monkeypatch, _fixture("sarasota_parcel.json"))
    result = SarasotaCountyGISProvider().enrich(SARASOTA_POINT)
    context = result.property_context
    assert context is not None
    assert context.provider == "sarasota_county_gis"
    assert context.parcel_id
    assert context.building_area_sqft and context.building_area_sqft > 0
    assert context.year_built and 1900 < context.year_built < 2030
    # Assessed/just values must never surface (valuations are not rehab costs).
    assert "just" not in context.model_dump_json().lower()


def test_manatee_parcel_fixture_normalizes_with_flood_and_census_context(monkeypatch):
    _mock_http(monkeypatch, _fixture("manatee_parcel.json"))
    result = ManateeCountyGISProvider().enrich(BRADENTON_POINT)
    assert result.property_context is not None
    assert result.property_context.parcel_id
    assert result.property_context.lot_area_sqft and result.property_context.lot_area_sqft > 0
    assert result.hazard_context is not None and result.hazard_context.flood_zone
    assert "CENSUS_TRACT" in result.context_attributes


def test_fema_fixture_normalizes_flood_zone(monkeypatch):
    _mock_http(monkeypatch, _fixture("fema_flood.json"))
    result = FemaFloodProvider().enrich(SARASOTA_POINT)
    hazard = result.hazard_context
    assert hazard is not None
    assert hazard.flood_zone.startswith("X")
    assert "NFHL" in hazard.flood_source
    assert 0.0 <= hazard.hazard_score <= 1.0


def test_overpass_fixture_normalizes_supplier_counts(monkeypatch):
    _mock_http(monkeypatch, _fixture("overpass_suppliers.json"))
    result = OverpassSupplierProvider().enrich(
        LocationQuery(latitude=27.3364, longitude=-82.5307)
    )
    suppliers = result.supplier_context
    assert suppliers is not None
    assert suppliers.nearest_big_box_supplier_miles is not None
    assert suppliers.supplier_count_10mi >= suppliers.supplier_count_5mi >= 0


@pytest.mark.parametrize(
    "provider_class",
    [
        CensusGeocoderProvider,
        SarasotaCountyGISProvider,
        ManateeCountyGISProvider,
        FemaFloodProvider,
        OverpassSupplierProvider,
    ],
)
def test_provider_failure_degrades_to_warning_never_raises(monkeypatch, provider_class):
    _mock_http(monkeypatch, None, warnings=["simulated timeout"])
    provider = provider_class()
    query = LocationQuery(
        address="1660 Ringling Blvd, Sarasota, FL 34236",
        latitude=27.3364,
        longitude=-82.5307,
    )
    result = provider.enrich(query)  # must not raise
    assert result.provider == provider.name
    assert result.ok is False or result.warnings


def test_empty_match_degrades_to_warning(monkeypatch):
    _mock_http(monkeypatch, {"result": {"addressMatches": []}})
    result = CensusGeocoderProvider().enrich(LocationQuery(address="nowhere at all"))
    assert result.canonical_location.match_quality == "no_match"
    assert any("no address match" in w for w in result.warnings)


def test_free_providers_are_configured_without_any_env(monkeypatch):
    for var in ("CENSUS_API_KEY", "REGRID_API_TOKEN", "ATTOM_API_KEY", "GOOGLE_MAPS_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    for provider in (
        CensusGeocoderProvider(),
        SarasotaCountyGISProvider(),
        ManateeCountyGISProvider(),
        FemaFloodProvider(),
        OverpassSupplierProvider(),
    ):
        assert provider.is_configured()


def test_paid_providers_not_configured_without_keys(monkeypatch):
    for var in ("REGRID_API_TOKEN", "ATTOM_API_KEY", "GOOGLE_MAPS_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    def explode(*args, **kwargs):
        raise AssertionError("unconfigured paid provider must not call the network")

    monkeypatch.setattr(http, "fetch_json", explode)
    query = LocationQuery(address="x", latitude=27.3, longitude=-82.5)
    for provider in (
        RegridParcelProvider(),
        AttomPropertyProvider(),
        GoogleGeocodingProvider(),
        GooglePlacesSupplierProvider(),
    ):
        assert not provider.is_configured()
        result = provider.enrich(query)
        assert result.ok is False
        assert any("not configured" in w for w in result.warnings)


def test_paid_provider_parses_mocked_payload(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key-not-real")
    payload = {
        "status": "OK",
        "results": [
            {
                "formatted_address": "1660 Ringling Blvd, Sarasota, FL 34236, USA",
                "geometry": {"location": {"lat": 27.3349, "lng": -82.5372}, "location_type": "ROOFTOP"},
                "address_components": [
                    {"short_name": "34236", "types": ["postal_code"]},
                    {"short_name": "Sarasota", "types": ["locality"]},
                    {"short_name": "Sarasota County", "types": ["administrative_area_level_2"]},
                    {"short_name": "FL", "types": ["administrative_area_level_1"]},
                ],
            }
        ],
    }
    _mock_http(monkeypatch, payload)
    result = GoogleGeocodingProvider().enrich(LocationQuery(address="1660 Ringling Blvd"))
    assert result.canonical_location.match_quality == "exact"
    assert result.canonical_location.county == "Sarasota"

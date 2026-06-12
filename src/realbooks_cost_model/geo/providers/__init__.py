"""Optional geo provider adapters — real live clients, optional at runtime.

Free, keyless providers (default stack, all verified live against Florida
locations): Census Geocoder, Sarasota County GIS, Manatee County GIS,
FEMA NFHL, OSM Overpass. Env-gated: Census Data API (free key), Regrid,
ATTOM, Google Geocoding/Places (paid).

The default unit-test suite never touches the network: the shared HTTP layer
(``providers.http.fetch_json``) is mocked and adapters replay recorded
fixtures. Live calls happen only in the opt-in integration suite
(``REALBOOKS_LIVE_TESTS=1``) and the CLIs.
"""

from realbooks_cost_model.geo.providers.base import GeoProvider

__all__ = ["GeoProvider", "default_providers", "all_providers"]


def default_providers() -> list[GeoProvider]:
    """The free default enrichment stack, in orchestration order."""
    from realbooks_cost_model.geo.providers.census_geocoder import CensusGeocoderProvider
    from realbooks_cost_model.geo.providers.fema import FemaFloodProvider
    from realbooks_cost_model.geo.providers.manatee_gis import ManateeCountyGISProvider
    from realbooks_cost_model.geo.providers.overpass import OverpassSupplierProvider
    from realbooks_cost_model.geo.providers.sarasota_gis import SarasotaCountyGISProvider

    return [
        CensusGeocoderProvider(),
        SarasotaCountyGISProvider(),
        ManateeCountyGISProvider(),
        FemaFloodProvider(),
        OverpassSupplierProvider(),
    ]


def all_providers() -> list[GeoProvider]:
    """Every adapter including env-gated paid/keyed ones (may be unconfigured)."""
    from realbooks_cost_model.geo.providers.census_api import CensusDataAPIProvider
    from realbooks_cost_model.geo.providers.paid import (
        AttomPropertyProvider,
        GoogleGeocodingProvider,
        GooglePlacesSupplierProvider,
        RegridParcelProvider,
    )

    return default_providers() + [
        CensusDataAPIProvider(),
        RegridParcelProvider(),
        AttomPropertyProvider(),
        GoogleGeocodingProvider(),
        GooglePlacesSupplierProvider(),
    ]

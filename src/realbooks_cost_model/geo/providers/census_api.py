"""Census Data API adapter — tract-level market covariates (ACS 5-year).

Live endpoint: ``https://api.census.gov/data/{year}/acs/acs5``. Verified
live: the API now requires a (free) key — anonymous calls return
"Missing Key" — so this adapter is env-gated on ``CENSUS_API_KEY`` even
though the data itself is free. The keyless geographic joins (county, tract,
block group, CBSA, ZCTA) come from the Census *Geocoder* adapter instead;
this adapter only adds demographic/market covariates for later clustering or
residual models. Falls back gracefully (skipped with a warning) when no key
is configured. Local TIGER/Line files remain a documented fallback for joins
that ever leave the API — not needed today.

Output is ``census_context`` (``cost_role=context_feature``) — never a cost.
"""

from __future__ import annotations

import os

from realbooks_cost_model.geo.providers import http
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import LocationQuery, ProviderResult

DEFAULT_BASE_URL = "https://api.census.gov/data"
BASE_URL_ENV_VAR = "CENSUS_API_BASE_URL"
API_KEY_ENV_VAR = "CENSUS_API_KEY"
DEFAULT_ACS_YEAR = "2023"

# Small, defensible covariate set: population, median household income,
# median home value, median year structure built.
ACS_VARIABLES = {
    "B01003_001E": "tract_population",
    "B19013_001E": "tract_median_household_income",
    "B25077_001E": "tract_median_home_value",
    "B25035_001E": "tract_median_year_built",
}


class CensusDataAPIProvider(GeoProvider):
    name = "census_data_api"
    required_env_vars = (API_KEY_ENV_VAR,)

    def enrich(self, query: LocationQuery) -> ProviderResult:
        if not self.is_configured():
            return self.not_configured()
        return self.enrich_tract(getattr(query, "census_tract", None))

    def enrich_tract(self, census_tract_geoid: str | None) -> ProviderResult:
        """Fetch ACS covariates for an 11-digit tract GEOID (state+county+tract)."""
        if not self.is_configured():
            return self.not_configured()
        if not census_tract_geoid or len(str(census_tract_geoid)) != 11:
            return self.unavailable("requires an 11-digit census tract GEOID")

        geoid = str(census_tract_geoid)
        state, county, tract = geoid[:2], geoid[2:5], geoid[5:]
        base = os.environ.get(BASE_URL_ENV_VAR, DEFAULT_BASE_URL).rstrip("/")
        year = os.environ.get("CENSUS_ACS_YEAR", DEFAULT_ACS_YEAR)
        params = {
            "get": ",".join(ACS_VARIABLES),
            "for": f"tract:{tract}",
            "in": f"state:{state} county:{county}",
            "key": os.environ[API_KEY_ENV_VAR],
        }
        payload, warnings = http.fetch_json(
            f"{base}/{year}/acs/acs5", params, rate_key=self.name
        )
        if not payload or not isinstance(payload, list) or len(payload) < 2:
            return ProviderResult(
                provider=self.name,
                ok=False,
                warnings=warnings + [f"{self.name}: no ACS row for tract {geoid}"],
            )
        header, row = payload[0], payload[1]
        values = dict(zip(header, row))
        context = {
            friendly: _to_number(values.get(variable))
            for variable, friendly in ACS_VARIABLES.items()
        }
        return ProviderResult(
            provider=self.name, context_attributes=context, warnings=warnings
        )


def _to_number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    # ACS sentinel for suppressed/unavailable estimates
    return None if number <= -666666 else number

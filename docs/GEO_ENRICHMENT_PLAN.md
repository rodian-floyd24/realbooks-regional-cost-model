# Geo Enrichment Plan

External APIs answer **location/context questions** — canonical location;
county/tract/block-group/CBSA/ZCTA identity; parcel/property context;
flood/hazard context; supplier-access context; local market covariates for
later clustering/residual models. **They never assert rehab costs.** That is
why every adapter output is `cost_role=context_feature` and why enrichment
cannot move a price (see `docs/ARCHITECTURE.md`).

## Provider order (implemented, verified live)

1. **Census Geocoder** (keyless — primary geocoder).
   `geocoding.geo.census.gov/geocoder/geographies/{onelineaddress,coordinates}`
   with `layers=all` → normalized address, WGS84 point, county, tract, block
   group, state, ZIP, ZCTA, CBSA. Verified live for
   "1660 Ringling Blvd, Sarasota, FL 34236".
2. **Census/TIGER enrichment.** Geographic-key joins ride the geocoder
   response. Demographic/market covariates use the Census Data API
   (`api.census.gov` ACS 5-year; now requires a free key → env-gated on
   `CENSUS_API_KEY`; verified live that anonymous access is refused). Local
   TIGER/Line files remain the documented fallback for any join the API
   stops serving — not needed today.
3. **Sarasota County GIS.** ArcGIS REST directory discovered live at
   `ags3.scgov.net/server/rest/services` (folder `Hosted`, 207 services):
   `Parcels` (point query verified — needs a ~25 m buffer due to the layer's
   EPSG:2882 tolerance), `CountyZoning`, `FutureLandUse`, `FEMAFloodZone`,
   `BuildingFootprint`. Parcel, zoning, land use, flood → context.
4. **Manatee County GIS** (Bradenton pilot). Official root
   `www.mymanatee.org/gisits/rest/services`; `opendata/General/FeatureServer/0`
   verified live — one parcel record carries parcel id, census tract/block
   group, FEMA flood zone, future land use, acreage. Charlotte County and
   North Port follow this same adapter shape when added.
5. **FEMA/OpenFEMA.** National Flood Hazard Layer
   `hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer`, layer 28
   ("Flood Hazard Zones", id read from the live directory). Point query
   verified (downtown Sarasota → zone X / 0.2 PCT annual chance).
6. **Overpass (OSM).** `overpass-api.de/api/interpreter`, one bounded query
   per lookup (`shop~doityourself|hardware|trade` within 10 mi), verified
   live (Home Depot/Lowe's near Sarasota). Fair-use respected: min-interval
   between calls, aggressive caching, never in the default test suite.
7. **Paid/optional** — Regrid (parcel), ATTOM (property), Google Geocoding,
   Google Places. Real clients, env-gated; `is_configured()` is False
   without keys; never required for the MVP; mocked in unit tests.

## Why APIs are feature/context sources, not cost labels

- A parcel's year built, area, zoning, flood zone, or distance to a Home
  Depot is **explanatory context** for a cost model — it is not an observed
  rehab cost. Treating context as cost evidence would fabricate labels.
- Out-of-sample evaluation has repeatedly shown the service-category median
  baseline beats geographic segmentation on current data. Until a context
  feature demonstrates lift under `docs/EVALUATION_PROTOCOL.md`, it stays a
  candidate covariate carried in metadata with explicit warnings.
- Assessed/just values on county parcel layers are property **valuations**;
  the adapters deliberately do not expose them as costs.

## Operational rules

- Default unit tests: offline, fixtures only. Live behavior: opt-in suite
  (`REALBOOKS_LIVE_TESTS=1`) and `scripts/enrich_location.py`.
- Responses cache to gitignored `.cache/geo_providers/`; raw payloads,
  shapefiles, and `.env` files never enter git.
- Rate limits honored (Overpass interval; Nominatim — if ever added — ≤1 req/s).
- Every base URL is env-overridable; keys are env-only.

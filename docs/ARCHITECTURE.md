# Architecture

> Visual system diagram (data flow, feedback loops, storage, serving):
> [architecture/system_architecture.md](architecture/system_architecture.md)

## Conceptual separation

| Concern | Where | Contract |
|---|---|---|
| Cost prediction | `src/realbooks_cost_model/pricing/` | Predicts cost from RealBooks transactions + seed priors; geography is fallback structure, not validated signal |
| Location normalize + enrich | `src/realbooks_cost_model/geo/` (`schemas.py`, `enrichment.py`, `zipcodes.py`, crosswalks) | Resolves identity/context for a location; never asserts costs |
| Optional provider adapters | `src/realbooks_cost_model/geo/providers/` | Real live API clients, optional at runtime, normalize at the boundary |
| Validation/evaluation | `src/realbooks_cost_model/evaluation/` | Baseline-first out-of-sample testing; promotion bar lives here |
| Data load + validate | `src/realbooks_cost_model/data/` | Schemas, loaders, validators, provenance (`provenance.py`) |
| CLIs | `scripts/` (this repo's `cli/` layer) | `enrich_location.py`, `estimate_k5_cost.py`, evaluation/report scripts |
| Decisions/reports | `docs/`, `docs/adr/`, generated `reports/` | Current truth in `docs/*.md`; history in `docs/archive/` |

Supporting layers kept for the working MVP: `models/` (K5 baseline
estimator), `modeling/` (legacy grouped-median blend used by demos; ADR 0001
governs retirement), `seed/`, `taxonomy/`, `features/`, `analysis/`
(experimental diagnostics).

## Pricing vs. geography

`pricing.resolve_price_for_location(service_category, zip_code, transactions,
geo_reference, ...)` is the one canonical estimation path. It works on
minimum inputs (category + ZIP + observed data) with **no enrichment, no
network, no credentials** — that is the MVP guarantee.

It optionally accepts `enrichment=GeoEnrichmentResult`. Enrichment attaches
county/CBSA/tract/block-group identity, parcel, flood, and supplier context
to `metadata.geo_enrichment` and emits four named warnings
(`external_geo_features_available_but_not_validated_for_pricing`,
`parcel_context_used_as_covariate_not_cost_label`,
`flood_context_available_not_direct_price_observation`,
`supplier_context_available_not_direct_price_observation`). It never changes
support counts, selected geography, credibility, or the estimate — because no
external geo feature has demonstrated out-of-sample pricing lift.

## Adapter pattern (real live clients)

`geo/providers/base.py` defines the contract:

```python
class GeoProvider:
    name: str
    def is_configured(self) -> bool: ...   # keyless free -> True; paid -> env check
    def enrich(self, query: LocationQuery) -> ProviderResult: ...
```

Every adapter is a working client against the provider's documented public
endpoint — request building, response parsing, normalization into the
internal schemas (`geo/schemas.py`), error handling. Endpoints were
discovered from live service directories and verified with real Florida
lookups. Provider fields never leak past the adapter boundary.

Shared HTTP layer (`geo/providers/http.py`, stdlib `urllib` — zero new
dependencies): explicit timeouts, bounded retry/backoff, descriptive
User-Agent, per-provider rate limiting (Overpass fair use), and a gitignored
on-disk response cache (`.cache/geo_providers/`,
`REALBOOKS_GEO_CACHE_DIR` to relocate). Credentials and base-URL overrides
come from environment variables only.

Free default stack (orchestrated in this order by `geo/enrichment.py`):
Census Geocoder → Sarasota County GIS / Manatee County GIS (county-matched) →
FEMA NFHL → Overpass. Env-gated: Census Data API (`CENSUS_API_KEY`), Regrid
(`REGRID_API_TOKEN`), ATTOM (`ATTOM_API_KEY`), Google Geocoding/Places
(`GOOGLE_MAPS_API_KEY`).

## Fallback behavior

Every adapter returns a partial result with warnings on timeout, HTTP error,
rate limit, or empty match — never an exception. Orchestration accumulates
warnings and produces a usable `GeoEnrichmentResult` at whatever
`enrichment_level` the providers could reach (`none`/`location`/`partial`/
`full`). With zero providers, pricing still works (Invariant: MVP without
enrichment).

## Two-tier test policy

1. **Default suite — fully offline.** Every adapter is exercised against
   recorded real-response fixtures (`tests/fixtures/geo/`) with the HTTP
   layer mocked; degradation paths assert warnings-not-exceptions. No
   network, no credentials, ever.
2. **Opt-in live suite** — `REALBOOKS_LIVE_TESTS=1 pytest
   tests/test_live_geo_providers.py`. Hits each free provider's real
   endpoint for a known Florida location and asserts a normalized result.
   Paid-provider live tests additionally require their env credentials and
   skip otherwise.

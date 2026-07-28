# Architecture

> Visual system diagram (data flow, feedback loops, storage, serving):
> [architecture/system_architecture.md](architecture/system_architecture.md)
>
> Current estimator classification:
> [architecture/estimator_surface.md](architecture/estimator_surface.md).
>
> Focused scope-catalog and technology-stack diagram:
> [architecture/scope_catalog_feedback_architecture.md](architecture/scope_catalog_feedback_architecture.md).

## Conceptual separation

| Concern | Where | Contract |
|---|---|---|
| Default scope planning | `pricing/scope_catalog.py` + `pricing/scope_evidence.py` | Predefined scope, static broad-market prior, descriptive scope aggregates, exact-market credibility weights, anomaly review, immutable capture |
| Frozen billing serving | `src/realbooks_cost_model/serving/` | Validates requests, routes grain, applies decision guidance, and captures immutable predictions |
| Frozen billing prediction | `pricing/positive_billing_estimator.py` + `pricing/serving_policy.py` | Category/subcategory partial pooling with paired conformal intervals and evidence-tier abstention |
| Location normalize + enrich | `src/realbooks_cost_model/geo/` (`schemas.py`, `enrichment.py`, `zipcodes.py`, crosswalks) | Resolves identity/context for a location; never asserts costs |
| Optional provider adapters | `src/realbooks_cost_model/geo/providers/` | Real live API clients, optional at runtime, normalize at the boundary |
| Validation/evaluation | `src/realbooks_cost_model/evaluation/` | Baseline-first out-of-sample testing; promotion bar lives here |
| Data load + feedback | `src/realbooks_cost_model/data/` | Schemas, loaders, provenance, immutable request capture, outcome updates, and linkage |
| CLIs | `scripts/` (this repo's `cli/` layer) | `enrich_location.py`, `estimate_k5_cost.py`, evaluation/report scripts |
| Decisions/reports | `docs/`, `docs/adr/`, generated `reports/` | Current truth in `docs/*.md`; history in `docs/archive/` |

Supporting layers remain for research and compatibility: the geographic
resolver under `pricing/`, baseline models under `models/`, the legacy
grouped-median prototype under `modeling/`, seed priors, taxonomy, feature,
and analysis modules. They are not the current Streamlit serving estimator.

## Current estimator vs. geography

The default scope-catalog surface uses a separate ADR 0017 geography policy:
state benchmark profiles and five Florida metro labor profiles initialize the
static side of a scope allowance. ZIPs within a broad profile are invariant.
Only direct finalized outcomes for the same scope and broad market can
gradually replace that static weight. Historical proxy aggregates and
synthetic scenarios have weight zero.

`serving.estimate_service.serve_estimate` is the current stable callable.
Individual-expense requests use the frozen positive-billing artifact. Only
category and subcategory influence the point and calibrated interval.
Geography is returned as diagnostic metadata with production weight `0.0`.

`pricing.resolve_price_for_location` remains a legacy/research compatibility
surface for geographic fallback studies. New serving behavior must not route
through it without a governed promotion decision.

Optional enrichment attaches county/CBSA/tract/block-group identity, parcel,
flood, and supplier context. It never changes the current production estimate
because no external geographic feature has demonstrated governed
out-of-sample lift.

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
`full`). With zero providers, the core internal planning estimator still works.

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

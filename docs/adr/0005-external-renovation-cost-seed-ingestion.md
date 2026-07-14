# ADR 0005: Opt-In External Renovation-Cost Seed Ingestion

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** partial
- **Promotion:** not promoted
- **Evidence:** source adapters and captured inputs exist, but none of these benchmark priors has earned training-truth or geographic-support eligibility.

## Context

Our own out-of-sample work and the research reports agree that **geography is a
weak predictor; the bottleneck is missing scope and property-context
features.** A scraper that collapses each external page to a single
`zip → cost` number therefore reinforces the weakest signal we have. Any
external estimator data we ingest must preserve the **finest scope granularity
each site exposes** (project/scope type, quality/finish tier, line-item or
unit-cost breakdown, native geographic granularity, room/area as an orthogonal
tag) and only fall back to coarse aggregates when nothing finer exists.

These sources are also, unambiguously, **benchmark priors — not observed
transactions and not ground truth.** They may seed cold-start cells and bound
ranges, but must never be weighted like RealBooks transactions and never enter
a ZIP-level validation path (consistent with ADR 0004 / the model-side
provenance firewall in `data/provenance.py`).

## Decision

Add `realbooks_cost_model.seed.external_ingestion` — an additive, **opt-in,
off-by-default** package that mines zip-resolvable renovation-cost data from
three external estimator sites behind one shared adapter contract.

- **One adapter per site**, all subclassing `ExternalSeedAdapter`
  (`base.py`) with the shared `fetch → parse → normalize → validate`
  lifecycle, so a site can be disabled independently:
  - `PropertyBlueprintAdapter` — `property_blueprint.py`
  - `HouseRemodelCostAdapter` — `house_remodel_cost.py`
  - `CostToRenovateAdapter` — `cost_to_renovate.py`
- **Output schema** `ExternalSeedRecord` (`models.py`) carries full web lineage:
  `source_site`, `source_url`, `retrieved_at` (UTC, enforced), `geo_key` +
  `geo_granularity`, `taxonomy_node` + `taxonomy_category`, `scope_tier`,
  `value` + `unit`, `raw_scope_label` (verbatim, pre-crosswalk, kept so
  crosswalk decisions stay reversible), `quality_tier`, `room_or_area`,
  `cost_component` (total/labor/material), `low_scope_resolution`,
  `mapping_confidence`/`mapping_method`/`manual_review_required`, and a stable
  `record_hash`. Firewall flags `evidence_role = external_seed_prior`,
  `eligible_for_training_truth = False`, and `eligible_for_geo_support = False`
  are baked into the type and cannot be set true.
- **Idempotent** writes (`storage.upsert_records`) keyed on `record_hash`,
  which hashes source identity **excluding price and fetch time** — a changed
  price updates the same logical row instead of duplicating it. Output ordering
  is deterministic; rows from unrelated sources are preserved.
- **Taxonomy mapping** through the existing crosswalk
  (`taxonomy.rehab_taxonomy.map_project_to_category`) so scraped line items map
  into our controlled Tier-1/Tier-2 nodes rather than spawning new categories;
  room/area is preserved as the orthogonal tag, not a category multiplier.
- **Polite HTTP** (`http.py`, stdlib `urllib`, no new dependency): robots.txt
  honored per-site with its crawl delay, rate limiting + jitter, on-disk cache
  of raw payloads under `.cache/external_seed/` (gitignored), descriptive
  research User-Agent, retries only for transient failures. A missing/blocked
  robots file does **not** grant a bypass.

## How to enable a source

Nothing runs by default. Enable explicitly:

```bash
python scripts/ingest_external_seeds.py --enable cost-to-renovate
python scripts/ingest_external_seeds.py --enable property-blueprint --enable house-remodel-cost
```

or programmatically:

```python
from realbooks_cost_model.seed.external_ingestion import run_enabled_sources
records, inserted, updated = run_enabled_sources(["property-blueprint"])
```

Per-adapter enablement also means a single source can be capped or turned off
independently — the containment surface is the adapter, not the framework.

Any live access must continue to follow the repository's public-data policy;
this ADR records the **engineering** role and containment decisions, not a
permissions gate.

## §0 path selection (operational — least-effort path per site)

Live probes of each target picked the cheapest reliable extraction path. No
site declares a `Crawl-delay`, so the default ≥1 req/sec + jitter (already in
`http.py`) is the rate limit.

| Site | Structured source? | Path chosen | Why |
|---|---|---|---|
| Property Blueprint | **Yes** — in-page embedded JSON (`application/json` + `window.__…`); Shopify storefront also exposes `/products.json` | Prefer the embedded JSON; HTML-card parse is the fallback | JSON is more change-robust than rendered cards and carries the finest scope (ZIP, quality tier, line-item splits) |
| House Remodel Cost | Partial — WordPress `/wp-json/` exists but the `/grid/` figures aren't a clean static table | Scrape the grid page | No tidy export for the grid; defensive class-based parse |
| Cost To Renovate | **No server source** — Next.js app, data bundled in client JS (`memoizedProps.projects`), no API call on ZIP entry | **Reuse the already-captured `cost_to_renovate_by_zip.xlsx`; defer the live scraper** | Rendered-HTML scraping yields little; we already hold the full dataset, and it is a single state multiplier (no sub-state signal) |

The `CostToRenovateAdapter` remains in the framework for completeness but is the
**lowest-priority** source to enable live; the xlsx is the better input today.

## Per-site scope-resolution limitations (known, documented)

| Site | Native geo granularity | Scope resolution | Notes |
|---|---|---|---|
| Property Blueprint | up to ZIP | **Finest** — calculator result cards can carry ZIP, quality tier, room, and line-item / material-vs-labor splits | Best per-record scope signal of the three |
| House Remodel Cost | city / national | Medium — project-cost grid, frequently `$/sqft` unit costs | Native geography preserved; not fabricated to ZIP |
| Cost To Renovate | regional / national headline | **Coarsest** — the companion `cost_to_renovate_by_zip.xlsx` confirms a single **state** multiplier (every FL ZIP = 0.92, no sub-state signal); web project pages yield regional/national headline figures → ingested as `regional_headline` + `low_scope_resolution = True` | Treat as a benchmark range bound only, never as ZIP evidence |

Records that yield only a regional headline are **flagged
`low_scope_resolution`, not discarded** — they still bound ranges.

## Roadmap placement

This belongs in **Wave 2** of the deferred-ingestion roadmap
(`docs/DATA_SOURCES.md`): "public procurement/award records + a manual
benchmark table from localized cost guides and contractor quotes." These three
estimator sites are public **cost-guide ranges** — weak cost-label / benchmark
priors, not the parcel/flood/census **context features** of Waves 1/3 and not
ground truth (Wave 0). Promotion gate is unchanged: a source earns any
credibility-weight increase only on demonstrated out-of-sample MAE lift versus
the service-category-median baseline (`docs/EVALUATION_PROTOCOL.md`); until
then it stays an off-by-default prior.

## Honest yield assessment (§7)

- **Property Blueprint — scope-structure prior.** Best scope resolution of the three
  (in-page JSON with ZIP, quality tier, and line-item/material-vs-labor splits).
  Use it to inform scope structure, never as ZIP pricing truth or a training
  label.
- **House Remodel Cost — occasional capture.** Useful `$/sqft` unit costs at
  city/national granularity, but no per-project ZIP signal and no clean export;
  capture only when a bounded refresh is useful, then re-evaluate after the
  baseline gate.
- **Cost To Renovate — captured dataset plus state multipliers; no live scraper.** The numbers live in a
  client-side JS bundle (no server API on ZIP entry), so rendered-HTML scraping
  yields little, and the data is a single state multiplier with no sub-state
  signal. We already hold the complete dataset as `cost_to_renovate_by_zip.xlsx`.
  Do not maintain or enable a live scraper for it; use the captured dataset. This is
  a clean "not worth the maintenance" call, not a parse failure to tune around.

All three remain benchmark priors. None may become training truth or geographic
support without a separate evidence-backed promotion.

## Consequences

- The default pricing/demo/test paths are untouched; the package only runs when
  a source is explicitly enabled, and the default unit suite is offline
  (tests replay committed HTML fixtures under `tests/fixtures/external_seed/`).
- No external estimator value can become training truth or ZIP-validation
  evidence — the firewall flags are immutable on the record type.
- **Deprecated duplicate (documentation status only; not moved or deleted):** an older standalone
  single-site scraper exists at
  `src/realbooks_cost_model/external/cost_to_renovate_scraper.py` with doc
  `docs/external_data/cost_to_renovate.md`. The new `seed/external_ingestion/`
  framework supersedes it for seed-prior ingestion. Do not use the standalone
  path for new work; the two implementations still physically coexist.
- **Tracked cleanup item `ADR-0005-C1` — OPEN:** in a separately scoped code
  change, retire the standalone scraper after confirming no callers depend on
  it. This acceptance pass moves, deletes, and refactors no code.

## Re-evaluation trigger

Named trigger: **External-Prior Baseline Recheck.** Re-evaluate enabling any
site for live ingestion when a captured sample clears the baseline-first
evaluation gate (`docs/EVALUATION_PROTOCOL.md`). Until it does, the adapter
stays off by default — and Cost To Renovate stays on the captured dataset and
state-multiplier path, not a live scrape.

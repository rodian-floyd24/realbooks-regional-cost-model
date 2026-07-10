# RealBooks Regional Cost Model — Architecture Map (2026-06-09)

A package-by-package map of the repository. For each area: what it does, its
status (**canonical / support / legacy / demo / experimental**), who depends on
it, and a keep/rename/deprecate note. Demo-safe framing throughout: this is an
**auditable MVP**, zones are **provisional**, credibility weights are
**engineering priors**, estimates are **directional**.

Status legend:
- **Canonical** — the intended production-direction path.
- **Support** — real, reused infrastructure the canonical path depends on.
- **Legacy** — self-labeled prototype kept for demos/tests; not the future path.
- **Demo** — illustration only; not an estimation contract.
- **Experimental** — benchmark/offline only; never quote from it.

## Top-level directories

| Directory | Purpose | Status |
|-----------|---------|--------|
| `src/realbooks_cost_model/` | The Python package (all estimation logic). | mixed (see below) |
| `app/` | Streamlit demo UI for Aaron, K5-only. | Demo |
| `examples/` | Runnable demo scripts (3-tier blend, grouped-median MVP). | Demo |
| `scripts/` | CLIs: data audit, K5 ingestion, K5 estimate, resolver validation, briefing. | Support/Demo |
| `pipelines/` (in package) | Build modeling/training datasets from raw transactions. | Support |
| `data/` | `raw/ interim/ processed/ external/ reference/ templates/`. Private data is gitignored; only approved templates/reference are versioned. | Support (data) |
| `reports/` | Generated EDA, data-quality, evaluation, zone-validation artifacts. Gitignored unless promoted. | Output |
| `docs/` | Briefings, ADRs, data dictionary, modeling plan, demo readiness, this map. | Docs |
| `tests/` | 46 test files, ~340 test functions → **449 passing** (parametrized). | Contract |
| `notebooks/` | Exploratory only (empty/peripheral). | Experimental |
| `.codex/`, `AGENTS.md` | Agent/Codex instructions. | Meta |

## Package modules (`src/realbooks_cost_model/`)

### `pricing/` — **Canonical estimation path**
The auditable geographic resolver. Self-contained; depends on `geo/` + its own
credibility.
- `geographic_pricing_resolution.py` — **canonical**: `resolve_price_for_location(...)`. The one function to demo.
- `resolution.py` — `GeographicPricingResolution` pydantic result model (the output contract).
- `geographic_support.py` — builds per-(category, geography) support tables (counts, median, CV, recency, credibility).
- `credibility.py` — `compute_credibility_weight` (`support/(support+min_support)` + CV/recency penalties), `blend_local_with_baseline`.
- `provider_geo_support.py` — provider/listing geo **diagnostics only**; actively rejects forbidden pricing columns (`final_price`, `price_estimate`, `local_cost_factor`, `zone_assignment`, `region_zone_id`).
- `geographic_resolver.py` — deprecated stub; raises `NotImplementedError` pointing to the canonical function (a good fence).
- `__init__.py` — curated public exports.
- **Depends on:** `geo/`. **Used by:** resolver tests, `scripts/demo_geographic_pricing_resolution.py`, `scripts/validate_geographic_pricing_resolution.py`. **Keep.**

### `models/` — **Support: K5 service-category baseline estimator**
- `baseline_estimators.py` — `K5MVPBaselineEstimator`, `load_k5_estimator`, `evaluate_k5_estimator`, CLI `main`, and the now-public `build_validation_splits` / `compute_holdout_metrics`. The transparent grouped-median + fallback estimator for K5.
- `credibility.py` — `credibility_weight` = `n/(n+25)`, `classify_support`, `credibility_weighted_estimate`, `CredibilityEstimate`. The K5 engineering prior (k=25).
- `prediction_result.py` — `PredictionResult` public output dataclass.
- `baseline.py` — **Experimental**: a `RandomForestRegressor` benchmark, fenced with a NON-CANONICAL docstring; exercised by one test; never quote estimates from it.
- **Depends on:** `geo/`, `models.credibility`. **Used by:** `scripts/estimate_k5_cost.py`, `geo/zone_validation.py`, tests. **Keep** (it is the baseline component).

### `modeling/` — **Legacy (self-labeled)**
- `cost_estimator.py` — `estimate_blended_cost` + `blend_seed_external_live` (the 3-tier seed → external → live blend).
- `credibility.py` — legacy wrappers + `compute_mvp_credibility_score` = `n/(n+15)` × fallback/source penalties.
- `grouped_estimator.py` — `GroupedMedianEstimator` (item_category + ZIP/zone/county/state/global fallback).
- **Depends on:** `models.credibility` (imports `ENGINEERING_PRIOR_K`), `geo/`. **Used by:** the two `examples/` demos, `app/`, tests (`test_cost_estimator`, `test_modeling_exports`, `test_credibility`, `test_grouped_estimator`). **Keep for now, documented;** see ADR 0001 — retirement is blocked until the 3-tier blend has a canonical home, and several tests pin it.

### `geo/` — **Support: geography**
- `zipcodes.py` — `normalize_zip_code` (string-preserving, leading-zero safe), nearest-ZIP-with-data, centroid lookup, distance matrix.
- `proximity.py` — `find_nearest_zip_with_credible_support` (used by the resolver's nearest-ZIP tier).
- `distance.py` — `safe_haversine_distance_miles`.
- `zones.py` — **two intentional ZIP→zone vocabularies** (see ADR 0002): a coarse "static" table (`assign_regional_cost_zone`) and the provisional four-zone Sarasota set (`get_initial_sarasota_zones`, `assign_zip_to_initial_zone`, `assign_provisional_region_zone`). Both pinned by `test_zones.py`.
- `validated_zones.py` / `zone_validation.py` — validation-aware assignment + holdout/support diagnostics (uses the public `models` helpers). Outputs are diagnostic; zones stay provisional.
- `clustering.py` — KMeans/agglomerative/DBSCAN ZIP clustering (**Experimental**, future dynamic zones).
- `geo_crosswalks.py`, `authoritative_sources.py` — ZIP→county/CBSA crosswalk reference + provenance.
- `provider_schema.py`, `entity_resolution.py`, `location_enums.py`, `location_flags.py` — provider/listing geo modeling (feeds diagnostics).
- **Used by:** `pricing/`, `models/`, `modeling/`. **Keep.**

### `data/` — **Support: schemas, validation, loaders, audit**
- `transaction_schema.py` — `RehabTransaction`, `CanonicalTransaction` (transaction schemas). `schema.py` is a backward-compat re-export shim.
- `reference_schemas.py` — `ExternalBenchmarkCostRecord`, `ZipCodeRecord`, `RehabCostObservation`. `schemas.py` is a backward-compat re-export shim.
- `validators.py` — ZIP/state/cost/source-type/cost-unit validators (the single source of validation truth).
- `loaders.py` — dataset loading. `audit.py` — transaction audit/quality reconciliation.
- **Used by:** pipelines, estimators, external, app. **Keep;** the `*schema*` shims can be removed after one deprecation release (see decision register).

### `external/` — **Support: compliant external benchmark intake**
- `angies_list_schema.py` — `AngiesListManualCollectionRecord` (manual-collection columns; pydantic-validated). **Manual collection only — no scraping.**
- `manual_collection_template.py` — approved template for manual benchmark rows.
- **Used by:** external-benchmark tests. **Keep.** External data is a **prior/benchmark**, never unsupported production evidence.

### `pipelines/`, `features/`, `regions/`, `analysis/`, `evaluation/`, `personalization/`
- `pipelines/` — `build_modeling_dataset`, `build_training_dataset`, `prepare_k5_historical_transactions` (raw → modeling-ready). **Support.**
- `features/` — `build_features`, `normalization`. **Support.**
- `regions/static_regions.py` — `assign_static_region` (e.g. `FL_ZIP_34205`); a separate static-region id scheme used by feature building/tests. **Support/legacy-ish.**
- `analysis/k5_eda.py` — K5 exploratory profiling. **Support/analysis.**
- `evaluation/`, `personalization/` — placeholders for future work. **Future.**

### `reporting/demo_formatter.py` — **Support: demo output shaping**
Formats estimator results (warnings, fallback path, currency) into the shape the
app and demos render. **Keep.**

## Dependency direction (high level)

```
geo/  ◄────────── pricing/ (canonical)
  ▲   ◄────────── models/  (K5 baseline)  ◄── scripts/estimate_k5_cost, geo/zone_validation
  └── ◄────────── modeling/ (legacy) ──► models.credibility   ◄── examples/, app/
data/ ◄────────── pipelines/, external/, estimators
```

No import cycles. `modeling/` depends on `models/` (not vice versa). The
canonical `pricing/` path does not depend on `models/` or `modeling/`.

# Repo Learning Guide

This guide is a path through the current repo, not a replacement for the source-of-truth docs. Start here to understand what runs today, then follow the linked docs for the deeper policy and modeling rationale.

## Thesis & Mental Model

This repo is a Florida-first, research/prototype cost-estimation package for RealBooks rehab and repair work. The canonical pricing path estimates a cost from RealBooks transaction history and seed priors, then reports support, credibility, fallback level, warnings, and limitations. Geography and external APIs are context and candidate features, not validated pricing zones. Public guides and weak external cost sources are priors or weak labels; RealBooks transactions are the only ground-truth labels. See `docs/CURRENT_STATE.md`, `docs/ARCHITECTURE.md`, `docs/DATA_SOURCES.md`, and `docs/EVALUATION_PROTOCOL.md`.

## Repo Map

| Path | Responsibility |
| --- | --- |
| `src/realbooks_cost_model/pricing/` | Canonical pricing resolver, support tables, fallback behavior, credibility blending, and output hardening. |
| `src/realbooks_cost_model/geo/` | Location normalization, official geography, ZIP handling, zone vocabularies, candidate-zone research, enrichment orchestration, and geo schemas. |
| `src/realbooks_cost_model/geo/providers/` | Optional provider adapters for Census, county GIS, FEMA, Overpass, and env-gated paid/keyed providers. |
| `src/realbooks_cost_model/data/` | Data schemas, validators, loaders, provenance stamping, audit helpers, and transaction preparation support. |
| `src/realbooks_cost_model/evaluation/` | Baseline-first validation, grouped validation, candidate-zone/feature evaluation, scope residualization, and support sensitivity. |
| `scripts/` | The repo's actual CLI layer. There is no physical `cli/` directory. Demo commands include `estimate_k5_cost.py`, `enrich_location.py`, and `evaluate_grouped_validation.py`. |
| `data/` | Local data areas: raw private inputs in `data/raw/`, processed generated outputs in `data/processed/`, stable reference/template files in `data/reference/` and `data/templates/`. |
| `docs/` | Current truth, methodology, ADRs, stakeholder notes, and demo guides. Generated evidence lives under `reports/`. |

## The Pricing Path

Working today: `realbooks_cost_model.pricing.resolve_price_for_location`, exported from `src/realbooks_cost_model/pricing/__init__.py`, is the canonical resolver. The K5 demo CLI that exercises the working estimator surface is `scripts/estimate_k5_cost.py`.

The resolver walks a support-gated fallback hierarchy documented in `README.md` and `docs/ARCHITECTURE.md`: ZIP, nearest credible ZIP, zone, county, CBSA, state, then service-category baseline. `src/realbooks_cost_model/pricing/geographic_pricing_resolution.py` records every accepted/rejected step in a fallback trace and returns warnings when local geography is sparse, provisional, or not validated.

Credibility is explainable. `src/realbooks_cost_model/pricing/credibility.py` computes `support/(support + min_support)`, then applies optional variance and recency penalties. `blend_local_with_baseline` shrinks local estimates toward the service-category baseline. The output includes support count, credibility score/label, fallback level, warning codes, and limitations.

Fallback behavior is deliberate, not failure. A run against an unseen ZIP still returns an estimate if the service category has support:

```bash
python scripts/estimate_k5_cost.py \
  --input data/processed/k5_2023_historical_transactions_cleaned.csv \
  --service-category repairs_maintenance \
  --zip-code 99999 \
  --json
```

Observed output summary: predicted cost `$104.04`, support count `533`, credibility score `0.955`, fallback level `service_category`, with warnings including `ZIP is unseen; using broader geographic fallback`, `Current zone is provisional and not statistically validated`, and `Fallback reached only service_category`.

## The Geo/Enrichment Path

Working today: `src/realbooks_cost_model/geo/enrichment.py` exposes `enrich_location`. It builds a `GeoEnrichmentResult` by normalizing input, calling provider adapters, merging partial context, and accumulating warnings. It returns a result even when providers skip or fail.

The adapter contract lives in `src/realbooks_cost_model/geo/providers/base.py`: a provider has `name`, `is_configured()`, and `enrich(query) -> ProviderResult`. The default stack in `src/realbooks_cost_model/geo/providers/__init__.py` is Census Geocoder, Sarasota County GIS, Manatee County GIS, FEMA NFHL, and Overpass suppliers. `all_providers()` adds env-gated Census Data API, Regrid, ATTOM, Google Geocoding, and Google Places.

Live enrichment example:

```bash
python scripts/enrich_location.py \
  --address "1660 Ringling Blvd, Sarasota, FL 34236" \
  --json
```

Observed output summary: exact Census match for ZIP `34236`, county `Sarasota`, ZCTA `34236`, tract `12115000102`, block group `121150001023`, CBSA `35840`; Sarasota parcel context with parcel ID `2027070053` and zoning `DTC`; Overpass supplier context with nearest big-box supplier `5.09` miles and `4` suppliers within 5 miles; enrichment level `partial`; warning `fema_nfhl: no NFHL flood polygon at point`.

Enrichment is optional and not load-bearing. A provider failure is converted into a warning by the real orchestration code:

```bash
PYTHONPATH=src python - <<'PY'
from realbooks_cost_model.geo.enrichment import enrich_location
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import LocationQuery, ProviderResult

class DemoDownProvider(GeoProvider):
    name = "demo_down_provider"
    def is_configured(self) -> bool:
        return True
    def enrich(self, query: LocationQuery) -> ProviderResult:
        raise RuntimeError("demo outage")

result = enrich_location(zip_code="34236", providers=[DemoDownProvider()])
print("enrichment_level:", result.enrichment_level)
print("zip_code:", result.canonical_location.zip_code)
print("warnings:", result.warnings)
PY
```

Observed output: `enrichment_level: location`, `zip_code: 34236`, and warning `demo_down_provider: unexpected error (demo outage); skipped`.

## The Honesty Model

The provenance policy is implemented in `src/realbooks_cost_model/data/provenance.py`. Every ingested row is classified by `source_type`, `cost_role`, and `credibility_weight`.

The two central enforcement rules are:

1. Only `realbooks_transaction` may carry `cost_role=ground_truth_label`.
2. Any `*_context` source must carry `cost_role=context_feature` and may not populate target costs.

The code also caps non-RealBooks cost sources at credibility weight `0.5`. This prevents permit valuations, public procurement awards, cost guides, manual quote ranges, and external benchmarks from being silently treated as actual RealBooks rehab invoice labels. The policy is summarized in `docs/DATA_SOURCES.md`.

## Evaluation Protocol

The repo is baseline-first. `docs/EVALUATION_PROTOCOL.md` defines the service-category median as the reference model. Candidates must beat it out of sample before they earn weight.

Working evaluation code lives in `src/realbooks_cost_model/evaluation/` and includes repeated random splits, grouped validation, scope residualization, candidate-zone evaluation, support sensitivity, and geography-feature evaluation. The promotion bar requires held-out support, average training support, at least 5% MAE improvement, improvement in at least 70% of splits, and a bootstrap 95% CI above zero. Even then, the status is pending human review, not final validation.

Demo-safe grouped validation command:

```bash
python scripts/evaluate_grouped_validation.py \
  --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
  --folds 2 \
  --random-splits 2 \
  --output-dir /tmp/realbooks_demo_eval
```

Observed output: reports were written under `/tmp/realbooks_demo_eval/`; the summary says 1,169 rows, 16 categories, grouped modes for property, vendor, time, ZIP, and random splits. Headline examples: property-held-out category baseline MAE `$447.36`, subcategory `$427.69`, geographic `$468.56`; time-held-out category `$507.31`, subcategory `$454.42`, geographic `$518.92`. Candidate geography remains experimental.

## How To Run It

Setup:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Data prerequisite for the K5 demo: `data/processed/k5_2023_historical_transactions_cleaned.csv`. This file exists in the current workspace. If it must be regenerated, use `scripts/prepare_k5_historical_transactions.py` with the private workbook in `data/raw/`; do not commit raw private files.

Pricing CLI:

```bash
python scripts/estimate_k5_cost.py \
  --input data/processed/k5_2023_historical_transactions_cleaned.csv \
  --service-category repairs_maintenance \
  --zip-code 34231 \
  --json
```

Observed output summary: predicted cost `$104.04`, support count `533`, credibility score `0.955`, high credibility label, fallback level `service_category`, and warnings that the ZIP/zone assignment is provisional and the estimate requires human review.

Enrichment CLI:

```bash
python scripts/enrich_location.py \
  --address "1660 Ringling Blvd, Sarasota, FL 34236" \
  --json
```

Observed output summary: exact Census location, Sarasota parcel context, Overpass supplier context, partial enrichment, and a FEMA no-polygon warning.

Evaluation CLI:

```bash
python scripts/evaluate_grouped_validation.py \
  --transactions data/processed/k5_2023_historical_transactions_cleaned.csv \
  --folds 2 \
  --random-splits 2 \
  --output-dir /tmp/realbooks_demo_eval
```

Observed output summary: grouped validation reports written to `/tmp/realbooks_demo_eval`; no candidate pricing zone was promoted.

Test layout:

```bash
pytest -q
python -m compileall src tests
```

Current verification on 2026-06-12:

- `python -m compileall -q src tests` completed with exit `0`.
- `pytest -q` currently fails during collection with seven import errors in audit/loaders/schema/K5 EDA tests, including missing `DEFAULT_CURRENT_INPUT`, `load_transactions_csv`, `load_historical_transactions_xlsx`, `build_categorical_profile`, and `ExternalBenchmarkCostRecord`.
- A focused offline suite passed: `pytest -q tests/test_geo_enrichment.py tests/test_provider_geo_does_not_price.py tests/test_pricing_credibility.py tests/test_data_provenance.py tests/test_demo_mvp_cost_estimation.py` returned `29 passed in 109.47s`.

Offline vs. live provider tests:

```bash
pytest -q tests/test_geo_providers_offline.py
REALBOOKS_LIVE_TESTS=1 pytest tests/test_live_geo_providers.py
```

Default tests should not require network or credentials. Live tests are opt-in and may depend on provider availability; paid/keyed provider checks require their env vars.

## How To Extend It

Add a provider:

1. Implement `GeoProvider` in `src/realbooks_cost_model/geo/providers/`.
2. Normalize responses into `geo.schemas.ProviderResult`; do not leak provider-native fields past the adapter boundary.
3. Make `is_configured()` false when required credentials are missing.
4. Add mocked/offline fixture tests under `tests/fixtures/geo/` and opt-in live coverage only when appropriate.
5. Treat returned data as context until `src/realbooks_cost_model/evaluation/geography_feature_eval.py` shows out-of-sample lift.

Add a data source with provenance:

1. Decide `source_type` and `cost_role` using `docs/DATA_SOURCES.md`.
2. Stamp every row through `src/realbooks_cost_model/data/provenance.py`.
3. Run provenance validation; context sources cannot populate targets, and non-RealBooks cost evidence is capped.
4. Keep raw inputs in `data/raw/`, processed outputs in `data/processed/`, stable public/reference files in `data/reference/`.
5. Promote only after ingestion correctness and baseline-first evaluation both pass.

Propose a candidate feature:

1. Document the feature and why it might explain residual cost after scope/category effects.
2. Add it as a covariate or candidate feature, not a pricing zone.
3. Evaluate against service-category median and grouped folds.
4. Keep it `provisional` unless it clears the promotion bar and human review.

## Glossary

| Term | Meaning in this repo |
| --- | --- |
| ZCTA | Census ZIP Code Tabulation Area; useful identity/context, not the same as USPS ZIP delivery geography. |
| ZIP | String identifier for postal geography; preserve leading zeros. |
| CBSA | Core Based Statistical Area; broad metro-level context/fallback identity. |
| Tract/block group | Census geographies returned by enrichment; candidate context features only. |
| Credibility weight | Engineering prior for blending local evidence with baseline, based mainly on support and optionally penalized for variance/recency. |
| Benchmark prior | External or seed pricing evidence used as a prior/range check, not a ground-truth label. |
| Ground-truth label | Actual RealBooks transaction cost. Only `realbooks_transaction` may carry this role. |
| Weak cost label | Imperfect external cost evidence such as permit valuation or procurement award; lower trust and capped until evaluated. |
| Context feature | Location/property/market facts such as parcel, flood, supplier, or census attributes; never the target. |
| Provisional zone | A geography vocabulary or fallback grouping that has not cleared the promotion bar. |
| Validated pricing zone | A status no current geography has earned. Requires out-of-sample lift and human review. |

## Source-Of-Truth Pointers

| Topic | Go to |
| --- | --- |
| Current status and what works | `docs/CURRENT_STATE.md` |
| Architecture and pricing/geography separation | `docs/ARCHITECTURE.md` |
| Source roles and acquisition waves | `docs/DATA_SOURCES.md` |
| Evaluation and promotion bar | `docs/EVALUATION_PROTOCOL.md` |
| Plain-language demo | `docs/MVP_DEMO_GUIDE.md` |
| Credibility methodology | `docs/methodology/CREDIBILITY.md` |
| Geography safety | `docs/architecture/geography_safety_guards.md` |
| ADRs | `docs/adr/` |

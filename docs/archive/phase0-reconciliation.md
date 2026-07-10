# Step 0 — Baseline, Phase 1 Reconciliation & Caller Inventory

This is the ground-truth reconciliation the execution plan's Step 0 requires,
run against the actual source tree (not the audit prose). It records the green
baseline, the true status of every Phase 1 item, and the caller/import inventory
that the Phase 2A migration depends on.

## 1. Green baseline

- **Result:** `python -m pytest -q` → **449 passed**, ~155 s, run on the author's machine.
- This is the reference point. Every later gate compares against 449 passing with no behavioral diff.
- Note on environment: the agent sandbox cannot run the suite (the `.venv` is macOS-built and `scikit-learn`/`pydantic`/`scipy`/`pytest` aren't installable there with no network). Agent-side verification used `py_compile` plus a shimmed end-to-end run of the resolver. **Authoritative test runs happen on the developer machine.**

## 2. Phase 1 status (done / partial / not started)

| Item | Status | Evidence |
|------|--------|----------|
| 1A — curated public surface + `__version__` | **Done** | root `__init__.py` lazily exposes `resolve_price_for_location` + `__version__ = "0.1.0"`; `pricing/__init__.py` exports the resolver, result model, support + credibility helpers |
| 1B — fence the RandomForest benchmark | **Done** | `models/baseline.py` carries an explicit NON-CANONICAL docstring; still exercised by `test_modeling_exports.py` |
| 1C — credibility policy doc | **Done** | `docs/methodology/CREDIBILITY.md` documents all three formulas and which layer each governs |
| 1C (optional) — extract shared numeric validators | **Not started** | deliberately deferred; touches 3 credibility modules and risks an import cycle — treat as a reviewed PR, only if behavior-identical |
| 1D — document the two zone vocabularies in code | **Done** | comment in `geo/zones.py` explaining the coarse static vocabulary vs the provisional four-zone set are intentional and locked by `tests/test_zones.py` |
| 1E — fallback test matrix | **Effectively covered** | the matrix already exists across `test_geographic_pricing_resolver.py`, `test_geographic_pricing_resolution_integration.py`, `test_sparse_geography_guardrails.py`, `test_provider_geo_does_not_price.py`; gaps (empty reference, schema mismatch, high-confidence label) added in `test_resolver_edge_cases.py`. Not consolidated into a single module (optional). |
| 2D (started early) — schema naming collision | **Partial** | `data/schema.py` → `data/transaction_schema.py` done, with `schema.py` kept as a compat re-export shim. The symmetric `schemas.py` → `reference_schemas.py` rename is **not** done. |

All merged Phase 1 changes are additive (new exports, docstrings, comments, docs,
new tests). No estimate value, output schema, or existing import path changed.

## 3. Caller / import inventory (the Phase 2A map)

### 3a. Already on the canonical `pricing/` path — no migration needed
- `scripts/demo_geographic_pricing_resolution.py` → `resolve_price_for_location`
- `scripts/validate_geographic_pricing_resolution.py` → pricing resolution/credibility
- `scripts/generate_expert_demo_briefing.py` → pricing credibility/formatter
- `src/realbooks_cost_model/reporting/demo_formatter.py` → formats resolver output
- Tests: `test_geographic_pricing_resolver`, `test_geographic_pricing_resolution_integration`, `test_sparse_geography_guardrails`, `test_provider_geo_does_not_price`, `test_resolver_edge_cases`, `test_pricing_credibility`, `test_pricing_resolution_models`

### 3b. Legacy `modeling/` callers (the only real 2A candidates)
- `examples/demo_mvp_cost_estimation.py` → `modeling.cost_estimator.estimate_blended_cost`, `modeling.grouped_estimator.GroupedMedianEstimator`, `modeling.credibility.compute_mvp_credibility_score`
- `examples/demo_realbooks_mvp_estimator.py` → `modeling.grouped_estimator.GroupedMedianEstimator`
- `app/demo_streamlit_app.py` → `modeling.grouped_estimator.GroupedMedianEstimator`

### 3c. `models/` (K5) callers
- `scripts/estimate_k5_cost.py` → `models.baseline_estimators.main` (K5 CLI entry point)
- `src/realbooks_cost_model/geo/zone_validation.py` → `models.credibility.classify_support`, **and private** `models.baseline_estimators._metrics`, `_validation_splits`
- `src/realbooks_cost_model/geo/validated_zones.py` → `models.credibility.classify_support`
- Tests: `test_baseline_estimators`, `test_zone_validation`, `test_credibility_estimator`, `test_modeling_exports`

### 3d. Cross-stack dependencies to respect during 2B
- `modeling/credibility.py` imports `models.credibility.ENGINEERING_PRIOR_K` → **`modeling/` depends on `models/`**; collapsing `modeling/` must not orphan this constant.
- `geo/zone_validation.py` reaches into **private** functions of `models/baseline_estimators.py` (`_metrics`, `_validation_splits`) → a private-API coupling; promote these to a public helper before any `models/` refactor.

### 3e. Credibility-module consumers (for the "three formulas" work)
- `pricing.credibility` → pricing path + `test_pricing_credibility`, `test_sparse_geography_guardrails`
- `models.credibility` → `geo/zone_validation`, `geo/validated_zones`, `modeling/credibility`, `test_credibility_estimator`
- `modeling.credibility` → `modeling/` internals, `examples/demo_mvp_cost_estimation.py`, `test_credibility`

## 4. Reconciliation findings that reshape Phase 2

1. **2A is mostly already satisfied for the geographic-pricing concern.** Every geographic-pricing caller already routes through `resolve_price_for_location`. The remaining `modeling/`/`models/` callers (§3b, §3c) are demos and a CLI that intentionally showcase *different* layers (3-tier seed/live blend, grouped-median, K5 baseline). They are **not** like-for-like swaps for the resolver — different inputs (DataFrames vs scalars), different outputs, different purpose. Forcing them onto the resolver would misrepresent what they demonstrate. Recommendation: scope 2A as "declare + surface the canonical path" (done) rather than a blanket caller rewrite.

2. **`geo/` validation depends on `models/` private internals.** Before 2B can touch `models/`, `models/baseline_estimators._metrics` and `_validation_splits` should be promoted to a documented public API, or `geo/zone_validation.py` re-pointed — otherwise the collapse breaks zone validation.

3. **The schema rename (2D) is half done and safe to finish** independently (rename `schemas.py` → `reference_schemas.py` with a compat shim, update its test import).

## 5. Recommended next actions

- **Lowest risk / highest clarity:** finish 2D symmetry (`schemas.py` → `reference_schemas.py` + shim).
- **Before any 2B work:** promote the two private `models/baseline_estimators` helpers used by `geo/`.
- **2A:** treat as "canonical declared + surfaced" (already done); do not rewrite the layer-demo call sites.
- **2C (zones):** unchanged from the plan — an ADR decision, never a quiet mapping edit.

## 6. Open decisions (unchanged, for the team)

1. Converge the two zone vocabularies, or keep both layers? (Gates 2C.)
2. Remove `modeling/` outright, or keep documented compat shims? (Shapes 2B.)
3. The long-term canonical output contract the `pricing/` dict commits to. (Gates 2A adapters, if any.)
4. Deprecation-window length before legacy entry points are removed.

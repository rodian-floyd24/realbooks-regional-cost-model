# RealBooks Regional Cost Model — Code Audit & Refactor Plan

**Scope of this pass:** geographic pricing logic, package architecture / module
deduplication, and credibility weighting. The K5 baseline estimator internals
(`models/baseline_estimators.py`) and the data-ingestion/audit layer were not
deeply reviewed here and are noted as follow-ups.

**Status of the project:** auditable MVP. The code is careful about not
overclaiming (provisional zones, "engineering prior" not a learned actuarial
parameter, provider geography kept diagnostic-only). That discipline is good and
should be preserved. The problems below are structural, not a question of intent.

---

## Overall judgment

The repository contains **three parallel estimation stacks that overlap in
purpose but disagree in output schema and in credibility math.** Individually
each stack is reasonably well written; together they make it impossible for a
reviewer — or a stakeholder reading a quoted price — to say which code path and
which formula produced an estimate. That is the single biggest gap between the
current state and a "professional, auditable" MVP.

The geographic pricing resolver (`pricing/`) is the strongest, most
assignment-aligned component and should be declared the canonical estimation
path. The largest concrete bug is an internal inconsistency in the Sarasota
ZIP→zone seed data.

---

## The three overlapping stacks

| Stack | Entry points | Output type | Credibility formula | Status |
|-------|--------------|-------------|---------------------|--------|
| `pricing/` | `resolve_price_for_location()` | `GeographicPricingResolution` → dict (+ `fallback_trace`, `provider_geo_support_summary`) | `support / (support + min_support)` with CV + recency penalties; `min_support` varies by geo level (zip 10 … state 30) | **Canonical (recommended)** — self-contained, auditable, fallback order matches the spec |
| `models/` | `K5MVPBaselineEstimator`, `PredictionResult` | `PredictionResult` dataclass | `n / (n + 25)` (k = 25 engineering prior) | Baseline/evaluation support; not the canonical quote path |
| `modeling/` | `GroupedMedianEstimator`, `estimate_blended_cost()` | `GroupedCostEstimate`, `BlendedCostEstimate` | `n / (n + 15)` × fallback-penalty × source-penalty | Legacy/prototype compatibility; retained for existing demos/tests |

Earlier repo snapshots had more than one surface that could read as canonical.
Current policy is single-entry: quoted estimates route through
`pricing.resolve_price_for_location()`, while baseline/prototype layers remain
supporting or compatibility surfaces.

---

## Critical issues

**1. Single canonical estimation entry point.** Resolved in current architecture:
`pricing.resolve_price_for_location()` is the canonical estimator, exposed from
the top-level package and from `pricing`. `models/` is the baseline/evaluation
component and `modeling/` is legacy/prototype compatibility.

---

## High-priority issues

**2. Three credibility formulas, none reconciled.** `models/credibility.py`
(`n/(n+25)`), `pricing/credibility.py` (`support/(support+min_support)` + CV +
recency penalties), and `modeling/credibility.py::compute_mvp_credibility_score`
(`n/(n+15)` × penalties) return different weights for the same support count.
This may be defensible (different layers, different goals) but it is undocumented.
*Fix:* add one short "credibility policy" note stating which formula governs
which layer and why the constants differ, and share the numeric validators that
are currently copy-pasted across all three modules.

**3. Black-box benchmark model sits beside the transparent MVP.**
`models/baseline.py` trains a `RandomForestRegressor`. It is not exported from
`models/__init__.py`, but it *is* exercised by `test_modeling_exports.py`
(`test_baseline_model_trains_and_reports_rmse`), so it is a deliberate offline
benchmark, not dead code. The risk is only that its purpose was undocumented and
could be mistaken for the MVP path, which contradicts the "transparent,
auditable, not black-box" philosophy. *Fix (done):* fenced with an explicit
NON-CANONICAL docstring; keep it as a benchmark, do not quote estimates from it.

**4. Fragmented zone surface and two overlapping ZIP→zone vocabularies.** Zone
logic is spread across `geo/zones.py`, `geo/validated_zones.py`,
`geo/zone_validation.py`, `geo/clustering.py`, and `regions/static_regions.py`,
with at least five assignment functions (`assign_regional_cost_zone`,
`assign_provisional_region_zone`, `assign_zip_to_initial_zone`,
`assign_validated_zone`, plus the clustering routines). In particular
`assign_regional_cost_zone()` uses a coarse "static" vocabulary
(`SRQ_COASTAL_CORE`, `SRQ_CENTRAL_CORE`, `MANATEE_SOUTH`, …) while
`assign_zip_to_initial_zone()` uses the provisional four-zone hypothesis set
(`SRQ_COASTAL_PREMIUM_BARRIER`, …). The same ZIP can therefore return different
zone IDs from different functions. **This is intentional and locked by the test
suite (`tests/test_zones.py`), not a runtime bug** — but it is undocumented and
easy to mistake for one (as this audit initially did). *Fix (Phase 2, needs
sign-off):* document the two layers explicitly and decide whether to keep them
separate or converge on one vocabulary; do not silently change the mappings,
because tests assert the current values.

---

## Medium-priority issues

**5. Confusingly named schema modules (not actually redundant).**
`data/schema.py` (`RehabTransaction`, `CanonicalTransaction`) and
`data/schemas.py` (`ExternalBenchmarkCostRecord`, `ZipCodeRecord`,
`RehabCostObservation`) hold *different* classes and each has its own test file,
so this is a naming-clarity issue, not duplicated logic. *Fix (low priority):*
rename one (e.g. `transaction_schema.py` vs `reference_schemas.py`) with a
compatibility re-export for one release. Do not merge the classes.

**6. Inconsistent public surface.** The root `__init__.py`, `pricing/__init__.py`,
and `geo/__init__.py` export nothing, while `models/` and `modeling/` export full
APIs. The canonical resolver currently has no curated public surface and the
package has no `__version__`.

**7. Same-named function on two layers (intentional, tested).**
`modeling/cost_estimator.py` exposes `blend_seed_external_live` as a thin
scalar-returning wrapper around the identically named function in
`modeling/credibility.py`. It reads as a shadow, but both the wrapper and the
export are asserted by tests (`test_cost_estimator.py`, `test_modeling_exports.py`),
so it is a deliberate compatibility surface. *Fix (optional):* add a one-line
docstring noting the wrapper's role; do not rename or remove (tests depend on it).

---

## What is already good (keep it)

- Fallback order in `pricing/` (zip → nearest credible zip → zone → county → CBSA → state → service-category baseline) matches the canonical spec exactly.
- Provider/listing geography is summarized as a diagnostic only and never touches support counts or the final price (`provider_geo_ignored: True`).
- ZIP normalization preserves leading zeros and rejects bad input centrally (`geo/zipcodes.normalize_zip_code`).
- `fallback_trace` makes each resolution decision auditable.
- Language is demo-safe throughout (provisional, credibility-weighted, engineering prior).

---

## Refactor plan (prioritized)

**Phase 1 — safe, additive, no behavior change (done in this pass):**

1. Add a curated top-level `__init__.py` exposing the canonical entry point (lazy import) and a `__version__`; add exports to `pricing/__init__.py`. No existing import path changes.
2. Fence `models/baseline.py` (RandomForest) with an explicit experimental/non-canonical docstring (docstring only).
3. Add `docs/methodology/CREDIBILITY.md` documenting the three formulas and which layer each governs.
4. Add an in-code comment in `geo/zones.py` documenting that the two ZIP→zone vocabularies are intentionally distinct (no mapping values changed).

All Phase 1 edits are additive (new exports, docstrings, comments, docs). No
estimate value, output schema, or import path changes, so the existing test
suite should remain green. The earlier attempt to "fix" the zone mappings was
reverted once `tests/test_zones.py` showed the two vocabularies are intentional.

**Phase 2 — needs team sign-off before behavior changes:**

5. Keep `pricing.resolve_price_for_location()` as the one canonical quote/resolution estimator; migrate any future quote-producing caller onto it.
6. Collapse `modeling/` into clearly marked legacy/compat shims or remove it once nothing imports it.
7. Document (and decide whether to converge) the two zone vocabularies; consolidate the duplicate `data/schema*.py` modules.
8. Add the fallback-hierarchy test matrix from the code-review skill (happy path, invalid/missing/sparse ZIP, each fallback tier, provider-geo-ignored, high-variance, stale data, schema mismatch).

Phase 2 changes touch import paths and public output shapes, so they should land
against a green test suite and a stakeholder review rather than blind.

---

## Demo-safe summary

"We pointed the package at one auditable geographic resolution path as the
canonical estimator, documented how credibility weighting works at each fallback
level, and fenced off an experimental model that isn't part of the MVP. The
zones remain provisional until support counts and holdout error justify them,
and the service-category baseline is still the strongest fallback."

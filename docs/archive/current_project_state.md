# RealBooks Regional Cost Model — Current State Report (2026-06-09)

Companion docs: `repo_architecture_map.md`, `demo_briefing_for_ray.md`,
`decision_register.md`, `remaining_work_plan.md`, `CREDIBILITY.md`,
`code-audit-and-refactor-plan.md`, `phase0-reconciliation.md`, `adr/`.

Framing: **auditable MVP**, not a production pricing engine. Zones are
**provisional**. Credibility weights are **engineering priors**, not learned
actuarial parameters. Estimates are **directional**.

---

## A. Executive summary

The repository is a well-structured, heavily-tested **auditable MVP** for
regional rehab-cost estimation, built around Aaron's K5 2023 Sarasota
transaction history (1,169 cleaned records). It has **one canonical, auditable
estimation path** — `pricing.resolve_price_for_location` — that walks a
documented geographic fallback hierarchy, returns support counts, a credibility
weight, a confidence label, warnings, and a full audit trail, and keeps provider
geography strictly diagnostic. The test suite is large (**449 passing**, ~340
test functions across 46 files) and effectively encodes the architecture.

The main honest caveats: the data is **sparse at the ZIP×category level**, so the
**service-category baseline remains the strongest method** and **geographic zones
remain provisional, not validated**. There are three estimation layers
(`pricing/`, `models/`, `modeling/`); only `pricing/` is canonical, and the other
two are documented support/legacy layers locked by tests. No production claims
are warranted yet.

## B. What the repo does today

- Ingests and cleans K5 historical transactions into a validated modeling dataset.
- Estimates cost for a (location, service-category) query through a transparent fallback hierarchy.
- Returns support count, baseline vs local estimate, credibility weight, confidence, warnings, and a fallback trace.
- Keeps provider/listing geography as a diagnostic signal that never changes price.
- Accepts external benchmark data only via **manual collection** schemas (no scraping).
- Ships a Streamlit demo (now **K5-only**, synthetic removed) and runnable example/CLI scripts.
- Produces EDA, data-quality, evaluation, and zone-validation reports.

## C. Canonical model path

**`realbooks_cost_model.pricing.resolve_price_for_location`** (in
`pricing/geographic_pricing_resolution.py`), also exposed lazily at the package
root and from `pricing/__init__.py`.

- **Inputs:** `service_category` (str), `zip_code` (str/int), `transactions` (DataFrame with `service_category`, `observed_cost`/`amount`, ZIP, optional `transaction_date`), `geo_reference` (DataFrame: `zip_code`, `latitude`, `longitude`, `zone_id`, county/CBSA/state), optional `baseline_estimator`, optional `provider_geo_support`, optional `min_support_config`.
- **Output:** a dict = `GeographicPricingResolution.model_dump()` plus `fallback_trace` and `provider_geo_support_summary`. Key fields: `selected_geo_level`, `selected_geo_id/label`, `assignment_method`, `support_count`, `baseline_estimate`, `local_estimate`, `final_estimate`, `credibility_weight`, `confidence`, `warnings`, `metadata` (incl. `provider_geo_ignored: true`).
- **Fallback hierarchy:** ZIP → nearest credible ZIP (≤25 mi) → zone → county → CBSA → state → service-category baseline. Default min-support: zip 10, nearest-zip 10, zone 15, county 20, CBSA 25, state 30.
- **Support count** = number of credible same-category transactions at the selected geography. Below threshold ⇒ that tier is rejected (recorded in the trace) and the resolver falls back.
- **Credibility weighting (this layer):** `w = support/(support + min_support)`, then ×`max(0.25, 1/cv)` if cost CV > 1, ×0.75 if data older than 365 days, ×0.75 again beyond 730. Final estimate = `w·local + (1−w)·baseline`.
- **Confidence:** `high` if `w ≥ 0.65` and `support ≥ 25`; `medium` if `w ≥ 0.35`; `low` if `w > 0`; else `none`.
- **Provider geography:** diagnostic only; summarized but `provider_geo_ignored: true`; forbidden pricing columns are actively rejected.
- **Pinned by:** `test_geographic_pricing_resolver.py` (15), `_integration.py` (7), `test_sparse_geography_guardrails.py` (7), `test_provider_geo_does_not_price.py` (3), `test_resolver_edge_cases.py` (4), `test_pricing_credibility.py` (5), `test_pricing_resolution_models.py` (4).

## D. Supporting / legacy / demo layers

- **`models/` (support):** K5 baseline estimator (`K5MVPBaselineEstimator`), `n/(n+25)` credibility, `PredictionResult`. Powers the K5 CLI and the K5-only demo via the grouped estimator. `models/baseline.py` (RandomForest) is **experimental**, fenced, never for quotes.
- **`modeling/` (legacy):** 3-tier seed/external/live blend + `GroupedMedianEstimator` + `n/(n+15)` rule-based credibility. Used by the example demos and the Streamlit app. Documented as non-canonical; retirement gated by ADR 0001.
- **`app/`, `examples/` (demo):** illustrations. The app is now K5-only; the examples show the layered concepts.

## E. Data flow (raw transaction → estimate)

1. Raw K5 workbook/CSV (private, gitignored) → `scripts/prepare_k5_historical_transactions.py` / `pipelines/` → cleaned `data/processed/k5_2023_historical_transactions_cleaned.csv` (1,169 rows, ZIP as string, costs validated, region zone assigned, notes redacted).
2. `data/validators.py` + schemas enforce required fields, nonnegative costs, ZIP normalization, source types.
3. Estimation: either the **canonical resolver** (transactions + geo_reference → support tables → fallback → credibility blend → auditable result) or the **K5 grouped estimator** (category + ZIP/zone/county/state/global fallback → credibility-scored result).
4. `reporting/demo_formatter.py` shapes the result; the app/CLI render estimate + support + fallback + warnings.

## F. Geographic fallback hierarchy

ZIP → nearest credible ZIP (≤ max distance) → zone → county → CBSA → state →
service-category baseline. Each step records an accept/reject decision and reason
in `fallback_trace`. Broader geographies require higher support before their
local median is trusted over the baseline. When geography isn't credible, the
**service-category baseline** is the conservative fallback (credibility weight 0,
confidence low).

## G. Credibility weighting policy

Three engineering-prior formulas, each governing one layer (full detail in
`CREDIBILITY.md`):

| Layer | Formula | Constant | Cite in… |
|-------|---------|----------|----------|
| Canonical resolver | `support/(support+min_support)` × CV & recency penalties | per-level 10–30 | the geographic demo |
| K5 baseline / grouped | `n/(n+25)` | k = 25 | the K5-only demo |
| Legacy grouped score | `n/(n+15)` × penalties | k = 15 | legacy only |

None are statistically learned; all are transparent engineering priors. They are
**layer-specific, not conflicting** — but the differing constants are a
documentation item, not a bug.

## H. Zone status: provisional vs validated

**All zones are provisional.** Two intentional ZIP→zone vocabularies coexist (a
coarse static table and the provisional four-zone Sarasota set), both pinned by
`test_zones.py` (see ADR 0002). The canonical resolver uses `zone_id` from the
supplied geo-reference, not these static maps. To call a zone **validated** you
would need: sufficient per-zone support counts **and** out-of-sample (holdout)
error showing the zone grouping beats the service-category baseline, plus human
review. Current evidence (below) does not meet that bar.

## I. K5 demo recommendation

Use the **K5-only Streamlit app** (`app/demo_streamlit_app.py`), powered by the
**grouped-median estimator** on Aaron's 1,169 transactions. Rationale: it runs
directly on Aaron's data with no extra geo-reference plumbing, is transparent and
explainable, and matches the data's reality (sparse geography). Show: predicted
directional estimate, support count, fallback path, credibility weight,
confidence, and warnings. The canonical resolver is the long-term direction but
needs a ZIP geo-reference with coordinates assembled for the nearest-ZIP tier.

K5 facts (from `reports/`): 1,169 cleaned 2023 Sarasota records; amount median
$138, mean $599, max $15,000, skew 5.17; top categories repairs_maintenance
(533), landscaping (182), utilities (172), contractor_labor (165); most
ZIP×category cells are sparse (n < 25). Best simple split baseline:
`region_category_median`, MAE ≈ 424. **Geography does not yet clearly beat the
service-category baseline** — keep zones provisional.

## J. Test-suite status

**449 passing** on the developer machine (~340 test functions, 46 files; the
gap is parametrization). I could **not** run the suite in my sandbox (the
`.venv` is macOS-built; `scikit-learn`/`pydantic`/`scipy`/`pytest` aren't
installable there with no network), so I verified via `py_compile`, shimmed
end-to-end runs of the resolver and the app's logic, and static cross-checks
against test assertions. **Authoritative runs happen on your machine.**

Coverage is broad: resolver fallback matrix, credibility (all layers), zones,
ZIP normalization, distance/proximity, clustering, geo crosswalks, schemas &
validators, audit, pipelines, provider-geo diagnostics, external-benchmark
schemas, demos. The suite **encodes architectural decisions** (zone
vocabularies, the modeling exports/wrapper, provider-geo-never-prices). Treat it
as the contract.

## K. Main risks

1. **"Green" rests on one machine** — no lockfile/CI yet. Add both so gates are reproducible.
2. **Overclaiming zones/credibility** in a demo. They are provisional / engineering priors.
3. **Data sparsity** — ZIP×category cells are thin; geographic confidence is limited.
4. **Private-data handling** — cleaned K5 lives in gitignored `data/processed/`; keep it out of commits and off-screen except for Aaron's own data.
5. **Three estimation layers** can confuse newcomers; mitigated by canonical declaration + non-canonical labels, but not yet collapsed.

## L. What is already professional

Single declared canonical path; full fallback trace/audit trail; provider-geo
compliance (forbidden pricing columns rejected); string-safe ZIP handling;
manual-only external intake; demo-safe language throughout; documented
credibility policy; large, decision-encoding test suite; clean dependency graph
(no cycles); private data gitignored; no hard-coded machine paths in the audit CLI.

## M. What still needs improvement

CI + lockfile; a canonical home for the 3-tier blend before retiring `modeling/`;
a recorded zone-vocabulary decision (ADR 0002); optional schema-shim cleanup;
a geo-reference-with-coordinates asset if the app ever moves onto the canonical
resolver; README §14/§20 are stale vs. the built state (still mention synthetic
default and an aspirational structure).

## N. Immediate next steps

1. Run `python -m pytest -q`; confirm 449 green after this review's doc/app changes.
2. Add a lockfile + CI job (reproducible gates).
3. Land ADR 0001 (modeling disposition) and ADR 0002 (zone vocabularies) decisions.
4. Refresh README §14/§20 to match the built state and the K5-only app.
5. (Optional) finish schema-shim deprecation; assemble a geo-reference asset if moving the app to the canonical resolver.

## O. Sign-off decisions required

See `decision_register.md`. In brief: (1) keep vs retire `modeling/`; (2) keep
vs converge the two zone vocabularies; (3) estimator for Aaron's K5 demo
(decided: grouped-median); (4) the canonical output contract; (5) shim
deprecation window; (6) whether synthetic data may be used for demos only (it has
already been removed from the app) and must never inflate training/support counts.

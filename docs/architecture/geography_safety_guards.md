# Geography Safety Guards & Lanes (2026-06-09)

> Historical resolver-lane classification. The current serving boundary is
> [`estimator_surface.md`](estimator_surface.md): the Streamlit service uses
> the frozen positive-billing category/subcategory estimator, and every
> geographic production weight is `0.0`. The resolver described below remains
> compatibility/research code rather than the current product estimator.

Additive governance doc. It changes no behavior. It records the separate
geography "lanes" in the repo and which ones may influence canonical pricing, so
experimental / provider / administrative geography is never confused with
canonical pricing geography. Enforced by `tests/test_geo_safety_guards.py`,
`tests/test_zone_registry.py`, and the registry
`src/realbooks_cost_model/geo/zone_registry.py`.

Demo-safe framing: directional estimates, auditable MVP, provisional/experimental
zones, engineering priors. **Administrative crosswalk consistency is not pricing
validation.**

## Geography lanes

| Lane | Modules | Role | May set the canonical price? |
|------|---------|------|------------------------------|
| **Canonical resolver / fallback** | `pricing.geographic_pricing_resolution` (`resolve_price_for_location`), `pricing.geographic_support`, `pricing.credibility`, `pricing.resolution` | Canonical estimation path: ZIP → nearest credible ZIP → zone → county → CBSA → state → service-category baseline | **Yes** — this is the only pricing path |
| **Conservative baseline** | service-category median inside the resolver | The conservative fallback everything is compared against | Yes (as fallback) — but it is **not** a geographic pricing zone |
| **Candidate pricing zones (provisional)** | `geo.zones` (four-zone set, static coarse set) | Provisional grouping hypotheses; a `candidate_feature` input to the resolver's zone tier | Only as a credibility-weighted candidate, **never** as a validated market; gated by zone-validation results |
| **Experimental zone design** | `geo.zone_design` (Candidate C, diagnostic clusters / Candidate D) | Evaluation study only | **No** — experimental; never imported by pricing/demo |
| **Exploratory clustering** | `geo.clustering` | Exploratory/diagnostic ZIP clustering | **No** — diagnostic; cost-feature clusters must never become a pricing zone (leakage) |
| **Administrative / reference geography** | `geo.geo_crosswalks`, `geo.authoritative_sources`, `geo.validated_zones`, `geo.zone_validation` | ZIP/county/CBSA crosswalk consistency checks | **No** — administrative only; `validated_exact`/`validated_with_warning` mean crosswalk consistency, not pricing validation |
| **Provider / listing geography** | `geo.provider_schema`, `geo.entity_resolution`, `geo.location_flags`, `pricing.provider_geo_support` | Market-supply context + data-quality diagnostics | **No** — diagnostic only; forbidden pricing columns are rejected; `vendor_base_zip` is provider HQ, not job location |

## Explicit status of key modules

- `geo/zone_design.py` — **experimental** (Candidate C and diagnostic clusters). Not canonical; not in resolver/demo.
- `geo/clustering.py` — **exploratory/diagnostic**. Acceptable only as diagnostics or a future *train-only* pipeline; cost-derived clusters are a leakage risk if promoted.
- Candidate C (`REVISED_MARKET_ZONE_CANDIDATE`) — **experimental**; leading directional candidate that failed promotion criteria. See `reports/zone_candidate_evaluation_summary.md`.
- Provider geography — **market-supply context only**; never affects price.
- Crosswalk validation — **administrative/reference validation only**, not pricing validation.

## Which modules may produce demo-facing estimates?

Only the canonical resolver path (`pricing.resolve_price_for_location`) and the
K5 grouped-median demo estimator behind the Streamlit app. The
`tests/test_geo_safety_guards.py` import guard asserts that nothing under
`pricing/`, `models/`, `app/`, or `scripts/demo*` imports `geo.zone_design` or
`geo.clustering`. Experimental/diagnostic modules are reached only by report and
evaluation scripts (`scripts/evaluate_zone_candidates.py`,
`scripts/evaluate_category_refinement.py`) and the `analysis`/`tests` layers.

## Non-pricing transaction fields

The canonical schema now includes `candidate_pricing_zone`, `vendor_base_zip`,
`property_address`, `geo_precision`, `geo_source`, etc. These are **not** consumed
by the resolver's support tables (which key only on
`zip/zone_id/city/county/cbsa/state`). `tests/test_geo_safety_guards.py` proves
that adding `candidate_pricing_zone` / `vendor_base_zip` / provider fields does
not change `final_estimate`, `selected_geo_level`, `support_count`,
`credibility_weight`, or `confidence`.

## What this guard task did NOT change

Resolver pricing behavior, fallback order, estimates, demo selection logic,
Candidate C behavior, diagnostic-cluster behavior, and existing zone mappings are
all unchanged. This is additive audit safety only.

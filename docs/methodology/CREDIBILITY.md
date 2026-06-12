# Credibility weighting policy

The repository currently contains three credibility formulas. They are **not**
interchangeable — each governs a different layer and uses a different constant on
purpose. This note documents which is authoritative where, so an estimate's
weight can always be traced back to a single rule. All three are *engineering
priors*, not learned actuarial credibility parameters; none should be described
as statistically validated.

## 1. Geographic resolver (canonical) — `pricing/credibility.py`

`compute_credibility_weight(support_count, min_support, cost_cv, recency_days)`

```
w = support / (support + min_support)        # base weight
if cost_cv > 1:        w *= max(0.25, 1 / cost_cv)   # high-variance penalty
if recency_days > 365: w *= 0.75                      # staleness penalty
if recency_days > 730: w *= 0.75                      # compounding staleness
w = clamp(w, 0.0, 1.0)
```

`min_support` is level-dependent (ZIP 10, nearest-ZIP 10, zone 15, county 20,
CBSA 25, state 30): broader geographies must clear a higher bar before their
local median is trusted over the service-category baseline. The final estimate is
`blend_local_with_baseline(local, baseline, w) = w*local + (1-w)*baseline`.

**This is the weight that appears in a `resolve_price_for_location` result and is
the one to cite in a demo.**

## 2. K5 service-category baseline estimator — `models/credibility.py`

`credibility_weight(n, k=25)` → `n / (n + 25)`

A single fixed prior `k = 25`. Used by the K5 baseline estimator and
`credibility_weighted_estimate(local, prior, n)` = `w*local + (1-w)*prior`.
`classify_support(n)` buckets support as high (≥25), medium (≥10), low (≥3), or
sparse. This governs the *baseline* layer, where geography is not the variable
being weighted, so the level-dependent `min_support` of layer 1 does not apply.

## 3. Legacy grouped-median prototype — `modeling/credibility.py`

`compute_mvp_credibility_score(n, fallback_level, source_mix)`
→ `n/(n+15)  ×  fallback_penalty  ×  source_penalty`

Uses `k = 15` plus multiplicative penalties for coarser fallback levels and for
reliance on external (non-RealBooks) data. **Legacy.** It only governs
`GroupedMedianEstimator` and should not be used by new code. When the legacy
stack is retired (Phase 2 of the refactor plan), this formula retires with it.

## Three-tier blend (seed → external → live)

`modeling/cost_estimator.estimate_blended_cost` implements the kickoff's 3-tier
intelligence: it forms a seed/external prior and then lets live transaction
evidence override it as `n_live` grows, using the `n/(n+k)` weight from layer 2.
This is the mechanism for the "when do we trust live data over seed data"
question raised at the project kickoff.

## Why the constants differ

| Layer | Formula | Constant | Rationale |
|-------|---------|----------|-----------|
| Geographic resolver (canonical) | `support/(support+min_support)` + penalties | per-level (10–30) | broader geography must clear a higher bar; variance/staleness explicitly penalized |
| K5 baseline | `n/(n+25)` | k = 25 | conservative single prior for category-level support |
| Legacy grouped median | `n/(n+15)` × penalties | k = 15 | older prototype; superseded |

If the team wants a single global credibility constant, that is a deliberate
modeling decision and should be made explicitly with holdout-error evidence — not
by silently editing one of these files.

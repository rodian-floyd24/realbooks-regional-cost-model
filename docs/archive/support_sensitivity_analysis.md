# k / Min-Support Sensitivity Analysis

_Status: additive evaluation layer. The canonical resolver's thresholds and
fallback order are untouched. No setting promotes Candidate C or any zone._

## Why this is necessary

Two engineering priors shape every geographic estimate in this repo:

1. **k**, the credibility prior in `w = n / (n + k)` — how many local
   observations it takes before we trust local data over the category baseline.
2. **min-support**, the minimum observation count a geography cell needs before
   it can be selected at all.

Neither is learned from data; both are judgment calls. A conclusion like
"geography helps" (or "doesn't help") is only trustworthy if it survives
reasonable perturbations of those judgment calls. If geography looks useful
only at, say, `k=10, min_support=5` — the most permissive corner — then the
"signal" is an artifact of parameter choice, not market structure.

**The key question: does geography become materially useful only under fragile
parameter settings, or is the conclusion stable?**

## What is swept

- credibility prior k ∈ {10, 25, 50}
- uniform min-support ∈ {5, 10, 25}
- 9 combinations, each evaluated with repeated out-of-sample splits
  (`evaluation/statistical_validation.py`), fixed seed.

### Uniform vs per-level thresholds (explicit scope note)

The sweep applies a **uniform** min-support inside the additive evaluation
framework. The **canonical resolver** keeps separate per-level thresholds
(`pricing/geographic_pricing_resolution.DEFAULT_MIN_SUPPORT_CONFIG`):
`zip=10, nearest_zip=10, zone=15, county=20, cbsa=25, state=30`. Those
defaults are documented in the report and verified unchanged by
`tests/test_support_sensitivity.py`. This analysis informs how sensitive
conclusions are to support assumptions; it does not retune the resolver.

## What is reported per setting

- MAE for the category baseline, geographic fallback, and credibility-weighted
  models; paired improvement with bootstrap 95% CI.
- **Coverage**: percent of evaluated rows resolved at any geography tier.
- **Fallback-level distribution**: share of rows resolved at zip / zone /
  county / cbsa / state / category-baseline.
- **Credibility-label distribution**: high / medium / low / none, using the
  same weight-and-support buckets as the resolver's confidence labels.
- A stability verdict: `STABLE NEGATIVE`, `STABLE POSITIVE`, or
  `FRAGILE / MIXED`, with the exact criterion (bootstrap CI above zero).

## How to read the result

- **Stable negative** — geography never beats the baseline: the conservative
  category baseline stands; zone promotion is unjustified at any setting.
- **Stable positive** — geography always beats the baseline: still *not* a
  promotion; it earns a grouped-validation re-test and human review.
- **Fragile/mixed** — the conclusion flips with parameters: treat any
  geographic lift as noise until more data arrives.

## Running it

```bash
python scripts/evaluate_support_sensitivity.py
# writes reports/support_sensitivity_summary.md + CSVs
```

## Guardrails

- No output of this analysis contains a `canonical_validated` status, and no
  zone or candidate vocabulary is promoted under any setting (tested).
- Provider/listing geography and administrative crosswalk checks remain
  non-pricing diagnostics throughout.

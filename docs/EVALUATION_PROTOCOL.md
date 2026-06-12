# Evaluation Protocol

Baseline-first, out-of-sample, no overclaiming. This protocol governs every
modeling claim in the repo — geographic features, enrichment features, and
weak cost-label sources alike.

## The baseline

The **service-category median** is the reference model. Every candidate must
beat it out of sample to earn anything. On current K5 data it remains the
strongest conservative method — raw geographic fallback is slightly worse,
credibility-weighted geography is flat (CI straddles zero), and the
administrative zone tier is the weakest geographic performer.

## Protocol (implemented in `evaluation/`)

- Repeated random splits: **100 splits, test fraction 0.20, seed 42**,
  stratified by category where feasible; `min_support 5`; credibility prior
  `k = 25` (`w = n/(n+k)`). Constants live in
  `evaluation/statistical_validation.py` and are held fixed for comparability.
- Metrics: **MAE (primary)**, median AE, RMSE, **log-MAE** (right-skewed
  costs), bias, within-tolerance rates; MAPE only on nonzero costs.
- Paired per-row improvement vs the baseline, % of splits improved, and
  **bootstrap 95% CIs** (1,000 resamples) on mean improvement.
- Support counts and credibility diagnostics reported for every segment.
- **Grouped validation** where possible: property-, vendor-, time-, and
  ZIP/county-held-out folds (`evaluation/grouped_validation.py`).
- Leakage-safe residualization: any scope/covariate baseline is fit on the
  training fold only (`evaluation/scope_residualization.py`).
- Enrichment-derived candidate features (flood zone, property type, land
  use, supplier-distance buckets, tract/CBSA) are scored by
  `evaluation/geography_feature_eval.py` on the same harness: (a) category
  baseline, (b) current geography-fallback model, (c) enriched-feature
  candidate when data supports it.

## Promotion bar (unchanged, applies to everything)

A segment/feature/source earns `meets_statistical_criteria_pending_review`
only when **all** hold:

1. ≥ 25 held-out observations;
2. average training support ≥ 25;
3. ≥ 5% MAE improvement vs the service-category baseline;
4. improvement in ≥ 70% of splits where it appears;
5. bootstrap 95% CI strictly above zero.

Even then it is **not validated** — human review (Aaron/Michael/Olga) is
required. Everything else stays `provisional`. The same bar gates
credibility-weight increases for weak cost-label sources (permits,
procurement awards, cost guides): no out-of-sample lift → the source stays
low-weight or context-only.

## No-overclaim rules

- No geography (ZIP, zone, county, CBSA, tract, block group, parcel, flood,
  supplier proximity) may be described as a validated pricing zone without
  clearing the bar above. None currently does.
- Null results are reported plainly (see
  `reports/experimental_candidate_zones_summary.md` — cluster zones: null;
  `reports/scope_residual_geography_summary.md` — scope residual pass: no-op
  on current data).
- If a source or enrichment does not beat the baseline, the report says so —
  no threshold-shopping, no tuned-until-it-passes results.

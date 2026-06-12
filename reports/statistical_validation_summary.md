# Statistical Validation of Geographic Pricing — Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k=25)._

## Executive summary

**Conclusion (Case B): The service-category baseline remains the strongest conservative method out-of-sample. The geographic fallback architecture is still useful because it records support and falls back safely, but the current K5 data does not statistically justify promoting any zone.**

This report measures, out-of-sample, whether adding geographic information
reduces rehab-cost prediction error versus a conservative **service-category
median baseline**, using 100 repeated 80/20
train/test splits on cleaned K5 transactions. The primary metric is **MAE**
(costs are right-skewed, so medians are used for all baselines). All language is
demo-safe: no zone is described as *validated*; the strongest automated status a
segment can earn is *meets_statistical_criteria_pending_review*.

Segments meeting all statistical criteria (still pending human review): None — no segment met all statistical criteria.

## Dataset summary

- Rows used (cleaned, nonnegative cost): **1,169**, across **16** service categories.
- Cost column: `amount`; category column: `service_category`.
- Cost median $138.06, mean $599.49, max $15,000.00 (right-skewed).
- Geography tiers available: zip, zone, county, state.
- Geography tiers absent (skipped, documented): cbsa.
- No private raw transaction fields (notes, vendor, addresses, invoice text) are used or exported.

## Validation design

Repeated out-of-sample validation: **100 splits**, test size
**20%**, seed **42**, stratified by service category when
feasible. Baselines are fit on the **training fold only**; predictions are scored
on the held-out test fold. A single split is never treated as evidence, and
in-sample performance is never treated as validation.

Warnings: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.

## Model definitions

- **global_median** — predict the training global median cost.
- **service_category_median** — predict the training median for the row's service category (global fallback for unseen categories). This is the conservative baseline everything is compared against.
- **geographic_fallback_median** — grouped medians with fallback (service-category + ZIP -> zone -> county -> CBSA -> state -> category -> global), using the most specific tier with at least `min_support`=5 training rows.
- **credibility_weighted_geographic** — same fallback, but blends the local geography median with the category baseline using the engineering prior `w = n / (n + 25)`: `prediction = w*local_median + (1-w)*category_median`.

## Metric definitions

MAE (primary), median absolute error (robust to skew), RMSE (secondary; large
jobs dominate), log MAE (`|log1p(actual) - log1p(pred)|`, multiplicative error),
bias (`mean(pred-actual)`), and percent of predictions within $100 / $250 / 25%
of actual. Paired improvement compares each model's per-row absolute error to the
service-category baseline on the **same** held-out rows.

## Overall results (pooled across splits)

| model_name | mae | median_absolute_error | rmse | mae_improvement_vs_category | pct_rows_improved_vs_category |
| --- | --- | --- | --- | --- | --- |
| global_median | 533.53 | 102.78 | 1,389.03 | -93.44 | 36.48 |
| service_category_median | 440.09 | 74.89 | 1,197.55 | n/a | n/a |
| geographic_fallback_median | 443.78 | 76.47 | 1,212.96 | -3.69 | 38.55 |
| credibility_weighted_geographic | 439.44 | 75.67 | 1,201.15 | 0.65 | 39.64 |

## Paired comparison vs service-category baseline

- **Credibility-weighted geographic**: mean per-row MAE improvement vs baseline $0.65 (median $0.00); 39.6% of rows improved; bootstrap 95% CI [-0.43, 1.85] — inconclusive (95% CI includes zero).
- **Geographic fallback**: mean per-row MAE improvement vs baseline $-3.69 (median $0.00); 38.6% of rows improved; bootstrap 95% CI [-5.48, -1.81] — no improvement — baseline at least as strong (95% CI below zero).
- **Global median**: mean per-row MAE improvement vs baseline $-93.44 (median $-20.00); 36.5% of rows improved; bootstrap 95% CI [-99.34, -87.26] — no improvement — baseline at least as strong (95% CI below zero).

A positive mean improvement means the model beat the baseline on average; the
bootstrap 95% CI must sit **above zero** to call the improvement supported. If it
includes zero, evidence of improvement is **inconclusive**.

## Category-level results (geographic + credibility models)

| service_category | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | avg_support_count | avg_credibility_weight | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contractor_labor | credibility_weighted_geographic | 3300 | 1,382.69 | 0.26 | 50.30 | 45.46 | 0.62 | provisional |
| contractor_labor | geographic_fallback_median | 3300 | 1,407.63 | -1.54 | 49.15 | 45.46 | 0.62 | provisional |
| debris_removal | credibility_weighted_geographic | 200 | 263.42 | 2.15 | 19.50 | 6.45 | 0.20 | provisional |
| debris_removal | geographic_fallback_median | 200 | 234.70 | 12.82 | 19.50 | 6.45 | 0.20 | provisional |
| electrical | credibility_weighted_geographic | 100 | 900.31 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | geographic_fallback_median | 100 | 900.31 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | credibility_weighted_geographic | 100 | 95.79 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | geographic_fallback_median | 100 | 95.79 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | credibility_weighted_geographic | 400 | 871.97 | -0.00 | 3.50 | 18.00 | 0.42 | provisional |
| furnishings | geographic_fallback_median | 400 | 871.97 | 0.00 | 0.00 | 18.00 | 0.42 | provisional |
| hvac | credibility_weighted_geographic | 300 | 748.33 | -0.09 | 2.33 | 7.75 | 0.24 | provisional |
| hvac | geographic_fallback_median | 300 | 751.11 | -0.47 | 0.00 | 7.75 | 0.24 | provisional |
| inspections | credibility_weighted_geographic | 100 | 165.10 | 0.00 | 0.00 | 6.00 | 0.19 | provisional |
| inspections | geographic_fallback_median | 100 | 165.10 | 0.00 | 0.00 | 6.00 | 0.19 | provisional |
| landscaping | credibility_weighted_geographic | 3600 | 54.08 | 0.30 | 13.08 | 94.48 | 0.71 | provisional |
| landscaping | geographic_fallback_median | 3600 | 53.84 | 0.76 | 13.08 | 94.48 | 0.71 | provisional |
| pest_control | credibility_weighted_geographic | 500 | 74.63 | 0.00 | 0.00 | 17.38 | 0.41 | provisional |
| pest_control | geographic_fallback_median | 500 | 74.63 | 0.00 | 0.00 | 17.38 | 0.41 | provisional |
| plumbing | credibility_weighted_geographic | 200 | 423.42 | -2.00 | 43.50 | 7.93 | 0.24 | provisional |
| plumbing | geographic_fallback_median | 200 | 502.96 | -21.16 | 35.50 | 7.93 | 0.24 | provisional |
| pool_service | credibility_weighted_geographic | 200 | 0.00 | n/a | 0.00 | 7.00 | 0.22 | provisional |
| pool_service | geographic_fallback_median | 200 | 0.00 | n/a | 0.00 | 7.00 | 0.22 | provisional |
| repairs_maintenance | credibility_weighted_geographic | 10700 | 381.68 | 0.05 | 48.92 | 152.23 | 0.81 | provisional |
| repairs_maintenance | geographic_fallback_median | 10700 | 382.38 | -0.13 | 48.04 | 152.23 | 0.81 | provisional |
| sealing | credibility_weighted_geographic | 100 | 543.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | geographic_fallback_median | 100 | 543.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| septic | credibility_weighted_geographic | 100 | 2,323.50 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| septic | geographic_fallback_median | 100 | 2,323.50 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| utilities | credibility_weighted_geographic | 3400 | 72.51 | 0.52 | 50.71 | 50.69 | 0.61 | provisional |
| utilities | geographic_fallback_median | 3400 | 72.92 | -0.04 | 48.24 | 50.69 | 0.61 | provisional |

## Fallback-tier results

| selected_tier | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | avg_support_count | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| service_category | credibility_weighted_geographic | 400 | 965.65 | 0.00 | 0.00 | 0.00 | provisional |
| service_category | geographic_fallback_median | 400 | 965.65 | 0.00 | 0.00 | 0.00 | provisional |
| service_category_county | credibility_weighted_geographic | 555 | 837.01 | 0.00 | 2.34 | 48.90 | provisional |
| service_category_county | geographic_fallback_median | 555 | 837.08 | -0.00 | 0.00 | 48.90 | provisional |
| service_category_state | credibility_weighted_geographic | 47 | 38.78 | 0.00 | 0.00 | 13.83 | provisional |
| service_category_state | geographic_fallback_median | 47 | 38.78 | 0.00 | 0.00 | 13.83 | provisional |
| service_category_zip | credibility_weighted_geographic | 22059 | 411.86 | 0.26 | 41.50 | 103.45 | provisional |
| service_category_zip | geographic_fallback_median | 22059 | 415.00 | -0.51 | 40.42 | 103.45 | provisional |
| service_category_zone | credibility_weighted_geographic | 239 | 1,259.71 | -2.75 | 28.45 | 19.06 | provisional |
| service_category_zone | geographic_fallback_median | 239 | 1,392.92 | -13.62 | 27.62 | 19.06 | provisional |

## Support-count analysis

| support_bucket | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | validation_status |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | credibility_weighted_geographic | 400 | 965.65 | 0.00 | 0.00 | provisional |
| 0 | geographic_fallback_median | 400 | 965.65 | 0.00 | 0.00 | provisional |
| 5-9 | credibility_weighted_geographic | 2091 | 407.77 | -1.28 | 36.11 | provisional |
| 5-9 | geographic_fallback_median | 2091 | 443.10 | -10.06 | 32.04 | provisional |
| 10-24 | credibility_weighted_geographic | 1849 | 555.81 | -0.57 | 26.45 | provisional |
| 10-24 | geographic_fallback_median | 1849 | 564.15 | -2.08 | 23.80 | provisional |
| 25-49 | credibility_weighted_geographic | 4796 | 631.04 | 0.93 | 54.92 | provisional |
| 25-49 | geographic_fallback_median | 4796 | 632.22 | 0.75 | 53.25 | provisional |
| 50+ | credibility_weighted_geographic | 14164 | 349.18 | 0.07 | 37.83 | provisional |
| 50+ | geographic_fallback_median | 14164 | 349.63 | -0.06 | 37.55 | provisional |

## Zone / provisional validation status

A geography segment is only marked **meets_statistical_criteria_pending_review** when it has ≥25
held-out observations, average training support ≥25, ≥5%
MAE improvement vs baseline, improvement in ≥70% of splits where it
appears, and a bootstrap 95% CI above zero. Even then it is **not validated** —
human review (criterion 6) is required. Everything else is **provisional**.

Segments meeting the statistical criteria: None — no segment met all statistical criteria.

## Limitations

- Single market (Sarasota County, FL) and a single year (K5 2023); not nationally generalizable.
- Sparse ZIP×category cells limit geographic confidence; medians are stable but thin.
- Credibility `k=25` is an **engineering prior**, not a learned actuarial parameter.
- This is an out-of-sample *prediction-error* check, not a causal cost-driver analysis, and not a production pricing engine.
- No zone is validated by this report; statuses are statistical screening pending human review.

## Recommended next steps

1. Treat the service-category baseline as the primary conservative method unless a segment clearly and repeatedly beats it.
2. Keep all Sarasota zones **provisional**; promote none without human review of the segments flagged above.
3. Re-run as more K5 (and future RealBooks) transactions arrive to see whether geographic lift stabilizes.
4. Consider empirical residual / conformal uncertainty bands once a baseline is settled.

---

_Run command:_ `python scripts/validate_statistical_performance.py --transactions data/processed/k5_2023_historical_transactions_cleaned.csv --splits 100 --test-size 0.2 --random-seed 42 --min-support 5 --k 25`

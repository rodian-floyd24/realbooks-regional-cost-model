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

- Rows used (cleaned, nonnegative cost): **1,202**, across **17** service categories.
- Cost column: `amount`; category column: `service_category`.
- Cost median $134.25, mean $588.12, max $15,000.00 (right-skewed).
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
| global_median | 531.44 | 101.61 | 1,411.51 | -94.20 | 37.07 |
| service_category_median | 437.24 | 74.97 | 1,219.54 | n/a | n/a |
| geographic_fallback_median | 441.13 | 75.87 | 1,235.81 | -3.89 | 38.68 |
| credibility_weighted_geographic | 437.11 | 75.73 | 1,223.39 | 0.13 | 39.67 |

## Paired comparison vs service-category baseline

- **Credibility-weighted geographic**: mean per-row MAE improvement vs baseline $0.13 (median $0.00); 39.7% of rows improved; bootstrap 95% CI [-0.97, 1.16] — inconclusive (95% CI includes zero).
- **Geographic fallback**: mean per-row MAE improvement vs baseline $-3.89 (median $0.00); 38.7% of rows improved; bootstrap 95% CI [-5.85, -2.13] — no improvement — baseline at least as strong (95% CI below zero).
- **Global median**: mean per-row MAE improvement vs baseline $-94.20 (median $-18.40); 37.1% of rows improved; bootstrap 95% CI [-99.67, -88.56] — no improvement — baseline at least as strong (95% CI below zero).

A positive mean improvement means the model beat the baseline on average; the
bootstrap 95% CI must sit **above zero** to call the improvement supported. If it
includes zero, evidence of improvement is **inconclusive**.

## Category-level results (geographic + credibility models)

| service_category | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | avg_support_count | avg_credibility_weight | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contractor_labor | credibility_weighted_geographic | 3300 | 1,415.85 | -0.07 | 51.58 | 44.20 | 0.61 | provisional |
| contractor_labor | geographic_fallback_median | 3300 | 1,442.21 | -1.93 | 50.18 | 44.20 | 0.61 | provisional |
| debris_removal | credibility_weighted_geographic | 200 | 267.30 | 1.90 | 18.00 | 6.50 | 0.21 | provisional |
| debris_removal | geographic_fallback_median | 200 | 241.70 | 11.29 | 18.00 | 6.50 | 0.21 | provisional |
| electrical | credibility_weighted_geographic | 100 | 737.76 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | geographic_fallback_median | 100 | 737.76 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | credibility_weighted_geographic | 100 | 98.23 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | geographic_fallback_median | 100 | 98.23 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | credibility_weighted_geographic | 400 | 906.60 | 0.00 | 3.75 | 18.00 | 0.42 | provisional |
| furnishings | geographic_fallback_median | 400 | 906.60 | 0.00 | 0.00 | 18.00 | 0.42 | provisional |
| hvac | credibility_weighted_geographic | 300 | 563.77 | -0.07 | 1.33 | 7.99 | 0.24 | provisional |
| hvac | geographic_fallback_median | 300 | 565.34 | -0.35 | 0.33 | 7.99 | 0.24 | provisional |
| inspections | credibility_weighted_geographic | 100 | 162.40 | 0.00 | 0.00 | 6.00 | 0.19 | provisional |
| inspections | geographic_fallback_median | 100 | 162.40 | 0.00 | 0.00 | 6.00 | 0.19 | provisional |
| landscaping | credibility_weighted_geographic | 3600 | 61.39 | 0.12 | 11.17 | 94.38 | 0.71 | provisional |
| landscaping | geographic_fallback_median | 3600 | 61.24 | 0.36 | 11.17 | 94.38 | 0.71 | provisional |
| materials | credibility_weighted_geographic | 700 | 160.21 | 1.17 | 43.57 | 17.84 | 0.41 | provisional |
| materials | geographic_fallback_median | 700 | 157.49 | 2.85 | 42.57 | 17.84 | 0.41 | provisional |
| pest_control | credibility_weighted_geographic | 500 | 64.09 | 0.00 | 0.00 | 17.41 | 0.41 | provisional |
| pest_control | geographic_fallback_median | 500 | 64.09 | 0.00 | 0.00 | 17.41 | 0.41 | provisional |
| plumbing | credibility_weighted_geographic | 200 | 421.13 | -2.40 | 42.00 | 7.87 | 0.24 | provisional |
| plumbing | geographic_fallback_median | 200 | 478.40 | -16.33 | 39.50 | 7.87 | 0.24 | provisional |
| pool_service | credibility_weighted_geographic | 200 | 0.00 | n/a | 0.00 | 7.00 | 0.22 | provisional |
| pool_service | geographic_fallback_median | 200 | 0.00 | n/a | 0.00 | 7.00 | 0.22 | provisional |
| repairs_maintenance | credibility_weighted_geographic | 10700 | 389.55 | 0.10 | 49.24 | 153.22 | 0.81 | provisional |
| repairs_maintenance | geographic_fallback_median | 10700 | 389.94 | 0.00 | 48.54 | 153.22 | 0.81 | provisional |
| sealing | credibility_weighted_geographic | 100 | 579.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | geographic_fallback_median | 100 | 579.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| septic | credibility_weighted_geographic | 100 | 2,216.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| septic | geographic_fallback_median | 100 | 2,216.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| utilities | credibility_weighted_geographic | 3400 | 69.47 | 0.54 | 50.12 | 51.03 | 0.62 | provisional |
| utilities | geographic_fallback_median | 3400 | 69.70 | 0.22 | 47.56 | 51.03 | 0.62 | provisional |

## Fallback-tier results

| selected_tier | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | avg_support_count | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| service_category | credibility_weighted_geographic | 400 | 907.75 | 0.00 | 0.00 | 0.00 | provisional |
| service_category | geographic_fallback_median | 400 | 907.75 | 0.00 | 0.00 | 0.00 | provisional |
| service_category_county | credibility_weighted_geographic | 779 | 482.83 | -0.07 | 12.97 | 34.35 | provisional |
| service_category_county | geographic_fallback_median | 779 | 483.40 | -0.19 | 11.94 | 34.35 | provisional |
| service_category_state | credibility_weighted_geographic | 169 | 100.69 | 0.00 | 0.00 | 21.10 | provisional |
| service_category_state | geographic_fallback_median | 169 | 100.69 | 0.00 | 0.00 | 21.10 | provisional |
| service_category_zip | credibility_weighted_geographic | 22419 | 417.51 | 0.14 | 41.71 | 102.56 | provisional |
| service_category_zip | geographic_fallback_median | 22419 | 420.03 | -0.46 | 40.70 | 102.56 | provisional |
| service_category_zone | credibility_weighted_geographic | 233 | 1,605.98 | -2.72 | 29.18 | 20.11 | provisional |
| service_category_zone | geographic_fallback_median | 233 | 1,775.24 | -13.54 | 27.90 | 20.11 | provisional |

## Support-count analysis

| support_bucket | model_name | n_rows | mae | mae_improvement_pct_vs_category | pct_rows_improved | validation_status |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | credibility_weighted_geographic | 400 | 907.75 | 0.00 | 0.00 | provisional |
| 0 | geographic_fallback_median | 400 | 907.75 | 0.00 | 0.00 | provisional |
| 5-9 | credibility_weighted_geographic | 2018 | 449.25 | -1.29 | 36.12 | provisional |
| 5-9 | geographic_fallback_median | 2018 | 484.58 | -9.25 | 32.56 | provisional |
| 10-24 | credibility_weighted_geographic | 2578 | 461.68 | 0.18 | 34.17 | provisional |
| 10-24 | geographic_fallback_median | 2578 | 464.95 | -0.53 | 32.12 | provisional |
| 25-49 | credibility_weighted_geographic | 4744 | 612.53 | 0.75 | 54.34 | provisional |
| 25-49 | geographic_fallback_median | 4744 | 613.40 | 0.61 | 52.74 | provisional |
| 50+ | credibility_weighted_geographic | 14260 | 359.39 | -0.19 | 37.40 | provisional |
| 50+ | geographic_fallback_median | 14260 | 360.27 | -0.43 | 37.14 | provisional |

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

_Run command:_ `python scripts/validate_statistical_performance.py --transactions outputs/canonical_expenses/transactions.csv --splits 100 --test-size 0.2 --random-seed 42 --min-support 5 --k 25`

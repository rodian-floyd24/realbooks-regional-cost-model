# Grouped Out-of-Sample Validation — Summary

_Auditable MVP · directional estimates · provisional zones · engineering prior (k=25) · nothing here is validated or promoted._

## What this answers

Random 80/20 splits leak property/vendor patterns across train and test, so
they overstate accuracy. This report re-tests the same models under
**property-held-out, vendor-held-out, time-held-out, and ZIP-held-out**
conditions (grouped K-fold; entire entities are excluded from training).
The `credibility_weighted_geographic` model is **experimental**; the
`service_category_median` is the conservative production baseline. No
estimator, resolver, zone mapping, or demo behavior was changed, and no
candidate pricing zone was promoted.

## Dataset

- Rows used: **1,169** across **16** categories
  and **33** (category, subcategory) keys.
- Modes run: property_held_out, random_80_20, time_held_out, vendor_held_out, zip_held_out.
- Config: k=25, min_support=5, folds=5, seed=42,
  time train fraction=75%.

Warnings: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.

## Headline by mode

- **property_held_out**: category baseline MAE $440.96; subcategory $416.52; geographic $468.25 — best: subcategory.
- **time_held_out**: category baseline MAE $507.31; subcategory $454.42; geographic $518.92 — best: subcategory.
- **vendor_held_out**: category baseline MAE $1,349.95; subcategory $1,330.82; geographic $1,358.68 — best: subcategory.
- **zip_held_out**: category baseline MAE $451.57; subcategory $432.38; geographic $459.75 — best: subcategory.

## Overall metrics by mode and model

MAE is primary; RMSE secondary; MAPE only where actual >= $1
(`mape_rows_used` shows how many rows qualified).

| mode | model_name | experimental | n_rows | mae | rmse | median_absolute_error | mape_pct_safe | mape_rows_used | mae_improvement_pct_vs_category | pct_rows_improved_vs_category | subcategory_coverage_pct | geo_coverage_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| property_held_out | credibility_weighted_geographic | True | 1169 | 445.72 | 1,208.32 | 79.24 | 190.76 | 1168 | -1.08 | 34.39 | 93.67 | 94.70 |
| property_held_out | geographic_fallback_median | False | 1169 | 468.25 | 1,214.56 | 81.22 | 249.10 | 1168 | -6.19 | 32.76 | 93.67 | 94.70 |
| property_held_out | global_median | False | 1169 | 531.04 | 1,394.95 | 101.51 | 185.50 | 1168 | -20.43 | 36.53 | 93.67 | 94.70 |
| property_held_out | service_category_median | False | 1169 | 440.96 | 1,208.30 | 75.61 | 173.23 | 1168 | n/a | n/a | 93.67 | 94.70 |
| property_held_out | service_subcategory_median | False | 1169 | 416.52 | 1,180.14 | 68.12 | 172.86 | 1168 | 5.54 | 40.21 | 93.67 | 94.70 |
| random_80_20 | credibility_weighted_geographic | True | 4660 | 448.23 | 1,240.90 | 74.84 | 167.54 | 4654 | -0.39 | 38.69 | 97.06 | 98.28 |
| random_80_20 | geographic_fallback_median | False | 4660 | 455.83 | 1,259.99 | 75.91 | 169.23 | 4654 | -2.09 | 37.55 | 97.06 | 98.28 |
| random_80_20 | global_median | False | 4660 | 540.23 | 1,433.90 | 102.36 | 177.95 | 4654 | -20.99 | 36.35 | 97.06 | 98.28 |
| random_80_20 | service_category_median | False | 4660 | 446.49 | 1,230.49 | 74.42 | 169.08 | 4654 | n/a | n/a | 97.06 | 98.28 |
| random_80_20 | service_subcategory_median | False | 4660 | 405.24 | 1,174.94 | 66.85 | 162.47 | 4654 | 9.24 | 41.48 | 97.06 | 98.28 |
| time_held_out | credibility_weighted_geographic | True | 291 | 513.47 | 1,660.93 | 77.07 | 295.06 | 291 | -1.21 | 36.77 | 98.63 | 98.28 |
| time_held_out | geographic_fallback_median | False | 291 | 518.92 | 1,666.17 | 76.03 | 301.73 | 291 | -2.29 | 35.74 | 98.63 | 98.28 |
| time_held_out | global_median | False | 291 | 566.39 | 1,862.92 | 101.62 | 283.50 | 291 | -11.65 | 31.27 | 98.63 | 98.28 |
| time_held_out | service_category_median | False | 291 | 507.31 | 1,651.60 | 72.61 | 279.12 | 291 | n/a | n/a | 98.63 | 98.28 |
| time_held_out | service_subcategory_median | False | 291 | 454.42 | 1,633.20 | 65.00 | 205.97 | 291 | 10.42 | 46.05 | 98.63 | 98.28 |
| vendor_held_out | credibility_weighted_geographic | True | 1169 | 1,352.05 | 2,575.04 | 157.92 | 1,081.92 | 1168 | -0.16 | 30.11 | 81.35 | 77.76 |
| vendor_held_out | geographic_fallback_median | False | 1169 | 1,358.68 | 2,575.98 | 175.00 | 1,081.74 | 1168 | -0.65 | 28.06 | 81.35 | 77.76 |
| vendor_held_out | global_median | False | 1169 | 535.76 | 1,396.25 | 105.50 | 190.40 | 1168 | 60.31 | 53.55 | 81.35 | 77.76 |
| vendor_held_out | service_category_median | False | 1169 | 1,349.95 | 2,575.17 | 170.00 | 1,077.01 | 1168 | n/a | n/a | 81.35 | 77.76 |
| vendor_held_out | service_subcategory_median | False | 1169 | 1,330.82 | 2,561.44 | 175.00 | 1,081.68 | 1168 | 1.42 | 32.42 | 81.35 | 77.76 |
| zip_held_out | credibility_weighted_geographic | True | 1169 | 453.18 | 1,231.47 | 74.62 | 171.20 | 1168 | -0.36 | 40.98 | 92.13 | 93.16 |
| zip_held_out | geographic_fallback_median | False | 1169 | 459.75 | 1,234.05 | 74.41 | 174.19 | 1168 | -1.81 | 40.03 | 92.13 | 93.16 |
| zip_held_out | global_median | False | 1169 | 532.56 | 1,392.35 | 107.76 | 198.91 | 1168 | -17.93 | 35.93 | 92.13 | 93.16 |
| zip_held_out | service_category_median | False | 1169 | 451.57 | 1,229.77 | 75.11 | 170.26 | 1168 | n/a | n/a | 92.13 | 93.16 |
| zip_held_out | service_subcategory_median | False | 1169 | 432.38 | 1,214.75 | 70.57 | 175.52 | 1168 | 4.25 | 39.78 | 92.13 | 93.16 |

## Random-split optimism gap

Positive gap = grouped validation is harder than the random split suggests
(i.e., the random split was optimistic).

| mode | model_name | random_split_mae | grouped_mae | optimism_gap |
| --- | --- | --- | --- | --- |
| property_held_out | global_median | 540.23 | 531.04 | -9.19 |
| property_held_out | service_category_median | 446.49 | 440.96 | -5.53 |
| property_held_out | service_subcategory_median | 405.24 | 416.52 | 11.27 |
| property_held_out | geographic_fallback_median | 455.83 | 468.25 | 12.42 |
| property_held_out | credibility_weighted_geographic | 448.23 | 445.72 | -2.52 |
| time_held_out | global_median | 540.23 | 566.39 | 26.16 |
| time_held_out | service_category_median | 446.49 | 507.31 | 60.82 |
| time_held_out | service_subcategory_median | 405.24 | 454.42 | 49.18 |
| time_held_out | geographic_fallback_median | 455.83 | 518.92 | 63.09 |
| time_held_out | credibility_weighted_geographic | 448.23 | 513.47 | 65.24 |
| vendor_held_out | global_median | 540.23 | 535.76 | -4.47 |
| vendor_held_out | service_category_median | 446.49 | 1,349.95 | 903.46 |
| vendor_held_out | service_subcategory_median | 405.24 | 1,330.82 | 925.57 |
| vendor_held_out | geographic_fallback_median | 455.83 | 1,358.68 | 902.85 |
| vendor_held_out | credibility_weighted_geographic | 448.23 | 1,352.05 | 903.82 |
| zip_held_out | global_median | 540.23 | 532.56 | -7.67 |
| zip_held_out | service_category_median | 446.49 | 451.57 | 5.08 |
| zip_held_out | service_subcategory_median | 405.24 | 432.38 | 27.13 |
| zip_held_out | geographic_fallback_median | 455.83 | 459.75 | 3.92 |
| zip_held_out | credibility_weighted_geographic | 448.23 | 453.18 | 4.95 |

## Taxonomy effect vs geography effect, by category (grouped modes pooled)

| service_category | n_rows | category_mae | subcategory_mae | geographic_mae | subcategory_mae_improvement_pct | geographic_mae_improvement_pct | subcategory_coverage_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| repairs_maintenance | 1709 | 385.31 | 369.18 | 401.04 | 4.19 | -4.08 | 99.53 |
| landscaping | 608 | 1,755.52 | 1,755.52 | 1,755.13 | 0.00 | 0.02 | 100.00 |
| utilities | 583 | 75.93 | 76.38 | 81.05 | -0.60 | -6.75 | 77.36 |
| contractor_labor | 532 | 1,502.06 | 1,378.81 | 1,544.00 | 8.21 | -2.79 | 94.55 |
| pest_control | 85 | 130.79 | 130.79 | 134.19 | 0.00 | -2.60 | 0.00 |
| furnishings | 66 | 1,016.50 | 1,016.50 | 1,016.50 | 0.00 | 0.00 | 33.33 |
| hvac | 43 | 662.53 | 662.53 | 662.47 | 0.00 | 0.01 | 69.77 |
| plumbing | 36 | 490.28 | 603.08 | 567.79 | -23.01 | -15.81 | 66.67 |
| pool_service | 28 | 14.90 | 14.90 | 14.90 | 0.00 | 0.00 | 3.57 |
| debris_removal | 27 | 303.57 | 303.57 | 303.57 | 0.00 | 0.00 | 100.00 |
| inspections | 22 | 151.77 | 153.32 | 151.77 | -1.02 | 0.00 | 59.09 |
| electrical | 17 | 889.42 | 889.42 | 889.42 | 0.00 | 0.00 | 70.59 |
| fees_permits | 14 | 147.43 | 147.43 | 147.43 | 0.00 | 0.00 | 71.43 |
| septic | 12 | 2,254.49 | 2,254.49 | 2,254.49 | 0.00 | 0.00 | 33.33 |
| sealing | 10 | 1,806.58 | 1,806.58 | 1,806.58 | 0.00 | 0.00 | 40.00 |
| fencing | 6 | 214.32 | 214.32 | 214.32 | 0.00 | 0.00 | 0.00 |

## Rows evaluated / dropped

| reason | n_rows |
| --- | --- |
| rows_input | 1169 |
| rows_dropped_missing_cost_or_category | 0 |
| rows_without_subcategory | 31 |
| random_80_20: rows with missing group/date field (kept out of that mode's folds) | 0 |
| property_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| vendor_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| zip_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| time_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| rows_used_for_validation | 1169 |

## Under-supported ZIP x category cells (n < 10)

| zip_code | service_category | n |
| --- | --- | --- |
| 33952 | pest_control | 1 |
| 34224 | hvac | 1 |
| 34224 | pest_control | 1 |
| 34224 | plumbing | 1 |
| 34232 | inspections | 1 |
| 34243 | electrical | 1 |
| 34275 | pest_control | 1 |
| 33952 | hvac | 2 |
| 34223 | contractor_labor | 2 |
| 34223 | pest_control | 2 |
| 34232 | fees_permits | 2 |
| 34232 | pest_control | 2 |
| 34232 | utilities | 2 |
| 34243 | fencing | 2 |
| 34275 | plumbing | 2 |
| 34293 | fees_permits | 2 |
| 34224 | inspections | 3 |
| 34243 | landscaping | 3 |
| 34293 | debris_removal | 3 |
| 34293 | inspections | 3 |
| 34293 | sealing | 3 |
| 34224 | contractor_labor | 4 |
| 34293 | electrical | 4 |
| 34293 | septic | 4 |
| 34243 | debris_removal | 6 |
| 34223 | utilities | 7 |
| 34232 | contractor_labor | 7 |
| 34275 | pool_service | 9 |
| 34293 | plumbing | 9 |

## Guardrails

- Candidate C and all candidate pricing zones remain **experimental / non-canonical**.
- Resolver fallback order, demo selection logic, and provider/listing geography handling are untouched.
- Administrative crosswalk consistency is **not** pricing validation.

---

_Run command:_ `python scripts/evaluate_grouped_validation.py --transactions data/processed/k5_2023_historical_transactions_cleaned.csv --folds 5 --k 25 --min-support 5 --random-seed 42`

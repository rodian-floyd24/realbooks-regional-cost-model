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

- Rows used: **1,202** across **17** categories
  and **33** (category, subcategory) keys.
- Modes run: property_held_out, random_80_20, time_held_out, vendor_held_out, zip_held_out.
- Config: k=25, min_support=5, folds=5, seed=42,
  time train fraction=75%.

Warnings: 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.

## Headline by mode

- **property_held_out**: category baseline MAE $431.88; subcategory $404.29; geographic $460.19 — best: subcategory.
- **time_held_out**: category baseline MAE $498.32; subcategory $443.11; geographic $509.40 — best: subcategory.
- **vendor_held_out**: category baseline MAE $469.28; subcategory $460.40; geographic $476.34 — best: subcategory.
- **zip_held_out**: category baseline MAE $443.56; subcategory $424.89; geographic $451.55 — best: subcategory.

## Overall metrics by mode and model

MAE is primary; RMSE secondary; MAPE only where actual >= $1
(`mape_rows_used` shows how many rows qualified).

| mode | model_name | experimental | n_rows | mae | rmse | median_absolute_error | mape_pct_safe | mape_rows_used | mae_improvement_pct_vs_category | pct_rows_improved_vs_category | subcategory_coverage_pct | geo_coverage_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| property_held_out | credibility_weighted_geographic | True | 1202 | 436.57 | 1,192.26 | 78.56 | 190.55 | 1201 | -1.09 | 34.44 | 91.10 | 94.84 |
| property_held_out | geographic_fallback_median | False | 1202 | 460.19 | 1,199.40 | 80.47 | 247.14 | 1201 | -6.56 | 32.61 | 91.10 | 94.84 |
| property_held_out | global_median | False | 1202 | 520.70 | 1,376.60 | 100.26 | 186.62 | 1201 | -20.57 | 36.77 | 91.10 | 94.84 |
| property_held_out | service_category_median | False | 1202 | 431.88 | 1,191.92 | 75.60 | 174.09 | 1201 | n/a | n/a | 91.10 | 94.84 |
| property_held_out | service_subcategory_median | False | 1202 | 404.29 | 1,156.05 | 68.92 | 172.33 | 1201 | 6.39 | 38.52 | 91.10 | 94.84 |
| random_80_20 | credibility_weighted_geographic | True | 4800 | 423.82 | 1,168.70 | 75.14 | 168.64 | 4797 | -0.03 | 39.69 | 94.56 | 98.33 |
| random_80_20 | geographic_fallback_median | False | 4800 | 428.35 | 1,184.73 | 75.83 | 166.45 | 4797 | -1.10 | 38.75 | 94.56 | 98.33 |
| random_80_20 | global_median | False | 4800 | 508.35 | 1,354.28 | 101.81 | 183.21 | 4797 | -19.98 | 37.88 | 94.56 | 98.33 |
| random_80_20 | service_category_median | False | 4800 | 423.71 | 1,164.35 | 75.70 | 172.45 | 4797 | n/a | n/a | 94.56 | 98.33 |
| random_80_20 | service_subcategory_median | False | 4800 | 384.42 | 1,118.73 | 67.21 | 165.44 | 4797 | 9.27 | 39.81 | 94.56 | 98.33 |
| time_held_out | credibility_weighted_geographic | True | 300 | 504.14 | 1,637.78 | 76.77 | 290.10 | 300 | -1.17 | 38.33 | 97.67 | 98.33 |
| time_held_out | geographic_fallback_median | False | 300 | 509.40 | 1,642.94 | 74.44 | 296.30 | 300 | -2.22 | 37.67 | 97.67 | 98.33 |
| time_held_out | global_median | False | 300 | 555.25 | 1,837.31 | 98.43 | 273.32 | 300 | -11.42 | 31.00 | 97.67 | 98.33 |
| time_held_out | service_category_median | False | 300 | 498.32 | 1,628.49 | 72.56 | 276.48 | 300 | n/a | n/a | 97.67 | 98.33 |
| time_held_out | service_subcategory_median | False | 300 | 443.11 | 1,608.86 | 67.51 | 207.84 | 300 | 11.08 | 46.67 | 97.67 | 98.33 |
| vendor_held_out | credibility_weighted_geographic | True | 1202 | 465.45 | 1,212.86 | 106.44 | 198.86 | 1201 | 0.81 | 32.11 | 78.45 | 78.04 |
| vendor_held_out | geographic_fallback_median | False | 1202 | 476.34 | 1,221.14 | 114.25 | 202.81 | 1201 | -1.50 | 30.20 | 78.45 | 78.04 |
| vendor_held_out | global_median | False | 1202 | 524.31 | 1,377.52 | 101.36 | 189.58 | 1201 | -11.73 | 55.07 | 78.45 | 78.04 |
| vendor_held_out | service_category_median | False | 1202 | 469.28 | 1,219.73 | 98.64 | 194.46 | 1201 | n/a | n/a | 78.45 | 78.04 |
| vendor_held_out | service_subcategory_median | False | 1202 | 460.40 | 1,214.58 | 85.42 | 199.12 | 1201 | 1.89 | 29.95 | 78.45 | 78.04 |
| zip_held_out | credibility_weighted_geographic | True | 1202 | 445.14 | 1,215.28 | 75.58 | 171.99 | 1201 | -0.36 | 40.93 | 89.60 | 93.34 |
| zip_held_out | geographic_fallback_median | False | 1202 | 451.55 | 1,217.84 | 75.41 | 174.90 | 1201 | -1.80 | 39.93 | 89.60 | 93.34 |
| zip_held_out | global_median | False | 1202 | 521.99 | 1,374.54 | 105.99 | 197.03 | 1201 | -17.68 | 36.27 | 89.60 | 93.34 |
| zip_held_out | service_category_median | False | 1202 | 443.56 | 1,213.60 | 75.64 | 171.09 | 1201 | n/a | n/a | 89.60 | 93.34 |
| zip_held_out | service_subcategory_median | False | 1202 | 424.89 | 1,198.80 | 70.91 | 176.21 | 1201 | 4.21 | 38.69 | 89.60 | 93.34 |

## Random-split optimism gap

Positive gap = grouped validation is harder than the random split suggests
(i.e., the random split was optimistic).

| mode | model_name | random_split_mae | grouped_mae | optimism_gap |
| --- | --- | --- | --- | --- |
| property_held_out | global_median | 508.35 | 520.70 | 12.35 |
| property_held_out | service_category_median | 423.71 | 431.88 | 8.17 |
| property_held_out | service_subcategory_median | 384.42 | 404.29 | 19.87 |
| property_held_out | geographic_fallback_median | 428.35 | 460.19 | 31.84 |
| property_held_out | credibility_weighted_geographic | 423.82 | 436.57 | 12.75 |
| time_held_out | global_median | 508.35 | 555.25 | 46.90 |
| time_held_out | service_category_median | 423.71 | 498.32 | 74.61 |
| time_held_out | service_subcategory_median | 384.42 | 443.11 | 58.69 |
| time_held_out | geographic_fallback_median | 428.35 | 509.40 | 81.05 |
| time_held_out | credibility_weighted_geographic | 423.82 | 504.14 | 80.32 |
| vendor_held_out | global_median | 508.35 | 524.31 | 15.96 |
| vendor_held_out | service_category_median | 423.71 | 469.28 | 45.57 |
| vendor_held_out | service_subcategory_median | 384.42 | 460.40 | 75.98 |
| vendor_held_out | geographic_fallback_median | 428.35 | 476.34 | 47.99 |
| vendor_held_out | credibility_weighted_geographic | 423.82 | 465.45 | 41.64 |
| zip_held_out | global_median | 508.35 | 521.99 | 13.64 |
| zip_held_out | service_category_median | 423.71 | 443.56 | 19.85 |
| zip_held_out | service_subcategory_median | 384.42 | 424.89 | 40.47 |
| zip_held_out | geographic_fallback_median | 428.35 | 451.55 | 23.20 |
| zip_held_out | credibility_weighted_geographic | 423.82 | 445.14 | 21.32 |

## Taxonomy effect vs geography effect, by category (grouped modes pooled)

| service_category | n_rows | category_mae | subcategory_mae | geographic_mae | subcategory_mae_improvement_pct | geographic_mae_improvement_pct | subcategory_coverage_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| repairs_maintenance | 1714 | 385.01 | 369.13 | 400.58 | 4.12 | -4.05 | 98.83 |
| landscaping | 608 | 72.74 | 72.74 | 71.98 | 0.00 | 1.05 | 100.00 |
| utilities | 584 | 76.16 | 75.13 | 81.28 | 1.34 | -6.73 | 77.40 |
| contractor_labor | 532 | 1,497.33 | 1,391.31 | 1,541.76 | 7.08 | -2.97 | 94.55 |
| materials | 102 | 156.87 | 156.87 | 158.07 | 0.00 | -0.77 | 0.00 |
| pest_control | 85 | 151.20 | 151.20 | 154.60 | 0.00 | -2.25 | 0.00 |
| furnishings | 66 | 1,044.09 | 1,044.09 | 1,044.09 | 0.00 | 0.00 | 33.33 |
| hvac | 43 | 662.35 | 662.35 | 662.94 | 0.00 | -0.09 | 69.77 |
| plumbing | 36 | 516.67 | 553.24 | 576.24 | -7.08 | -11.53 | 66.67 |
| pool_service | 28 | 13.17 | 13.17 | 13.17 | 0.00 | 0.00 | 3.57 |
| debris_removal | 27 | 314.41 | 314.41 | 314.41 | 0.00 | 0.00 | 100.00 |
| inspections | 22 | 182.59 | 185.59 | 182.59 | -1.64 | 0.00 | 77.27 |
| electrical | 17 | 890.80 | 890.80 | 890.80 | 0.00 | 0.00 | 70.59 |
| fees_permits | 14 | 147.43 | 147.43 | 147.43 | 0.00 | 0.00 | 71.43 |
| septic | 12 | 2,243.53 | 2,243.53 | 2,243.53 | 0.00 | 0.00 | 33.33 |
| sealing | 10 | 1,752.09 | 1,752.09 | 1,752.09 | 0.00 | 0.00 | 40.00 |
| fencing | 6 | 214.32 | 214.32 | 214.32 | 0.00 | 0.00 | 0.00 |

## Rows evaluated / dropped

| reason | n_rows |
| --- | --- |
| rows_input | 1202 |
| rows_dropped_missing_cost_or_category | 0 |
| rows_without_subcategory | 64 |
| random_80_20: rows with missing group/date field (kept out of that mode's folds) | 0 |
| property_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| vendor_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| zip_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| time_held_out: rows with missing group/date field (kept out of that mode's folds) | 0 |
| rows_used_for_validation | 1202 |

## Under-supported ZIP x category cells (n < 10)

| zip_code | service_category | n |
| --- | --- | --- |
| 33952 | pest_control | 1 |
| 34224 | hvac | 1 |
| 34224 | pest_control | 1 |
| 34224 | plumbing | 1 |
| 34232 | inspections | 1 |
| 34243 | electrical | 1 |
| 34275 | materials | 1 |
| 34275 | pest_control | 1 |
| 33952 | hvac | 2 |
| 34223 | contractor_labor | 2 |
| 34223 | pest_control | 2 |
| 34232 | fees_permits | 2 |
| 34232 | pest_control | 2 |
| 34232 | utilities | 2 |
| 34243 | fencing | 2 |
| 34243 | materials | 2 |
| 34275 | plumbing | 2 |
| 34293 | fees_permits | 2 |
| 34224 | inspections | 3 |
| 34243 | landscaping | 3 |
| 34293 | debris_removal | 3 |
| 34293 | inspections | 3 |
| 34293 | sealing | 3 |
| 34224 | contractor_labor | 4 |
| 34232 | materials | 4 |
| 34293 | electrical | 4 |
| 34293 | septic | 4 |
| 33952 | materials | 5 |
| 34293 | materials | 5 |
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

_Run command:_ `python scripts/evaluate_grouped_validation.py --transactions outputs/canonical_expenses/transactions.csv --folds 5 --k 25 --min-support 5 --random-seed 42`

# Category Refinement — Out-of-Sample Evaluation Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k=25) · nothing here is validated._

## Executive summary

**Conclusion (Case B): Refined categories improve out-of-sample prediction and a zone candidate looks marginally better under refined categories, but still fails the promotion criteria. Keep tracking Candidate C (the designated leading experimental vocabulary) and re-run as more data arrives. ADR 0002 remains Option A.**

This study tests whether a support-aware **refined service category** (built only
from `service_category` x `sub_category`, known before cost is observed) reduces
out-of-sample MAE versus the original service-category median baseline, using
100 repeated 80/20
splits (seed 42). No estimator, resolver, zone mapping, or demo was changed.
Candidate C remains **experimental and non-canonical**.

## Key questions

1. **Which broad categories are internally heterogeneous?** repairs_maintenance, landscaping, contractor_labor
2. **Does `sub_category` improve prediction?** Refined (sub-category-based) MAE $408.61 vs original $440.09 (7.15% improvement); bootstrap 95% CI [27.74, 35.10] — supported (CI above zero).
3. **Do refined categories reduce out-of-sample MAE?** Yes, and it is statistically supported.
4. **Which refined categories have enough support (>= 25)?** repairs_general_materials, landscaping, labor_general_contractor, utilities_electric, utilities, repairs_other, labor_handyman, pest_control
5. **Which refined categories are too sparse?** repairs_maintenance, furnishings, hvac, contractor_labor, plumbing, pool_service, debris_removal, inspections, electrical, fees_permits, septic, sealing
6. **Does Candidate C perform better after refinement?** Best refined-category zone candidate: B_static_coarse (0.58% vs refined baseline); still no candidate meets promotion criteria.
7. **Does geography become more useful after controlling for refined category?** Geography looks somewhat more useful after controlling for refined category, but remains within noise.
8. **Is convergence still unjustified / reopen ADR 0002?** Refined categories improve out-of-sample prediction and a zone candidate looks marginally better under refined categories, but still fails the promotion criteria. Keep tracking Candidate C (the designated leading experimental vocabulary) and re-run as more data arrives. ADR 0002 remains Option A.

## Category heterogeneity (broad categories)

| service_category | n | median_amount | cv | iqr | n_subcategories | heterogeneity_flag |
| --- | --- | --- | --- | --- | --- | --- |
| repairs_maintenance | 533 | 102.44 | 2.27 | 319.83 | 5 | high |
| landscaping | 182 | 120.00 | 2.93 | 30.00 | 1 | high |
| utilities | 172 | 114.23 | 0.73 | 108.00 | 5 | moderate_or_low |
| contractor_labor | 165 | 1,425.00 | 1.17 | 1,623.60 | 9 | high |

## Overall results (refined vs original baseline)

| model_name | mae | median_absolute_error | rmse | mae_improvement_vs_original | pct_rows_improved_vs_original |
| --- | --- | --- | --- | --- | --- |
| global_median | 533.53 | 102.78 | 1,389.03 | -93.44 | 36.48 |
| original_service_category_median | 440.09 | 74.89 | 1,197.55 | n/a | n/a |
| refined_service_category_median | 408.61 | 67.54 | 1,165.92 | 31.48 | 40.69 |

Paired refined-vs-original: mean per-row MAE improvement $31.48
(median $0.00); 40.7% of rows improved;
bootstrap 95% CI [27.74, 35.10].

## By original category (where refinement helps)

| service_category | n_rows | original_mae | refined_mae | mae_improvement_pct | pct_rows_improved | n_refined_labels |
| --- | --- | --- | --- | --- | --- | --- |
| repairs_maintenance | 10700 | 381.89 | 347.93 | 8.89 | 53.42 | 3 |
| landscaping | 3600 | 54.25 | 54.25 | 0.00 | 0.00 | 1 |
| utilities | 3400 | 72.89 | 68.68 | 5.77 | 56.32 | 2 |
| contractor_labor | 3300 | 1,386.30 | 1,278.45 | 7.78 | 56.06 | 3 |
| pest_control | 500 | 74.63 | 74.63 | 0.00 | 0.00 | 1 |
| furnishings | 400 | 871.97 | 871.97 | 0.00 | 0.00 | 1 |
| hvac | 300 | 747.62 | 747.62 | 0.00 | 0.00 | 1 |
| pool_service | 200 | 0.00 | 0.00 | n/a | 0.00 | 1 |
| plumbing | 200 | 415.13 | 415.13 | 0.00 | 0.00 | 1 |
| debris_removal | 200 | 269.21 | 269.21 | 0.00 | 0.00 | 1 |
| electrical | 100 | 900.31 | 900.31 | 0.00 | 0.00 | 1 |
| inspections | 100 | 165.10 | 165.10 | 0.00 | 0.00 | 1 |
| fees_permits | 100 | 95.79 | 95.79 | 0.00 | 0.00 | 1 |
| sealing | 100 | 543.00 | 543.00 | 0.00 | 0.00 | 1 |
| septic | 100 | 2,323.50 | 2,323.50 | 0.00 | 0.00 | 1 |

## Refined-label support

| refined_service_category | dataset_support | support_flag |
| --- | --- | --- |
| repairs_general_materials | 478 | adequate |
| landscaping | 182 | adequate |
| labor_general_contractor | 122 | adequate |
| utilities_electric | 103 | adequate |
| utilities | 69 | adequate |
| repairs_other | 33 | adequate |
| labor_handyman | 30 | adequate |
| pest_control | 27 | adequate |
| repairs_maintenance | 22 | sparse |
| furnishings | 22 | sparse |
| hvac | 13 | sparse |
| contractor_labor | 13 | sparse |
| plumbing | 12 | sparse |
| pool_service | 9 | sparse |
| debris_removal | 9 | sparse |
| inspections | 7 | sparse |
| electrical | 5 | sparse |
| fees_permits | 4 | sparse |
| septic | 4 | sparse |
| sealing | 3 | sparse |

## Limitations

- Single market (Sarasota/Manatee/Charlotte), single year (K5 2023), 7 ZIPs; sparse cells limit power.
- The only usable structuring signal is `sub_category`; `cost_unit`/`property_type` are constant, `project_id` null, `notes` redacted — real job-scope variables must be **collected** (see `job_scope_feature_dictionary.md`).
- Amount-derived buckets are diagnostic only (never predictive) to avoid target leakage.
- `k=25` is an engineering prior; this measures prediction error only and promotes no category or zone.

## Next data-collection priorities

1. Capture genuine job-scope fields (scope size, labor/materials split, emergency flag) — currently unavailable.
2. Raise transaction counts in underrepresented ZIPs (see `zip_support_gap_analysis.md`).
3. Re-run this study and the zone-candidate study as the dataset becomes more granular.

---

_Run command:_ `python scripts/evaluate_category_refinement.py --splits 100 --test-size 0.2 --random-seed 42 --k 25`

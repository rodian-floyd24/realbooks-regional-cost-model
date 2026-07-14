# Governed All-Data Cost Estimator — 2026-07-14

## Outcome

All current data is used in its valid statistical role, not forced into one
incoherent training matrix. The selected K5 billing-event estimator is a
hierarchical median (`service_category → sub_category`; seen training cells
only, with sparse support exposed); it beats the category median on every
accepted hard split and averages
**6.45% lower MAE**.
The ADR-0011 purchase-channel candidate improved the future split but failed
the vendor holdout, so it remains a traceable, rejected candidate and does not
change served points.

The separate 1,375-row project/task lane keeps the category median: Ridge and
LightGBM both lose on project-, vendor-, and future-held-out tests. Selecting
the simpler model is the machine-learning result, not a failure to run ML.

Both lanes now return asymmetric **90% split-conformal planning ranges**.
The tail allocation is selected on calibration rows only; category-conditional
widths require at least 50 calibration rows and
otherwise pool to global. No estimate is labeled high confidence because the
K5 book remains one market/mostly one year and the legacy task lane lacks a
canonical crosswalk to K5.

## Hard-split point accuracy

| lane | mode | model_name | n | mae | log_mae | signed_bias |
| --- | --- | --- | --- | --- | --- | --- |
| line_item | property_held_out | hierarchical_subcategory_channel_median | 1202 | 396.595 | 0.853 | -178.309 |
| line_item | property_held_out | hierarchical_subcategory_median | 1202 | 404.291 | 0.865 | -207.506 |
| line_item | property_held_out | category_median | 1202 | 431.875 | 0.929 | -257.301 |
| line_item | property_held_out | lightgbm_quantile_log_with_oews_zhvi | 1202 | 437.560 | 0.957 | n/a |
| line_item | property_held_out | elastic_net_log | 1202 | 445.621 | 0.963 | -330.060 |
| line_item | spatial_metro_held_out | lightgbm_quantile_log_with_oews_zhvi | 1202 | 522.942 | 1.214 | n/a |
| line_item | spatial_metro_held_out | elastic_net_log | 1202 | 571.786 | 1.310 | -257.921 |
| line_item | time_held_out | hierarchical_subcategory_channel_median | 300 | 369.218 | 0.828 | -182.411 |
| line_item | time_held_out | hierarchical_subcategory_median | 300 | 443.110 | 0.879 | -277.000 |
| line_item | time_held_out | category_median | 300 | 498.317 | 0.982 | -286.408 |
| line_item | time_held_out | elastic_net_log | 300 | 500.780 | 1.012 | -361.246 |
| line_item | time_held_out | lightgbm_quantile_log_with_oews_zhvi | 300 | 516.034 | 1.065 | n/a |
| line_item | vendor_held_out | hierarchical_subcategory_median | 1202 | 460.402 | 1.009 | -248.324 |
| line_item | vendor_held_out | category_median | 1202 | 469.279 | 1.051 | -284.189 |
| line_item | vendor_held_out | elastic_net_log | 1202 | 475.618 | 1.086 | -317.556 |
| line_item | vendor_held_out | hierarchical_subcategory_channel_median | 1202 | 478.561 | 1.015 | -225.817 |
| line_item | vendor_held_out | lightgbm_quantile_log_with_oews_zhvi | 1202 | 489.717 | 1.127 | n/a |
| project_task | project_held_out | category_median | 1375 | 2,695.770 | 0.688 | -1,274.217 |
| project_task | project_held_out | lightgbm_l1_log | 1375 | 2,734.640 | 0.700 | -1,264.492 |
| project_task | project_held_out | hierarchical_subcategory_median | 1375 | 2,745.741 | 0.704 | -1,274.142 |
| project_task | project_held_out | ridge_log | 1375 | 2,787.393 | 0.721 | -1,670.886 |
| project_task | time_held_out | category_median | 344 | 2,787.066 | 0.657 | -1,558.065 |
| project_task | time_held_out | hierarchical_subcategory_median | 344 | 2,810.502 | 0.661 | -1,539.225 |
| project_task | time_held_out | lightgbm_l1_log | 344 | 2,834.627 | 0.673 | -1,458.243 |
| project_task | time_held_out | ridge_log | 344 | 2,880.208 | 0.687 | -1,980.046 |
| project_task | vendor_held_out | category_median | 1375 | 2,702.290 | 0.690 | -1,280.557 |
| project_task | vendor_held_out | lightgbm_l1_log | 1375 | 2,724.457 | 0.696 | -1,278.117 |
| project_task | vendor_held_out | hierarchical_subcategory_median | 1375 | 2,753.745 | 0.707 | -1,264.703 |
| project_task | vendor_held_out | ridge_log | 1375 | 2,782.694 | 0.720 | -1,657.976 |

Line-item promotion diagnostic:

```json
{
  "candidate": "hierarchical_subcategory_median",
  "hard_split_average_mae_improvement_pct": 6.452501336456535,
  "hard_splits_improved": 3,
  "hard_splits_total": 3,
  "clears_5pct_average_bar": true
}
```

## Interval backtests

| lane | mode | n | coverage | mean_width | median_width |
| --- | --- | --- | --- | --- | --- |
| line_item | property_held_out | 1202 | 0.925 | 2,442.458 | 731.142 |
| line_item | time_held_out | 239 | 0.941 | 1,312.304 | 488.005 |
| line_item | vendor_held_out | 1202 | 0.926 | 3,135.114 | 907.920 |
| project_task | project_held_out | 1375 | 0.897 | 6,327.601 | 5,200.360 |
| project_task | time_held_out | 273 | 0.934 | 6,866.604 | 5,800.919 |
| project_task | vendor_held_out | 1375 | 0.892 | 6,978.313 | 5,381.220 |

Nominal coverage is 0.90. Confidence is based on the worst eligible category
coverage across hard splits (cells with n≥20), support,
and provenance—not on the model's self-assessed certainty.

## Estimate preview — K5 billing events

| service_category | sub_category | purchase_channel | point_estimate | interval_low | interval_high | support_count | confidence | manual_review_recommended |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contractor_labor | closet_install | not_used_by_selected_model | 6,000.000 | 181.278 | 20,985.052 | 1 | low | True |
| contractor_labor | electrical | not_used_by_selected_model | 2,485.500 | 75.095 | 8,693.058 | 1 | low | True |
| contractor_labor | general_contractor | not_used_by_selected_model | 1,594.375 | 48.171 | 5,576.341 | 106 | medium | False |
| contractor_labor | handyman | not_used_by_selected_model | 427.140 | 12.905 | 1,493.926 | 23 | low | True |
| contractor_labor | hvac | not_used_by_selected_model | 190.000 | 5.740 | 664.527 | 1 | low | True |
| contractor_labor | landscaping | not_used_by_selected_model | 4,415.300 | 133.400 | 15,442.550 | 2 | low | True |
| contractor_labor | painting | not_used_by_selected_model | 1,500.000 | 45.320 | 5,246.263 | 2 | low | True |
| contractor_labor | property_management | not_used_by_selected_model | 2,990.770 | 90.360 | 10,460.244 | 1 | low | True |
| contractor_labor | roofing | not_used_by_selected_model | 2,900.000 | 87.618 | 10,142.775 | 3 | low | True |
| debris_removal | dumpster | not_used_by_selected_model | 293.250 | 8.860 | 1,025.644 | 9 | low | True |
| electrical | service | not_used_by_selected_model | 1,092.650 | 33.012 | 3,821.553 | 3 | low | True |
| fees_permits | city_permit | not_used_by_selected_model | 176.750 | 5.340 | 618.185 | 2 | low | True |
| fencing |  | not_used_by_selected_model | 310.680 | 9.387 | 1,086.606 | 2 | low | True |
| furnishings | home_goods | not_used_by_selected_model | 1,026.650 | 31.018 | 3,590.717 | 22 | low | True |
| hvac | service | not_used_by_selected_model | 290.000 | 8.762 | 1,014.278 | 9 | low | True |
| inspections | cost_segregation | not_used_by_selected_model | 375.250 | 11.337 | 1,312.440 | 4 | low | True |
| inspections | home_inspection | not_used_by_selected_model | 380.000 | 11.481 | 1,329.053 | 1 | low | True |
| inspections | septic_inspection | not_used_by_selected_model | 500.000 | 15.107 | 1,748.754 | 1 | low | True |
| landscaping | lawn_service | not_used_by_selected_model | 120.000 | 40.000 | 140.000 | 120 | medium | False |
| materials |  | not_used_by_selected_model | 91.855 | 2.775 | 321.264 | 32 | medium | False |

Full table: `outputs/reports/governed_line_item_estimates.csv`.

## Estimate preview — project tasks

| item_category | point_estimate | interval_low | interval_high | support_count | confidence | manual_review_recommended |
| --- | --- | --- | --- | --- | --- | --- |
| drywall_install | 2,477.630 | 97.100 | 4,954.400 | 231 | medium | False |
| flooring_install | 2,260.690 | 238.700 | 5,018.330 | 197 | medium | False |
| hvac_replacement | 5,541.515 | 393.910 | 9,025.950 | 224 | medium | False |
| painting | 2,845.650 | 111.523 | 5,690.312 | 219 | medium | False |
| plumbing_repair | 2,741.460 | 127.470 | 8,543.390 | 231 | medium | False |

Full table: `outputs/reports/governed_project_task_estimates.csv`.

## Data-role inventory

| dataset | rows | governed_role | model_use | guardrail |
| --- | --- | --- | --- | --- |
| outputs/canonical_expenses/transactions.csv | 1202 | ground_truth_label | line point-fit or interval calibration | positive realized RealBooks costs only |
| outputs/canonical_expenses/receipt_lines.csv | 88 | reconciliation_evidence | 77 eligible lines reconciled; 33 novel rows already promoted into canonical labels | never append again; duplicates/aggregates withheld |
| data/processed/k5_2023_with_purchase_channel.csv | 1169 | estimate_time_feature | purchase_channel candidate evaluated and rejected on vendor holdout | 761 vendor-backfilled rows remain distinguishable; zero selected-point influence |
| data/processed/modeling_dataset.csv | 1400 | separate_project_task_labels | 1375 positive costs fit/calibrate a separate estimator; 25 nonpositive rows withheld | never merge with K5 billing-event target |
| data/raw/aaron_transactions_original.csv | 1400 | split_key_source | project/vendor/time holdout keys only | vendor identity is not a prediction feature |
| data/processed/job_level_modeling_table.csv | 478 | derived_job_or_recurring_target | 146 project episodes and 332 recurring streams served separately | heuristic 14-day episodes are not added to line-item labels |
| outputs/canonical_expenses/external_benchmarks.csv::Angi | 9 | benchmark_prior | plausibility/reconciliation context | not labels; mixed grain/units (project) |
| outputs/canonical_expenses/external_benchmarks.csv::Cost To Renovate | 478 | benchmark_prior | plausibility/reconciliation context | not labels; mixed grain/units (job, project) |
| outputs/canonical_expenses/external_benchmarks.csv::House Remodel Cost | 41 | benchmark_prior | plausibility/reconciliation context | not labels; mixed grain/units (job, project) |
| outputs/canonical_expenses/external_benchmarks.csv::National Residential Efficiency Measures Database (REMDB) | 133 | benchmark_prior | plausibility/reconciliation context | not labels; mixed grain/units (component, sqft, ton, watt) |
| outputs/canonical_expenses/external_benchmarks.csv::Property Blueprint | 216 | benchmark_prior | plausibility/reconciliation context | not labels; mixed grain/units (job) |
| data/external/florida_multi_metro/normalized_miami_permits.csv | 12000 | external_benchmark_observation | multi-metro support/context | declared aggregate valuation, not invoice truth |
| data/external/florida_multi_metro/normalized_orlando_permits.csv | 12000 | external_benchmark_observation | multi-metro support/context | declared aggregate valuation, not invoice truth |
| data/external/florida_multi_metro/normalized_st_petersburg_permits.csv | 3398 | external_benchmark_observation | multi-metro support/context | declared aggregate valuation, not invoice truth |
| data/external/florida_multi_metro/normalized_census_bps.csv | 10 | aggregate_market_context | identifiability/context audit | new-build aggregate, not rehab cost |
| data/processed/oews_category_labor_index_by_metro.csv | 52 | labor_cost_index | LightGBM candidate feature | candidate lost hard-split evaluation |
| data/external/florida_multi_metro/normalized_bls_ppi.csv | 7 | material_time_index | informativeness gate | non-load-bearing on predominantly one-year K5 book |
| data/external/florida_multi_metro/normalized_fhfa_hpi.csv | 87 | demand_pressure_index | market context | housing demand is not construction cost |
| data/external/zillow_zhvi_fl_by_zip.csv | 924 | demand_pressure_index | LightGBM candidate feature | candidate lost hard-split evaluation |
| data/private/provider_listings/angi_listing_instances.csv | 50 | provider_diagnostic | coverage/sourcing diagnostics | zero price influence |
| data/private/provider_listings/angi_canonical_provider_entities.csv | 24 | provider_diagnostic | entity-deduplicated coverage | zero price influence |
| data/synthetic/synthetic_transactions_v2.csv | 1648 | synthetic_scenario_prior | cold-start/stress only | zero training/evaluation rows |
| data/synthetic/florida_synthetic_rehab_v3.csv | 1146 | synthetic_scenario_prior | cold-start/stress only | zero training/evaluation rows |

This is how "use all data" is enforced. Receipt duplicates are reconciled, not
counted twice; permits/cost guides/REMDB remain benchmark context; provider
listings remain diagnostics; synthetic rows remain cold-start priors. Mixed
project, component, square-foot, and billing-event amounts are never pooled as
if they measured the same target.

## Final calibration artifact

```json
{
  "generated": "2026-07-14",
  "model_version": "governed-median-asymmetric-conformal.v1",
  "line_selected_model": "hierarchical_subcategory_median",
  "purchase_channel_candidate": "rejected_vendor_holdout",
  "line_item": {
    "n_point_fit": 963,
    "n_calibration": 239,
    "point_fit_end": "2023-09-25",
    "calibration_start": "2023-09-26",
    "calibration_end": "2023-12-31",
    "coverage_target": 0.9,
    "global_bounds": {
      "n": 239,
      "alpha_lower": 0.01,
      "lower_factor": 0.030213081734336903,
      "upper_factor": 3.497508745892081
    },
    "category_bounds": {
      "landscaping": {
        "n": 62,
        "alpha_lower": 0.01,
        "lower_factor": 0.3333333333333333,
        "upper_factor": 1.1666666666666667
      },
      "utilities": {
        "n": 55,
        "alpha_lower": 0.01,
        "lower_factor": 0.12263473053892213,
        "upper_factor": 1.775
      }
    }
  },
  "project_task": {
    "n_point_fit": 1102,
    "n_calibration": 273,
    "point_fit_end": "2024-09-18",
    "calibration_start": "2024-09-19",
    "calibration_end": "2025-03-11",
    "coverage_target": 0.9,
    "global_bounds": {
      "n": 273,
      "alpha_lower": 0.01,
      "lower_factor": 0.03919067818843007,
      "upper_factor": 1.999652894096374
    },
    "category_bounds": {
      "drywall_install": {
        "n": 51,
        "alpha_lower": 0.01,
        "lower_factor": 0.03919067818843007,
        "upper_factor": 1.999652894096374
      },
      "flooring_install": {
        "n": 63,
        "alpha_lower": 0.01,
        "lower_factor": 0.10558723221671258,
        "upper_factor": 2.2198222666531016
      },
      "hvac_replacement": {
        "n": 58,
        "alpha_lower": 0.01,
        "lower_factor": 0.0710834492011661,
        "upper_factor": 1.6287874344831696
      },
      "plumbing_repair": {
        "n": 53,
        "alpha_lower": 0.01,
        "lower_factor": 0.04649712197150422,
        "upper_factor": 3.1163650025898613
      }
    }
  },
  "confidence_cap": "medium",
  "external_benchmarks_in_training": 0,
  "synthetic_rows_in_training": 0
}
```

## Limitations

- These are planning estimates, not contractor quotes.
- K5 intervals can still be very wide because the same category mixes tiny
  purchases with large contracted work. Quantity/unit/finish-level capture is
  the next material accuracy improvement.
- The older Aaron task lane is kept separate until its grain and relationship
  to the curated K5 book can be reconciled row-by-row.
- External data improves priors, plausibility checks, and future feature
  readiness; it does not create more realized RealBooks labels.

## Reproduction

```bash
PYTHONPATH=src python scripts/run_governed_estimators.py
pytest -q
```

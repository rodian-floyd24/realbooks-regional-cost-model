# Experimental Cluster-Built Candidate Zones — Evaluation (ADR 0003)

Run: `python scripts/evaluate_experimental_candidate_zones.py --transactions data/processed/k5_2023_historical_transactions_cleaned.csv --splits 100 --test-size 0.2 --random-seed 42 --min-support 5 --k 25 --support-floor 25 --max-clusters 4`

All constructed zones are **experimental and non-canonical**. The default resolver path is unchanged. The promotion bar is the existing one, unchanged; the strongest automated status is `meets_statistical_criteria_pending_review` — never `validated`. Learning `k` is a named separate future experiment (ADR 0003).

## Headline result

**Null result.** No constructed candidate zone segment met all statistical criteria (≥25 held-out obs, avg support ≥25, ≥5% MAE improvement, improvement in ≥70% of splits, bootstrap 95% CI > 0). Clustered zones remain experimental and must not influence default pricing. The service-category baseline remains the strongest conservative method.

## Scope confound (stated explicitly)

No numeric job-scope proxy was available; residual clustering remains scope-confounded, especially for contractor_labor and repairs_maintenance.

## Out-of-scope categories (routed to the service-category baseline)

debris_removal, electrical, fees_permits, fencing, furnishings, hvac, inspections, pest_control, plumbing, pool_service, sealing, septic

## Overall (repeated-split, out-of-sample)

| model_name | n_rows | mae | log_mae | mae_improvement_pct_vs_category | pct_splits_improved | bootstrap_ci_low | bootstrap_ci_high | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| service_category_median | 23300 | 440.09 | 0.89 | n/a | n/a | n/a | n/a | n/a |
| residual_zone_median | 23300 | 441.31 | 0.89 | -0.28 | 50.00 | -1.85 | -0.59 | provisional |
| credibility_weighted_residual_zone | 23300 | 440.62 | 0.89 | -0.12 | 53.00 | -0.97 | -0.07 | provisional |

## By candidate zone

| candidate_zone | model_name | n_rows | mae | log_mae | mae_improvement_pct_vs_category | pct_splits_improved | bootstrap_ci_low | bootstrap_ci_high | avg_support_count | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EXP_RESIDUAL_CONTRACTOR_LABOR_0 | residual_zone_median | 2274 | 1423.91 | 0.87 | -0.69 | 17.00 | -15.33 | -4.68 | 116.73 | provisional |
| EXP_RESIDUAL_CONTRACTOR_LABOR_0 | credibility_weighted_residual_zone | 2274 | 1418.49 | 0.86 | -0.31 | 22.00 | -7.68 | -1.21 | 116.73 | provisional |
| EXP_RESIDUAL_CONTRACTOR_LABOR_1 | residual_zone_median | 1014 | 1319.00 | 0.92 | -0.50 | 42.86 | -15.08 | 1.30 | 93.31 | provisional |
| EXP_RESIDUAL_CONTRACTOR_LABOR_1 | credibility_weighted_residual_zone | 1014 | 1316.48 | 0.92 | -0.31 | 42.86 | -10.90 | 1.82 | 93.31 | provisional |
| EXP_RESIDUAL_LANDSCAPING_0 | residual_zone_median | 2003 | 54.46 | 0.25 | 1.03 | 38.00 | 0.29 | 0.80 | 125.15 | provisional |
| EXP_RESIDUAL_LANDSCAPING_0 | credibility_weighted_residual_zone | 2003 | 54.73 | 0.25 | 0.55 | 38.00 | 0.15 | 0.43 | 125.15 | provisional |
| EXP_RESIDUAL_LANDSCAPING_1 | residual_zone_median | 1597 | 53.08 | 0.26 | 0.36 | 7.27 | 0.10 | 0.28 | 116.18 | provisional |
| EXP_RESIDUAL_LANDSCAPING_1 | credibility_weighted_residual_zone | 1597 | 53.12 | 0.27 | 0.29 | 7.27 | 0.08 | 0.22 | 116.18 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_0 | residual_zone_median | 1398 | 367.74 | 1.44 | 0.88 | 64.00 | 1.04 | 5.35 | 62.75 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_0 | credibility_weighted_residual_zone | 1398 | 367.77 | 1.44 | 0.87 | 71.00 | 1.79 | 4.58 | 62.75 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_1 | residual_zone_median | 5317 | 383.15 | 1.25 | -0.09 | 25.00 | -0.44 | -0.21 | 219.07 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_1 | credibility_weighted_residual_zone | 5317 | 383.10 | 1.25 | -0.07 | 26.00 | -0.38 | -0.18 | 219.07 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_2 | residual_zone_median | 3940 | 386.16 | 1.20 | -0.28 | 48.00 | -1.81 | -0.40 | 176.29 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_2 | credibility_weighted_residual_zone | 3940 | 385.83 | 1.20 | -0.19 | 50.00 | -1.36 | -0.18 | 176.29 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_3 | residual_zone_median | 45 | 325.61 | 1.18 | 0.95 | 100.00 | -3.04 | 9.60 | 104.00 | provisional |
| EXP_RESIDUAL_REPAIRS_MAINTENANCE_3 | credibility_weighted_residual_zone | 45 | 326.13 | 1.19 | 0.79 | 100.00 | -2.39 | 7.78 | 104.00 | provisional |
| EXP_RESIDUAL_UTILITIES_0 | residual_zone_median | 2172 | 70.06 | 0.62 | 0.10 | 29.00 | -0.15 | 0.27 | 122.27 | provisional |
| EXP_RESIDUAL_UTILITIES_0 | credibility_weighted_residual_zone | 2172 | 70.05 | 0.62 | 0.12 | 33.00 | -0.05 | 0.21 | 122.27 | provisional |
| EXP_RESIDUAL_UTILITIES_1 | residual_zone_median | 947 | 76.18 | 0.62 | 0.20 | 50.98 | -0.34 | 0.68 | 81.64 | provisional |
| EXP_RESIDUAL_UTILITIES_1 | credibility_weighted_residual_zone | 947 | 76.11 | 0.62 | 0.30 | 52.94 | -0.13 | 0.61 | 81.64 | provisional |
| EXP_RESIDUAL_UTILITIES_2 | residual_zone_median | 277 | 82.11 | 0.51 | 0.62 | 62.50 | -1.36 | 2.61 | 40.22 | provisional |
| EXP_RESIDUAL_UTILITIES_2 | credibility_weighted_residual_zone | 277 | 81.74 | 0.51 | 1.08 | 70.83 | -0.32 | 2.22 | 40.22 | provisional |
| UNZONED | residual_zone_median | 2316 | 508.92 | 0.62 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |
| UNZONED | credibility_weighted_residual_zone | 2316 | 508.92 | 0.62 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | provisional |

## By category

| service_category | model_name | n_rows | mae | log_mae | mae_improvement_pct_vs_category | bootstrap_ci_low | bootstrap_ci_high | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contractor_labor | residual_zone_median | 3300 | 1395.08 | 0.89 | -0.63 | -13.02 | -4.49 | provisional |
| contractor_labor | credibility_weighted_residual_zone | 3300 | 1390.57 | 0.88 | -0.31 | -7.14 | -1.56 | provisional |
| debris_removal | residual_zone_median | 200 | 269.21 | 0.99 | 0.00 | 0.00 | 0.00 | provisional |
| debris_removal | credibility_weighted_residual_zone | 200 | 269.21 | 0.99 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | residual_zone_median | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | credibility_weighted_residual_zone | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | residual_zone_median | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | credibility_weighted_residual_zone | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | residual_zone_median | 400 | 871.97 | 1.02 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | credibility_weighted_residual_zone | 400 | 871.97 | 1.02 | 0.00 | 0.00 | 0.00 | provisional |
| hvac | residual_zone_median | 300 | 747.62 | 0.54 | 0.00 | 0.00 | 0.00 | provisional |
| hvac | credibility_weighted_residual_zone | 300 | 747.62 | 0.54 | 0.00 | 0.00 | 0.00 | provisional |
| inspections | residual_zone_median | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| inspections | credibility_weighted_residual_zone | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| landscaping | residual_zone_median | 3600 | 53.85 | 0.25 | 0.74 | 0.25 | 0.56 | provisional |
| landscaping | credibility_weighted_residual_zone | 3600 | 54.01 | 0.26 | 0.43 | 0.15 | 0.33 | provisional |
| pest_control | residual_zone_median | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| pest_control | credibility_weighted_residual_zone | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| plumbing | residual_zone_median | 200 | 415.13 | 0.73 | 0.00 | 0.00 | 0.00 | provisional |
| plumbing | credibility_weighted_residual_zone | 200 | 415.13 | 0.73 | 0.00 | 0.00 | 0.00 | provisional |
| pool_service | residual_zone_median | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| pool_service | credibility_weighted_residual_zone | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| repairs_maintenance | residual_zone_median | 10700 | 382.01 | 1.26 | -0.03 | -0.51 | 0.27 | provisional |
| repairs_maintenance | credibility_weighted_residual_zone | 10700 | 381.86 | 1.25 | 0.01 | -0.26 | 0.31 | provisional |
| sealing | residual_zone_median | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | credibility_weighted_residual_zone | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| septic | residual_zone_median | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| septic | credibility_weighted_residual_zone | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| utilities | residual_zone_median | 3400 | 72.76 | 0.61 | 0.18 | -0.15 | 0.38 | provisional |
| utilities | credibility_weighted_residual_zone | 3400 | 72.69 | 0.61 | 0.26 | 0.01 | 0.36 | provisional |

## Full-data constructed zones (descriptive snapshot)

| service_category | candidate_zone | n_zips | support_count | sparsity_flag | validation_status |
| --- | --- | --- | --- | --- | --- |
| contractor_labor | EXP_RESIDUAL_CONTRACTOR_LABOR_0 | None | None | adequate | not_validated |
| contractor_labor | EXP_RESIDUAL_CONTRACTOR_LABOR_1 | None | None | adequate | not_validated |
| landscaping | EXP_RESIDUAL_LANDSCAPING_0 | None | None | adequate | not_validated |
| landscaping | EXP_RESIDUAL_LANDSCAPING_1 | None | None | adequate | not_validated |
| repairs_maintenance | EXP_RESIDUAL_REPAIRS_MAINTENANCE_0 | None | None | adequate | not_validated |
| repairs_maintenance | EXP_RESIDUAL_REPAIRS_MAINTENANCE_1 | None | None | adequate | not_validated |
| repairs_maintenance | EXP_RESIDUAL_REPAIRS_MAINTENANCE_2 | None | None | adequate | not_validated |
| utilities | EXP_RESIDUAL_UTILITIES_0 | None | None | adequate | not_validated |
| utilities | EXP_RESIDUAL_UTILITIES_1 | None | None | adequate | not_validated |
| utilities | EXP_RESIDUAL_UTILITIES_2 | None | None | adequate | not_validated |

Cost-behavior clusters are descriptive-only (`experimental_cost_behavior_clusters.csv`); they are not promotion candidates.


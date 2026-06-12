# Scope-Residual Geography Evaluation (ADR 0004)

Run: `python scripts/evaluate_scope_residual_geography.py --transactions data/processed/k5_2023_historical_transactions_cleaned.csv --splits 100 --test-size 0.2 --random-seed 42 --min-support 5 --k 25`

Protocol: existing repeated-split harness (identical splits/seed/test size for both phases), MAE-primary with log-MAE, paired per-row improvement vs the phase baseline, bootstrap 95% CIs. Promotion bar unchanged; the strongest automated status is `meets_statistical_criteria_pending_review` — never `validated`.

## Scope-data availability (honest statement)

**No usable numeric job-scope field exists in this dataset.** The scope baseline reduces exactly to the service-category median, so the residual workflow ran as a clean no-op: geography-on-residual is identical to geography-on-raw. This run validates the infrastructure; it cannot demonstrate scope-residual lift on real data until scope fields are collected (re-evaluation trigger: **Scope-Coverage 30% Recheck**, ADR 0004). Scope confounding remains, especially for `contractor_labor` and `repairs_maintenance`.

## Overall results (before = raw cost, after = scope residuals)

| model_name | phase | n_rows | mae | log_mae | mae_improvement_pct_vs_baseline | pct_splits_improved | bootstrap_ci_low | bootstrap_ci_high | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| service_category_median | before_raw_cost | 23300 | 440.09 | 0.89 | n/a | n/a | n/a | n/a | n/a |
| geographic_fallback_median | before_raw_cost | 23300 | 443.78 | 0.89 | -0.84 | 35.00 | -5.48 | -1.81 | provisional |
| credibility_weighted_geographic | before_raw_cost | 23300 | 439.44 | 0.89 | 0.15 | 61.00 | -0.43 | 1.85 | provisional |
| scope_baseline | after_scope_residualization | 23300 | 440.09 | 0.89 | n/a | n/a | n/a | n/a | n/a |
| scope_residual_geographic_fallback | after_scope_residualization | 23300 | 443.78 | 0.89 | -0.84 | 35.00 | -5.48 | -1.81 | provisional |
| scope_residual_credibility_weighted | after_scope_residualization | 23300 | 439.44 | 0.89 | 0.15 | 61.00 | -0.43 | 1.85 | provisional |

## By service category

| service_category | model_name | phase | n_rows | mae | log_mae | mae_improvement_pct_vs_baseline | bootstrap_ci_low | bootstrap_ci_high | validation_status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contractor_labor | service_category_median | before_raw_cost | 3300 | 1386.30 | 0.88 | n/a | n/a | n/a | n/a |
| contractor_labor | geographic_fallback_median | before_raw_cost | 3300 | 1407.63 | 0.90 | -1.54 | -34.93 | -7.74 | provisional |
| contractor_labor | credibility_weighted_geographic | before_raw_cost | 3300 | 1382.69 | 0.88 | 0.26 | -4.71 | 12.21 | provisional |
| contractor_labor | scope_baseline | after_scope_residualization | 3300 | 1386.30 | 0.88 | n/a | n/a | n/a | n/a |
| contractor_labor | scope_residual_geographic_fallback | after_scope_residualization | 3300 | 1407.63 | 0.90 | -1.54 | -34.93 | -7.74 | provisional |
| contractor_labor | scope_residual_credibility_weighted | after_scope_residualization | 3300 | 1382.69 | 0.88 | 0.26 | -4.71 | 12.21 | provisional |
| debris_removal | service_category_median | before_raw_cost | 200 | 269.21 | 0.99 | n/a | n/a | n/a | n/a |
| debris_removal | geographic_fallback_median | before_raw_cost | 200 | 234.70 | 0.87 | 12.82 | 23.22 | 45.75 | provisional |
| debris_removal | credibility_weighted_geographic | before_raw_cost | 200 | 263.42 | 0.98 | 2.15 | 3.89 | 7.67 | provisional |
| debris_removal | scope_baseline | after_scope_residualization | 200 | 269.21 | 0.99 | n/a | n/a | n/a | n/a |
| debris_removal | scope_residual_geographic_fallback | after_scope_residualization | 200 | 234.70 | 0.87 | 12.82 | 23.22 | 45.75 | provisional |
| debris_removal | scope_residual_credibility_weighted | after_scope_residualization | 200 | 263.42 | 0.98 | 2.15 | 3.89 | 7.67 | provisional |
| electrical | service_category_median | before_raw_cost | 100 | 900.31 | 0.78 | n/a | n/a | n/a | n/a |
| electrical | geographic_fallback_median | before_raw_cost | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | credibility_weighted_geographic | before_raw_cost | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | scope_baseline | after_scope_residualization | 100 | 900.31 | 0.78 | n/a | n/a | n/a | n/a |
| electrical | scope_residual_geographic_fallback | after_scope_residualization | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| electrical | scope_residual_credibility_weighted | after_scope_residualization | 100 | 900.31 | 0.78 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | service_category_median | before_raw_cost | 100 | 95.79 | 1.40 | n/a | n/a | n/a | n/a |
| fees_permits | geographic_fallback_median | before_raw_cost | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | credibility_weighted_geographic | before_raw_cost | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | scope_baseline | after_scope_residualization | 100 | 95.79 | 1.40 | n/a | n/a | n/a | n/a |
| fees_permits | scope_residual_geographic_fallback | after_scope_residualization | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| fees_permits | scope_residual_credibility_weighted | after_scope_residualization | 100 | 95.79 | 1.40 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | service_category_median | before_raw_cost | 400 | 871.97 | 1.02 | n/a | n/a | n/a | n/a |
| furnishings | geographic_fallback_median | before_raw_cost | 400 | 871.97 | 1.02 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | credibility_weighted_geographic | before_raw_cost | 400 | 871.97 | 1.02 | -0.00 | -0.00 | 0.00 | provisional |
| furnishings | scope_baseline | after_scope_residualization | 400 | 871.97 | 1.02 | n/a | n/a | n/a | n/a |
| furnishings | scope_residual_geographic_fallback | after_scope_residualization | 400 | 871.97 | 1.02 | 0.00 | 0.00 | 0.00 | provisional |
| furnishings | scope_residual_credibility_weighted | after_scope_residualization | 400 | 871.97 | 1.02 | 0.00 | 0.00 | 0.00 | provisional |
| hvac | service_category_median | before_raw_cost | 300 | 747.62 | 0.54 | n/a | n/a | n/a | n/a |
| hvac | geographic_fallback_median | before_raw_cost | 300 | 751.11 | 0.56 | -0.47 | -4.32 | -2.77 | provisional |
| hvac | credibility_weighted_geographic | before_raw_cost | 300 | 748.33 | 0.55 | -0.09 | -0.90 | -0.53 | provisional |
| hvac | scope_baseline | after_scope_residualization | 300 | 747.62 | 0.54 | n/a | n/a | n/a | n/a |
| hvac | scope_residual_geographic_fallback | after_scope_residualization | 300 | 751.11 | 0.56 | -0.47 | -4.32 | -2.77 | provisional |
| hvac | scope_residual_credibility_weighted | after_scope_residualization | 300 | 748.33 | 0.55 | -0.09 | -0.90 | -0.53 | provisional |
| inspections | service_category_median | before_raw_cost | 100 | 165.10 | 0.44 | n/a | n/a | n/a | n/a |
| inspections | geographic_fallback_median | before_raw_cost | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| inspections | credibility_weighted_geographic | before_raw_cost | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| inspections | scope_baseline | after_scope_residualization | 100 | 165.10 | 0.44 | n/a | n/a | n/a | n/a |
| inspections | scope_residual_geographic_fallback | after_scope_residualization | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| inspections | scope_residual_credibility_weighted | after_scope_residualization | 100 | 165.10 | 0.44 | 0.00 | 0.00 | 0.00 | provisional |
| landscaping | service_category_median | before_raw_cost | 3600 | 54.25 | 0.26 | n/a | n/a | n/a | n/a |
| landscaping | geographic_fallback_median | before_raw_cost | 3600 | 53.84 | 0.25 | 0.76 | 0.20 | 0.64 | provisional |
| landscaping | credibility_weighted_geographic | before_raw_cost | 3600 | 54.08 | 0.26 | 0.30 | 0.10 | 0.23 | provisional |
| landscaping | scope_baseline | after_scope_residualization | 3600 | 54.25 | 0.26 | n/a | n/a | n/a | n/a |
| landscaping | scope_residual_geographic_fallback | after_scope_residualization | 3600 | 53.84 | 0.25 | 0.76 | 0.20 | 0.64 | provisional |
| landscaping | scope_residual_credibility_weighted | after_scope_residualization | 3600 | 54.08 | 0.26 | 0.30 | 0.10 | 0.23 | provisional |
| pest_control | service_category_median | before_raw_cost | 500 | 74.63 | 0.16 | n/a | n/a | n/a | n/a |
| pest_control | geographic_fallback_median | before_raw_cost | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| pest_control | credibility_weighted_geographic | before_raw_cost | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| pest_control | scope_baseline | after_scope_residualization | 500 | 74.63 | 0.16 | n/a | n/a | n/a | n/a |
| pest_control | scope_residual_geographic_fallback | after_scope_residualization | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| pest_control | scope_residual_credibility_weighted | after_scope_residualization | 500 | 74.63 | 0.16 | 0.00 | 0.00 | 0.00 | provisional |
| plumbing | service_category_median | before_raw_cost | 200 | 415.13 | 0.73 | n/a | n/a | n/a | n/a |
| plumbing | geographic_fallback_median | before_raw_cost | 200 | 502.96 | 0.83 | -21.16 | -116.89 | -61.65 | provisional |
| plumbing | credibility_weighted_geographic | before_raw_cost | 200 | 423.42 | 0.74 | -2.00 | -13.98 | -2.92 | provisional |
| plumbing | scope_baseline | after_scope_residualization | 200 | 415.13 | 0.73 | n/a | n/a | n/a | n/a |
| plumbing | scope_residual_geographic_fallback | after_scope_residualization | 200 | 502.96 | 0.83 | -21.16 | -116.89 | -61.65 | provisional |
| plumbing | scope_residual_credibility_weighted | after_scope_residualization | 200 | 423.42 | 0.74 | -2.00 | -13.98 | -2.92 | provisional |
| pool_service | service_category_median | before_raw_cost | 200 | 0.00 | 0.00 | n/a | n/a | n/a | n/a |
| pool_service | geographic_fallback_median | before_raw_cost | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| pool_service | credibility_weighted_geographic | before_raw_cost | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| pool_service | scope_baseline | after_scope_residualization | 200 | 0.00 | 0.00 | n/a | n/a | n/a | n/a |
| pool_service | scope_residual_geographic_fallback | after_scope_residualization | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| pool_service | scope_residual_credibility_weighted | after_scope_residualization | 200 | 0.00 | 0.00 | n/a | 0.00 | 0.00 | provisional |
| repairs_maintenance | service_category_median | before_raw_cost | 10700 | 381.89 | 1.26 | n/a | n/a | n/a | n/a |
| repairs_maintenance | geographic_fallback_median | before_raw_cost | 10700 | 382.38 | 1.26 | -0.13 | -1.03 | 0.05 | provisional |
| repairs_maintenance | credibility_weighted_geographic | before_raw_cost | 10700 | 381.68 | 1.25 | 0.05 | -0.12 | 0.54 | provisional |
| repairs_maintenance | scope_baseline | after_scope_residualization | 10700 | 381.89 | 1.26 | n/a | n/a | n/a | n/a |
| repairs_maintenance | scope_residual_geographic_fallback | after_scope_residualization | 10700 | 382.38 | 1.26 | -0.13 | -1.03 | 0.05 | provisional |
| repairs_maintenance | scope_residual_credibility_weighted | after_scope_residualization | 10700 | 381.68 | 1.25 | 0.05 | -0.12 | 0.54 | provisional |
| sealing | service_category_median | before_raw_cost | 100 | 543.00 | 0.20 | n/a | n/a | n/a | n/a |
| sealing | geographic_fallback_median | before_raw_cost | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | credibility_weighted_geographic | before_raw_cost | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | scope_baseline | after_scope_residualization | 100 | 543.00 | 0.20 | n/a | n/a | n/a | n/a |
| sealing | scope_residual_geographic_fallback | after_scope_residualization | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| sealing | scope_residual_credibility_weighted | after_scope_residualization | 100 | 543.00 | 0.20 | 0.00 | 0.00 | 0.00 | provisional |
| septic | service_category_median | before_raw_cost | 100 | 2323.50 | 1.34 | n/a | n/a | n/a | n/a |
| septic | geographic_fallback_median | before_raw_cost | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| septic | credibility_weighted_geographic | before_raw_cost | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| septic | scope_baseline | after_scope_residualization | 100 | 2323.50 | 1.34 | n/a | n/a | n/a | n/a |
| septic | scope_residual_geographic_fallback | after_scope_residualization | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| septic | scope_residual_credibility_weighted | after_scope_residualization | 100 | 2323.50 | 1.34 | 0.00 | 0.00 | 0.00 | provisional |
| utilities | service_category_median | before_raw_cost | 3400 | 72.89 | 0.61 | n/a | n/a | n/a | n/a |
| utilities | geographic_fallback_median | before_raw_cost | 3400 | 72.92 | 0.61 | -0.04 | -0.53 | 0.48 | provisional |
| utilities | credibility_weighted_geographic | before_raw_cost | 3400 | 72.51 | 0.61 | 0.52 | 0.16 | 0.61 | provisional |
| utilities | scope_baseline | after_scope_residualization | 3400 | 72.89 | 0.61 | n/a | n/a | n/a | n/a |
| utilities | scope_residual_geographic_fallback | after_scope_residualization | 3400 | 72.92 | 0.61 | -0.04 | -0.53 | 0.48 | provisional |
| utilities | scope_residual_credibility_weighted | after_scope_residualization | 3400 | 72.51 | 0.61 | 0.52 | 0.16 | 0.61 | provisional |

## Warnings

- 1 small service categories never appear in the test set (test fraction rounds to zero); they are kept in train only.
- No numeric job-scope proxy was available; residuals reduce to the service-category baseline residual and geography-on-residual matches geography-on-raw. Scope confounding remains, especially for contractor_labor and repairs_maintenance.

# Statistical method recommendation

## Executive conclusion

Retain the governed single-`k` category/subcategory partial-pooling estimator
and its serialized calibrator. Cluster resampling materially improves the
honesty of uncertainty statements, but no completed point challenger earns
promotion. Grouped CV+/Jackknife+ remain interval research candidates; the
preferred configuration must be judged by both coverage and width, not
coverage alone. Geography remains weight `0.0`.

## Direct answers

1. **Cluster jackknife confidence:** the paired incumbent-minus-category MAE
   is -18.67; its delete-one range is
   [-26.12, -5.99] with
   jackknife SE 22.78. Every
   delete-one value is negative, but the cluster-bootstrap percentile interval
   is [-44.44,
   21.41]. Thus the observed benefit is
   directionally stable to deleting one property but not robust to strongly
   reweighted property mixes; confidence is reduced and no promotion claim is
   justified.
2. **Influential properties:** the five largest MAE influences are
   `cb788daa40d8`, `a9d9ea839d7f`, `6a5c8dbcfeb5`,
   `66f337f3de7f`, and `1cc320e9c3e5`. These are stable hashes only.
3. **CV+/Jackknife+ interval utility:** neither improves the property split.
   Five-fold CV+ covers 90.60% with mean width $3,446.96; LOPO Jackknife+
   covers 90.27% with mean width $3,349.60; current split conformal covers
   91.76% with mean width $2,952.85. CV+ narrows future-time mean width but
   loses coverage, so it remains research-only.
4. **Tier-aware calibration:** only pools with at least
   30 rows and
   3 properties receive separate bounds;
   otherwise the shared fallback is used. Insufficient natural global-tier
   evidence supports the already-governed abstention, not isolated
   recalibration. The prespecified tier-aware challenger is calibration-split
   sensitive and does not improve weak-tier coverage reliably.
5. **PCA/source confounding:** not identifiable because there is no eligible
   historical-as-of matrix. PCA cannot create missing geographic information.
6. **PCR/PLS/ridge:** not run; future-vintage fields and neutral imputation
   were refused.
7. **Source ablation:** external-model source ablation is blocked. The
   billing-source holdout remains diagnostic because source sizes are
   1,169 versus 33.
8. **Hierarchical shrinkage:** category-specific `k` is mixed across hard
   splits and not promoted:

| split                      |   mae_delta_vs_incumbent |
|:---------------------------|-------------------------:|
| property_held_out          |                   3.4448 |
| zip_held_out_diagnostic    |                   3.038  |
| future_time                |                  -3.6262 |
| source_held_out_diagnostic |                   0      |

9. **Temporal normalization:** blocked; the one-year book has no eligible
   vintage-safe within-year labor/material index.
10. **Blocked by scope/outcomes:** quantity/unit, project IDs, exposure and
    non-events, cross-market actuals, and prospective finalized outcomes.
11. **Implement now:** keep the incumbent; add the cluster-resampling reports
    to model review; continue immutable request/outcome collection; acquire
    request-time scope and historical-as-of mechanisms.
12. **Defer:** production CV+/Jackknife+ changes, category-specific pooling,
    PCA/PCR/PLS/ridge, temporal adjustment, quantity modeling, geographic
    pricing, occurrence, and full-project prediction until governed evidence
    exists.

## Interval comparison

| method                                           | split             | configuration                                  |   coverage |   mean_interval_width |   median_interval_width |   median_interval_to_point |   interval_warning_rate |   upper_tail_interval_miss_rate |
|:-------------------------------------------------|:------------------|:-----------------------------------------------|-----------:|----------------------:|------------------------:|---------------------------:|------------------------:|--------------------------------:|
| current_log_split_conformal                      | property_held_out | production_specification                       |     0.9176 |               2952.85 |                 907.89  |                     7.9707 |                  0.9551 |                          0.2479 |
| repeated_property_grouped_split_conformal        | property_held_out | seed=20260723;policy=global                    |     0.8827 |               2765.56 |                 754.489 |                     7.5731 |                  1      |                          0.2727 |
| tier_aware_grouped_split_conformal               | property_held_out | seed=20260723;policy=supported_vs_nonsupported |     0.8785 |               3471.76 |                 664.081 |                     6.5739 |                  1      |                          0.2479 |
| property_grouped_cv_plus_signed_log              | property_held_out | folds=5                                        |     0.906  |               3446.96 |                 972.953 |                     9.2626 |                  1      |                          0.2479 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out | complete_property_lopo                         |     0.9027 |               3349.6  |                 923.011 |                     9.141  |                  1      |                          0.2562 |
| current_log_split_conformal                      | future_time       | production_specification                       |     0.9372 |               3882.84 |                1091.44  |                    10.2056 |                  1      |                          0.1667 |
| repeated_property_grouped_split_conformal        | future_time       | seed=20260723;policy=global                    |     0.9205 |               3131.71 |                1469.88  |                    12.249  |                  1      |                          0.125  |
| tier_aware_grouped_split_conformal               | future_time       | seed=20260723;policy=supported_vs_nonsupported |     0.9038 |               3280.17 |                1266.24  |                    10.552  |                  1      |                          0.1667 |
| property_grouped_cv_plus_signed_log              | future_time       | folds=5                                        |     0.9079 |               2569.46 |                1019.07  |                     8.5302 |                  1      |                          0.1667 |

## Decision statuses

- `ordinary_row_jackknife`: `REJECTED_INVALID_RESAMPLING_UNIT`
- `property_cluster_jackknife`: `DIAGNOSTIC_APPROVED`
- `property_cluster_bootstrap`: `DIAGNOSTIC_APPROVED`
- `property_grouped_cv_plus`: `INTERVAL_RESEARCH_CHALLENGER`
- `leave_one_property_out_jackknife_plus`: `INTERVAL_RESEARCH_CHALLENGER`
- `pca`: `DIAGNOSTIC_OR_RESEARCH_ONLY`
- `pcr`: `RESEARCH_ONLY_BLOCKED_NO_ELIGIBLE_MATRIX`
- `pls`: `RESEARCH_ONLY_HIGH_OVERFIT_RISK_BLOCKED`
- `ridge_explicit_mechanisms`: `PREFERRED_EXTERNAL_DATA_CHALLENGER_BLOCKED`
- `hierarchical_shrinkage`: `PREFERRED_LOW_CAPACITY_POINT_CHALLENGER_NOT_PROMOTED`
- `temporal_normalization`: `PREFERRED_FUTURE_TIME_EXPERIMENT_BLOCKED`
- `quantity_unit_decomposition`: `BLOCKED_PENDING_SCOPE_COVERAGE`
- `geographic_production_adjustment`: `BLOCKED_NOT_PROMOTED`
- `lightgbm_deep_learning`: `MORATORIUM`
- `occurrence_full_project_prediction`: `UNSUPPORTED_TARGET`

These conclusions concern retrospective marginal behavior under governed
splits. They are not guarantees of conditional coverage for an individual
request and do not replace prospective pilot evidence.

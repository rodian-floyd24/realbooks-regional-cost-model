# Unified Pricing Head Evaluation

Report version: `unified-pricing-head-evaluation.v1`  
Evidence SHA-256: `f7c16ea08be4f7270da49f8b10a652723f1b186b88d9724fb39ce5ae689979e7`  
Input rows: 53,191  
Admitted rows: 19,552

This is an internal, leakage-group holdout evaluation. `eligible` means eligible only for internal-candidate use under this policy; it does not mean geographically validated, final-paid validated, or production promoted.

## Head summary

| Head | Class | Families | Holdout families | MAE | Baseline MAE | MAE gain | Under | Production |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `adjustment_unit_cost` | diagnostic | 1 | 1 | — | — | — | — | no |
| `base_unit_cost` | rejected | 3,958 | 793 | 222.64 | 319.18 | 30.2% | 51.8% | no |
| `crew_hourly_rate` | eligible | 3,900 | 783 | 0.64 | 4.83 | 86.7% | 2.8% | no |
| `crew_manhours_per_unit` | rejected | 3,900 | 783 | 0.71 | 0.65 | -9.4% | 44.2% | no |
| `equipment_unit_cost` | rejected | 208 | 40 | 2.29 | 8.41 | 72.7% | 30.0% | no |
| `historical_line_item_total` | diagnostic | 1 | 0 | — | — | — | — | no |
| `historical_transaction_total` | rejected | 36 | 15 | 547.33 | 405.51 | -35.0% | 13.5% | no |
| `labor_unit_cost` | rejected | 3,956 | 783 | 59.44 | 55.46 | -7.2% | 44.4% | no |
| `material_unit_cost` | rejected | 2,389 | 464 | 292.72 | 259.23 | -12.9% | 50.9% | no |
| `scope_job_cost` | prior_only | 38 | 0 | — | — | — | — | no |
| `system_allowance_calibration` | diagnostic | 0 | 0 | — | — | — | — | no |

## Per-head findings

### `adjustment_unit_cost` — diagnostic

Support: 1 rows, 1 evidence families, 1 leakage groups, 1 scopes, 1 categories, 1 actions, and 1 units.
Sources: insurance_2026_q2. Dominant family source: insurance_2026_q2 (100.0%); single-source fitted cells —. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 0 source records also contribute a separately partitioned target (0.0%).
Holdout: 1 supervised families / 1 leakage groups; valid=false.
Decision reasons: insufficient_independent_leakage_group_support.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `base_unit_cost` — rejected

Support: 3,958 rows, 3,958 evidence families, 3,958 leakage groups, 49 scopes, 973 categories, 15 actions, and 5 units.
Sources: faster_freedom, insurance_2026_q2. Dominant family source: insurance_2026_q2 (99.5%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 3,958 source records also contribute a separately partitioned target (100.0%).
Holdout: 793 supervised families / 793 leakage groups; valid=true.
Performance: MAE 222.64 vs 319.18 baseline (30.2%); p95 964.04 vs 1,298.00; underestimation 51.8%.
Scope stability: 16 important scope segments, 9 worse than baseline.
Namespace stability: 1 important namespace segments, 0 worse than baseline.
Decision reasons: severe_mae_regression_on_important_scope, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `crew_hourly_rate` — eligible

Support: 3,900 rows, 3,900 evidence families, 3,900 leakage groups, 32 scopes, 954 categories, 10 actions, and 4 units.
Sources: insurance_2026_q2. Dominant family source: insurance_2026_q2 (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 3,900 source records also contribute a separately partitioned target (100.0%).
Holdout: 783 supervised families / 783 leakage groups; valid=true.
Performance: MAE 0.64 vs 4.83 baseline (86.7%); p95 1.49 vs 25.60; underestimation 2.8%.
Scope stability: 16 important scope segments, 0 worse than baseline.
Namespace stability: 1 important namespace segments, 0 worse than baseline.
Decision reasons: beats_train_only_baseline_on_mae_weighted_mae_and_tail_metrics, adequate_internal_grouped_holdout_support, single_source_head, dominant_source_supplies_at_least_95_percent_of_families, internal_candidate_only_not_a_production_or_accuracy_claim.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `crew_manhours_per_unit` — rejected

Support: 3,900 rows, 3,900 evidence families, 3,900 leakage groups, 32 scopes, 954 categories, 10 actions, and 4 units.
Sources: insurance_2026_q2. Dominant family source: insurance_2026_q2 (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 3,900 source records also contribute a separately partitioned target (100.0%).
Holdout: 783 supervised families / 783 leakage groups; valid=true.
Performance: MAE 0.71 vs 0.65 baseline (-9.4%); p95 2.92 vs 2.28; underestimation 44.2%.
Scope stability: 16 important scope segments, 10 worse than baseline.
Namespace stability: 1 important namespace segments, 1 worse than baseline.
Decision reasons: mae_does_not_beat_train_only_baseline, weighted_mae_does_not_beat_train_only_baseline, p90_absolute_error_worse_than_train_only_baseline, p95_absolute_error_worse_than_train_only_baseline, severe_mae_regression_on_important_scope, single_source_head, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `equipment_unit_cost` — rejected

Support: 208 rows, 208 evidence families, 208 leakage groups, 11 scopes, 66 categories, 4 actions, and 4 units.
Sources: insurance_2026_q2. Dominant family source: insurance_2026_q2 (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 208 source records also contribute a separately partitioned target (100.0%).
Holdout: 40 supervised families / 40 leakage groups; valid=true.
Performance: MAE 2.29 vs 8.41 baseline (72.7%); p95 9.00 vs 53.88; underestimation 30.0%.
Scope stability: 0 important scope segments, 0 worse than baseline.
Namespace stability: 1 important namespace segments, 0 worse than baseline.
Decision reasons: p90_absolute_error_worse_than_train_only_baseline, single_source_head, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `historical_line_item_total` — diagnostic

Support: 33 rows, 1 evidence families, 6 leakage groups, 1 scopes, 1 categories, 0 actions, and 1 units.
Sources: k5. Dominant family source: k5 (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 0 source records also contribute a separately partitioned target (0.0%).
Holdout: 0 supervised families / 0 leakage groups; valid=false.
Decision reasons: no_valid_supervised_holdout.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `historical_transaction_total` — rejected

Support: 1,169 rows, 36 evidence families, 28 leakage groups, 1 scopes, 16 categories, 0 actions, and 1 units.
Sources: k5. Dominant family source: k5 (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 0 source records also contribute a separately partitioned target (0.0%).
Holdout: 15 supervised families / 8 leakage groups; valid=true.
Performance: MAE 547.33 vs 405.51 baseline (-35.0%); p95 1,442.90 vs 1,357.80; underestimation 13.5%.
Scope stability: 1 important scope segments, 1 worse than baseline.
Namespace stability: 1 important namespace segments, 1 worse than baseline.
Decision reasons: mae_does_not_beat_train_only_baseline, weighted_mae_does_not_beat_train_only_baseline, p95_absolute_error_worse_than_train_only_baseline, severe_mae_regression_on_important_scope, insufficient_training_families_for_eligibility, insufficient_holdout_families_for_eligibility, insufficient_holdout_leakage_groups_for_eligibility, single_source_head, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `labor_unit_cost` — rejected

Support: 3,956 rows, 3,956 evidence families, 3,956 leakage groups, 87 scopes, 966 categories, 15 actions, and 6 units.
Sources: faster_freedom, insurance_2026_q2. Dominant family source: insurance_2026_q2 (98.6%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 3,956 source records also contribute a separately partitioned target (100.0%).
Holdout: 783 supervised families / 783 leakage groups; valid=true.
Performance: MAE 59.44 vs 55.46 baseline (-7.2%); p95 203.96 vs 194.98; underestimation 44.4%.
Scope stability: 16 important scope segments, 9 worse than baseline.
Namespace stability: 1 important namespace segments, 1 worse than baseline.
Decision reasons: mae_does_not_beat_train_only_baseline, weighted_mae_does_not_beat_train_only_baseline, p90_absolute_error_worse_than_train_only_baseline, p95_absolute_error_worse_than_train_only_baseline, severe_mae_regression_on_important_scope, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `material_unit_cost` — rejected

Support: 2,389 rows, 2,389 evidence families, 2,389 leakage groups, 87 scopes, 749 categories, 14 actions, and 6 units.
Sources: faster_freedom, insurance_2026_q2. Dominant family source: insurance_2026_q2 (97.7%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 2,389 source records also contribute a separately partitioned target (100.0%).
Holdout: 464 supervised families / 464 leakage groups; valid=true.
Performance: MAE 292.72 vs 259.23 baseline (-12.9%); p95 1,176.10 vs 1,015.50; underestimation 50.9%.
Scope stability: 13 important scope segments, 10 worse than baseline.
Namespace stability: 1 important namespace segments, 1 worse than baseline.
Decision reasons: mae_does_not_beat_train_only_baseline, weighted_mae_does_not_beat_train_only_baseline, p90_absolute_error_worse_than_train_only_baseline, p95_absolute_error_worse_than_train_only_baseline, severe_mae_regression_on_important_scope, dominant_source_supplies_at_least_95_percent_of_families.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `scope_job_cost` — prior_only

Support: 38 rows, 38 evidence families, 38 leakage groups, 38 scopes, 9 categories, 4 actions, and 1 units.
Sources: faster_freedom. Dominant family source: faster_freedom (100.0%); single-source fitted cells 100.0%. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 38 source records also contribute a separately partitioned target (100.0%).
Holdout: 0 supervised families / 0 leakage groups; valid=false.
Decision reasons: prior_only_head, prior_anchor_not_outcome_truth.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

### `system_allowance_calibration` — diagnostic

Support: 0 rows, 0 evidence families, 0 leakage groups, 0 scopes, 0 categories, 0 actions, and 0 units.
Sources: none. Dominant family source: none (—); single-source fitted cells —. Repeated source-record derivative rows within this head: 0.
Cross-head derivatives: 0 source records also contribute a separately partitioned target (—).
Holdout: 0 supervised families / 0 leakage groups; valid=false.
Decision reasons: no_admitted_evidence.
Production blockers: no_geographic_validation_in_this_evaluation, no_prospective_parity_or_rollback_evidence, no_recorded_human_production_promotion_decision, no_final_paid_rehab_outcome_truth.

## Policy boundary

Eligibility requires at least 100 training families, 30 holdout families, 30 holdout leakage groups, 80.0% identical comparison coverage, improvement on MAE and weighted MAE, and no regression at p90 or p95.
Component heads may support explanatory allocations even when their predictive classification is diagnostic or rejected. Job-scope priors remain priors until genuine observed outcomes support the same grain.

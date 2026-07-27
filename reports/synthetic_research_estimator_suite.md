# Synthetic Research Estimator Suite

Status: `RESEARCH_SYNTHETIC_ONLY`

## Boundary

These models are trained and evaluated only on the frozen operational
simulation. Results are simulation-based engineering evidence, not observed
production accuracy and not a production-promotion gate. The governed pilot
remains `positive-billing-pilot-caab2afe37f66d59.v1` and is unchanged.

## Implemented artifacts

| model                     | grain       | task                      | target                          | role                    |
|:--------------------------|:------------|:--------------------------|:--------------------------------|:------------------------|
| change_order_magnitude    | job         | regression                | approved_change_order_total     | RESEARCH_SYNTHETIC_ONLY |
| change_order_probability  | job         | binary_classification     | has_approved_change_order       | RESEARCH_SYNTHETIC_ONLY |
| conditional_interval      | multi_grain | interval_calibration      | absolute_prediction_residual    | RESEARCH_SYNTHETIC_ONLY |
| high_cost_risk            | project     | binary_classification     | weighted_training_p90_or_higher | RESEARCH_SYNTHETIC_ONLY |
| invoice_payment_state     | job         | multiclass_classification | job_outcome_status              | RESEARCH_SYNTHETIC_ONLY |
| job_total_cost            | job         | regression                | final_invoice_total             | RESEARCH_SYNTHETIC_ONLY |
| line_item_cost            | line_item   | regression                | final_invoice_line_total        | RESEARCH_SYNTHETIC_ONLY |
| project_total_cost        | project     | regression                | final_invoice_total             | RESEARCH_SYNTHETIC_ONLY |
| quote_to_final_adjustment | project     | regression                | final_invoice_total             | RESEARCH_SYNTHETIC_ONLY |

## Evaluation design

- Property- and project-disjoint fit, calibration, and test partitions.
- Shared operational snapshot and deterministic folds.
- Inverse selection weights on fit, metrics, tail thresholds, and calibration.
- Conditional weighted split-conformal intervals for regression targets.
- P90/P95 high-cost tail error and underestimation diagnostics.
- Probability calibration, Brier/log loss, ROC AUC where applicable.
- Quantity, quote, missing-scope, and labor-composition stress scenarios.
- Synthetic records remain prohibited from the governed pilot.

Split audit:

| evaluation_version                                |   fold_id |   fit_properties |   calibration_properties |   test_properties |   fit_projects |   calibration_projects |   test_projects |   property_overlap |   project_overlap | synthetic_fit_rows_only   | synthetic_calibration_rows_only   | synthetic_test_rows_only   |
|:--------------------------------------------------|----------:|-----------------:|-------------------------:|------------------:|---------------:|-----------------------:|----------------:|-------------------:|------------------:|:--------------------------|:----------------------------------|:---------------------------|
| property-project-disjoint-synthetic-evaluation.v1 |         0 |             2742 |                      686 |               858 |           3226 |                    797 |             977 |                  0 |                 0 | True                      | True                              | True                       |
| property-project-disjoint-synthetic-evaluation.v1 |         1 |             2742 |                      686 |               858 |           3185 |                    803 |            1012 |                  0 |                 0 | True                      | True                              | True                       |
| property-project-disjoint-synthetic-evaluation.v1 |         2 |             2742 |                      686 |               858 |           3194 |                    797 |            1009 |                  0 |                 0 | True                      | True                              | True                       |

## Selected simulation metrics

| model_name                | metric                     |       mean |   std_across_splits |        minimum |        maximum |   splits |
|:--------------------------|:---------------------------|-----------:|--------------------:|---------------:|---------------:|---------:|
| change_order_magnitude    | weighted_mae               |   400.277  |             11.2432 |   389.277      |   415.721      |        3 |
| change_order_magnitude    | p90_tail_mae               |  1160.72   |             59.8319 |  1107.69       |  1244.34       |        3 |
| change_order_magnitude    | p95_tail_mae               |  1640.32   |             76.3327 |  1543.05       |  1729.5        |        3 |
| change_order_magnitude    | interval_coverage          |     0.8891 |              0.0278 |     0.849819   |     0.91069    |        3 |
| change_order_probability  | expected_calibration_error |     0.0086 |              0.0019 |     0.00605753 |     0.0104846  |        3 |
| change_order_probability  | roc_auc                    |     0.5114 |              0.0071 |     0.501429   |     0.517491   |        3 |
| change_order_probability  | brier_score                |     0.174  |              0.0025 |     0.170579   |     0.176244   |        3 |
| high_cost_risk            | expected_calibration_error |     0.0043 |              0.0016 |     0.00200057 |     0.00583661 |        3 |
| high_cost_risk            | roc_auc                    |     0.999  |              0.001  |     0.997709   |     0.999918   |        3 |
| high_cost_risk            | brier_score                |     0.0027 |              0.0004 |     0.00226438 |     0.00324578 |        3 |
| invoice_payment_state     | expected_calibration_error |     0.0275 |              0.0057 |     0.0194675  |     0.0318233  |        3 |
| job_total_cost            | weighted_mae               |  1393.28   |              2.7477 |  1389.4        |  1395.28       |        3 |
| job_total_cost            | p90_tail_mae               |  5090.48   |             46.7871 |  5033.79       |  5148.37       |        3 |
| job_total_cost            | p95_tail_mae               |  7449.14   |            114.038  |  7288.39       |  7540.73       |        3 |
| job_total_cost            | interval_coverage          |     0.9103 |              0.0051 |     0.904621   |     0.916954   |        3 |
| line_item_cost            | weighted_mae               |   421.901  |              1.9805 |   419.112      |   423.523      |        3 |
| line_item_cost            | p90_tail_mae               |  1692.79   |             45.7451 |  1628.63       |  1732.06       |        3 |
| line_item_cost            | p95_tail_mae               |  2454.94   |             74.3896 |  2349.87       |  2512.11       |        3 |
| line_item_cost            | interval_coverage          |     0.9087 |              0.0041 |     0.905029   |     0.91435    |        3 |
| project_total_cost        | weighted_mae               |  3398.02   |             45.395  |  3357.15       |  3461.33       |        3 |
| project_total_cost        | p90_tail_mae               | 14711.6    |            609.649  | 13865.4        | 15277.7        |        3 |
| project_total_cost        | p95_tail_mae               | 18720.8    |            850.82   | 17608          | 19673.6        |        3 |
| project_total_cost        | interval_coverage          |     0.9007 |              0.0148 |     0.879769   |     0.911295   |        3 |
| quote_to_final_adjustment | weighted_mae               |   917.17   |              7.9667 |   906.231      |   924.975      |        3 |
| quote_to_final_adjustment | p90_tail_mae               |  4915.52   |            437.2    |  4370.94       |  5441.37       |        3 |
| quote_to_final_adjustment | p95_tail_mae               |  8113.16   |            808.396  |  7146.03       |  9124.7        |        3 |
| quote_to_final_adjustment | interval_coverage          |     0.8957 |              0.0042 |     0.889843   |     0.899829   |        3 |

## Stress scenarios

| model_name                | scenario                |   finite_prediction_rate |   mean_absolute_prediction_change |   mean_prediction_ratio |
|:--------------------------|:------------------------|-------------------------:|----------------------------------:|------------------------:|
| change_order_magnitude    | quantity_plus_25pct     |                        1 |                           55.3812 |                  1.0239 |
| change_order_magnitude    | quote_plus_25pct        |                        1 |                          157.322  |                  1.428  |
| change_order_magnitude    | scope_fields_unknown    |                        1 |                           55.7661 |                  0.9651 |
| change_order_probability  | quantity_plus_25pct     |                        1 |                            0.0051 |                  0.9996 |
| change_order_probability  | quote_plus_25pct        |                        1 |                            0.0139 |                  0.9947 |
| change_order_probability  | scope_fields_unknown    |                        1 |                            0.0091 |                  1.0014 |
| high_cost_risk            | labor_heavy_composition |                        1 |                            0      |                  1      |
| high_cost_risk            | quote_plus_25pct        |                        1 |                            0.0065 |                  0.9996 |
| invoice_payment_state     | quantity_plus_25pct     |                        1 |                            0.008  |                  1.0004 |
| invoice_payment_state     | quote_plus_25pct        |                        1 |                            0.0152 |                  1.0023 |
| invoice_payment_state     | scope_fields_unknown    |                        1 |                            0.0156 |                  1.0042 |
| job_total_cost            | quantity_plus_25pct     |                        1 |                          394.214  |                  1.088  |
| job_total_cost            | scope_fields_unknown    |                        1 |                         1348.89   |                  0.9334 |
| line_item_cost            | quantity_plus_25pct     |                        1 |                          248.84   |                  1.5473 |
| line_item_cost            | scope_fields_unknown    |                        1 |                          306.345  |                  1.0254 |
| project_total_cost        | labor_heavy_composition |                        1 |                            0      |                  1      |
| quote_to_final_adjustment | labor_heavy_composition |                        1 |                            0      |                  1      |
| quote_to_final_adjustment | quote_plus_25pct        |                        1 |                         3685.72   |                  1.2273 |

## Future genuine-data replacement

The model-ready views use stable property/project keys and request-time feature
contracts. When genuine lifecycle records become available, they replace the
synthetic table loader, then the same split, calibration, registry, service,
monitoring, and retraining architecture is rerun. Production promotion still
requires governed real-only validation and an explicit human decision.

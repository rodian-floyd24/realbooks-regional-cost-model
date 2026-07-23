# Scope-feature readiness

| field                      |   observed_rows |   row_coverage |   property_coverage |   category_coverage |   source_cohort_coverage | request_time_valid_in_current_history   | missingness_identifies_source   | value_origin                             | production_model_status        |
|:---------------------------|----------------:|---------------:|--------------------:|--------------------:|-------------------------:|:----------------------------------------|:--------------------------------|:-----------------------------------------|:-------------------------------|
| quantity                   |              33 |         0.0275 |              0.2143 |              0.0588 |                      0.5 | False                                   | True                            | outcome-derived in promoted receipt rows | BLOCKED_PENDING_SCOPE_COVERAGE |
| unit                       |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| room                       |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| building_system            |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| finish_quality_tier        |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| repair_or_replace          |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| labor_material_composition |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| stable_project_id          |               0 |         0      |              0      |              0      |                      0   | False                                   | False                           | absent                                   | BLOCKED_PENDING_SCOPE_COVERAGE |
| stable_property_id         |            1202 |         1      |              1      |              1      |                      1   | True                                    | False                           | historically available                   | identifier_only_not_predictor  |

Quantity exists on only 33
rows (2.75%)
across a source-specific promoted receipt lane; it is not sufficient for a
production quantity model. The future governed decomposition remains:

`total_cost = mobilization_cost + quantity × unit_cost`

It requires request-time quantity/unit, representative properties/categories,
stable project lineage, and prospective invoice/receipt/final-paid outcomes.

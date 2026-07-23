# Positive-Billing Operational Smoke Matrix

Artifact: `caab2afe37f66d59`; model `positive-billing-partial-pool.v2`; calibration `positive-billing-log-split-conformal.v2`.

| case                        | evidence_tier                | product_status                   | estimate_available   | point   | low    | high    |   pooling_weight |   subcategory_support_n | interval_severity   | result   |
|:----------------------------|:-----------------------------|:---------------------------------|:---------------------|:--------|:-------|:--------|-----------------:|------------------------:|:--------------------|:---------|
| supported_general_materials | supported_subcategory        | PLANNING_ESTIMATE_AVAILABLE      | True                 | 94.38   | 3.22   | 2504.08 |           0.995  |                     401 | VERY_BROAD          | PASS     |
| supported_lawn_service      | supported_subcategory        | PLANNING_ESTIMATE_AVAILABLE      | True                 | 120.00  | 60.00  | 320.00  |           0.9836 |                     120 | BROAD               | PASS     |
| sparse_handyman             | partially_pooled_subcategory | LOW_CONFIDENCE_PLANNING_ESTIMATE | True                 | 519.82  | 50.12  | 2966.55 |           0.92   |                      23 | VERY_BROAD          | PASS     |
| sparse_home_goods           | partially_pooled_subcategory | LOW_CONFIDENCE_PLANNING_ESTIMATE | True                 | 1026.65 | 98.99  | 5858.99 |           0.9167 |                      22 | VERY_BROAD          | PASS     |
| unknown_subcategory         | parent_category_fallback     | CATEGORY_LEVEL_PLANNING_ESTIMATE | True                 | 1585.62 | 152.88 | 9049.00 |           0      |                       0 | VERY_BROAD          | PASS     |
| blank_subcategory           | parent_category_fallback     | CATEGORY_LEVEL_PLANNING_ESTIMATE | True                 | 1585.62 | 152.88 | 9049.00 |           0      |                       0 | VERY_BROAD          | PASS     |
| malformed_subcategory       | parent_category_fallback     | CATEGORY_LEVEL_PLANNING_ESTIMATE | True                 | 1585.62 | 152.88 | 9049.00 |           0      |                       0 | VERY_BROAD          | PASS     |
| case_normalization          | supported_subcategory        | PLANNING_ESTIMATE_AVAILABLE      | True                 | 1594.21 | 153.71 | 9098.01 |           0.9815 |                     106 | VERY_BROAD          | PASS     |
| global_fallback             | global_fallback              | ABSTAIN_INSUFFICIENT_EVIDENCE    | False                | —       | —      | —       |           0      |                       0 | NOT_AVAILABLE       | PASS     |

## Additional routes

- Optional intake invariance: PASS (point $1,594.21; interval $153.71–$9,098.01).
- Geographic invariance: PASS across 7 ZIPs; weight 0.0.
- General Contractor interval severity: VERY_BROAD.
- Missing optional intake: PASS; omitted fields remained null and did not crash.
- Graduated interval utility: PASS; zero-point and very-large-upper-bound cases were VERY_BROAD without changing endpoints.
- Global abstention: PASS; no validated point/bounds, separately labeled descriptive reference, request captured.
- Isolated outcome workflow: PASS; immutable numeric and abstained predictions retained, completed actuals saved atomically, invalid negative input rejected.

## Real-store read-only status

- Total requests: 12.
- Requests with actuals: 0.
- Awaiting outcomes: 12.
- Prospective status: `NO_PROSPECTIVE_OUTCOMES_AVAILABLE`.
- No smoke outcome was written to the real store.

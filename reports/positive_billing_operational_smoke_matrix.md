# Positive-Billing Operational Smoke Matrix

Artifact: `caab2afe37f66d59`; model `positive-billing-partial-pool.v2`; calibration `positive-billing-log-split-conformal.v2`.

| case                        | evidence_tier                |   point |    low |    high |   pooling_weight |   subcategory_support_n | interval_warning   | result   |
|:----------------------------|:-----------------------------|--------:|-------:|--------:|-----------------:|------------------------:|:-------------------|:---------|
| supported_general_materials | supported_subcategory        |   94.38 |   3.22 | 2504.08 |           0.995  |                     401 | True               | PASS     |
| supported_lawn_service      | supported_subcategory        |  120    |  60    |  320    |           0.9836 |                     120 | False              | PASS     |
| sparse_handyman             | partially_pooled_subcategory |  519.82 |  50.12 | 2966.55 |           0.92   |                      23 | True               | PASS     |
| sparse_home_goods           | partially_pooled_subcategory | 1026.65 |  98.99 | 5858.99 |           0.9167 |                      22 | True               | PASS     |
| unknown_subcategory         | parent_category_fallback     | 1585.62 | 152.88 | 9049    |           0      |                       0 | True               | PASS     |
| blank_subcategory           | parent_category_fallback     | 1585.62 | 152.88 | 9049    |           0      |                       0 | True               | PASS     |
| malformed_subcategory       | parent_category_fallback     | 1585.62 | 152.88 | 9049    |           0      |                       0 | True               | PASS     |
| case_normalization          | supported_subcategory        | 1594.21 | 153.71 | 9098.01 |           0.9815 |                     106 | True               | PASS     |
| global_fallback             | global_fallback              |  140.08 |  13.51 |  799.42 |           0      |                       0 | True               | PASS     |

## Additional routes

- Optional intake invariance: PASS (point $1,594.21; interval $153.71–$9,098.01).
- Geographic invariance: PASS across 7 ZIPs; weight 0.0.
- Missing optional intake: PASS; omitted fields remained null and did not crash.
- Extreme interval utility: PASS; zero-point and very-large-upper-bound cases warned without changing endpoints.
- Isolated outcome workflow: PASS; immutable prediction retained, completed actual saved atomically, invalid negative input rejected.

## Real-store read-only status

- Total requests: 12.
- Requests with actuals: 0.
- Awaiting outcomes: 12.
- No smoke outcome was written to the real store.

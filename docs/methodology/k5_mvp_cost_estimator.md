# K5 MVP Cost Estimator

## Purpose

The K5 MVP cost estimator is an internal, auditable decision-support baseline for RealBooks rehab-cost research. It estimates transaction cost from a service category and geography using historical K5 transactions, hierarchical median fallback, and credibility weighting.

It is intentionally simple and explainable. It does not train or save a production machine-learning model.

## Inputs

Required:

- `service_category`
- `zip_code`

Optional:

- `sub_category`
- `region_zone_id`
- `county`
- `city`
- `state`
- `property_type`
- `cost_unit`

Target in historical data:

- `amount`

The default data source is `data/processed/k5_2023_historical_transactions_cleaned.csv`.

## Returned Fields

Predictions return a structured `PredictionResult` with:

- `predicted_cost`
- `item_category`
- `zip_code`
- `low_estimate`
- `high_estimate`
- `county`
- `state`
- `regional_cost_zone`
- `regional_cost_zone_name`
- `observation_count`
- `credibility_score`
- `credibility_label`
- `source_mix`
- `method`
- `support_count`
- `support_class`
- `credibility_weight`
- `fallback_level_used`
- `fallback_path`
- `geo_assignment_method`
- `warnings`
- `limitations`

`estimated_cost`, `region_zone_id`, and `region_zone_name` remain Python compatibility properties for older callers. They are not the canonical JSON-facing field names.

## Market Configuration

The current estimator defaults to `default_state = "FL"` and uses Florida/K5 provisional zone reference data. That default preserves the current Sarasota/K5 MVP behavior, but it is explicit constructor configuration rather than a hidden prediction-time constant. Future Georgia/Texas support should be added through approved reference data or a market configuration object.

## Fallback Hierarchy

The estimator searches from most specific to broadest:

1. `service_category x sub_category x zip_code`
2. `service_category x sub_category x region_zone_id`
3. `service_category x zip_code`
4. `service_category x region_zone_id`
5. `service_category x county`
6. `service_category`
7. global median

The default minimum support is `min_support = 3`. If a specific group has fewer than 3 observations, the estimator falls back to a broader group. Every result reports the selected fallback level and fallback path.

## Credibility Weighting

The default method blends the selected local median with a broader prior:

```text
Z = n / (n + k)
estimate = Z * local_estimate + (1 - Z) * prior_estimate
```

`k = 25` is an engineering prior for MVP support review. It is not a learned actuarial credibility parameter.

## Support Classes

- high support: `n >= 25`
- medium support: `10 <= n < 25`
- low support: `3 <= n < 10`
- sparse: `n < 3`

Sparse and medium-support estimates are still returned when the fallback hierarchy finds enough data, but warnings make the uncertainty visible.

## Empirical Prediction Bands

Low/high estimates are exploratory empirical ranges, not formal confidence intervals. The estimator:

1. Replays the same fallback logic over historical rows.
2. Computes `log1p(actual_amount) - log1p(predicted_amount)`.
3. Uses residual quantiles for the selected group when support allows.
4. Falls back to broader residual groups when local residual support is sparse.
5. Converts the low/high range back to dollars.

The default range uses the 25th and 75th residual percentiles.

## Warning Logic

Warnings are emitted when:

- support is below `k = 25`
- support is below 10 observations
- fallback reaches only service category
- fallback reaches global median
- ZIP/zone assignment is not exact
- category is unseen
- ZIP is unseen
- low/high band is based on broad residuals
- estimate falls outside the observed category range
- input fields are missing or normalized

## Feature Leakage Exclusions

Deployable estimator inputs should not include:

- `vendor_id`
- `project_id`
- `property_id`
- `notes`
- `source_type`
- `observation_id`

Those fields can be useful for diagnostics or grouped validation, but they are not safe default prediction features unless the business workflow proves they are known before cost estimation and do not encode post-outcome information.

## CLI Usage

```bash
python scripts/estimate_k5_cost.py \
  --service-category plumbing \
  --sub-category general_repair \
  --zip-code 34293 \
  --property-type single_family \
  --cost-unit total_project
```

For JSON output:

```bash
python scripts/estimate_k5_cost.py \
  --service-category plumbing \
  --zip-code 34293 \
  --json
```

## Evaluation

The estimator evaluation compares:

- global median
- service-category median
- region/category median
- hierarchical fallback
- credibility-weighted fallback

Validation methods include random 80/20 split, 5-fold cross-validation, and grouped validation by `property_id` when feasible. Grouped property validation should receive primary attention because repeated observations from the same property make random row splits optimistic.

Current benchmark summary from `reports/k5_estimator_evaluation.md`:

- Primary grouped property validation:
  - `service_category_median` MAE is about 440.83.
  - `credibility_weighted_fallback` MAE is about 452.03.
  - `region_category_median` MAE is about 454.00.
  - `hierarchical_fallback` MAE is about 470.06.
  - `global_median` MAE is about 531.01.
- Secondary random 80/20 validation:
  - `region_category_median` and `service_category_median` are close, both around 425 MAE.
  - `credibility_weighted_fallback` is around 436 MAE.

Under grouped property validation, the service-category median currently has the lowest MAE. The credibility-weighted fallback estimator remains recommended for MVP testing because it provides auditable fallback paths, sparse-support warnings, support classification, geographic assignment diagnostics, and empirical ranges. The current evidence does not support claiming that the credibility-weighted estimator is more accurate than the simpler service-category median. More transaction data and additional grouped validation are required before asserting that geographic hierarchy improves predictive accuracy.

Outputs:

- `reports/k5_estimator_evaluation.md`
- `reports/tables/k5_estimator_evaluation.csv`

## Limitations

This estimator is an internal MVP decision-support tool. It does not train a production machine-learning model, does not infer causal cost drivers, does not produce contractor quotes, does not validate final regional pricing zones, and should not be used as a customer-facing pricing engine without additional validation and human review.

# Modeling Plan

## Goal

Create a simple, measurable baseline for regional rehab-cost estimation before adding complex models or personalization.

## Baseline Sequence

1. **Naive grouped average**
   - Predict average `amount` by `region_id` and `category`.
   - Fallback to category average, then global average.
   - This should be the benchmark that any ML model must beat.

2. **Simple categorical regression**
   - Use `region_id`, `category`, `subcategory`, and `property_type` when available.
   - Keep the feature set small enough to inspect.

3. **Tree-based tabular baseline**
   - Use a Random Forest or similar model as a nonlinear benchmark.
   - Add only after the naive grouped baseline exists.

## Initial Feature Set

- `region_id`
- `category`
- `subcategory`
- `property_type`

Potential later features:

- transaction month or season
- project type
- property age
- square footage
- vendor cluster
- investor historical spend profile
- external regional labor/material indices

## Target

The first target is `amount`. Later versions may model project totals, cost per square foot, category-level ranges, or confidence intervals.

## Evaluation

Report metrics overall and by subgroup:

- MAE
- RMSE
- median absolute error
- mean error / bias
- record count

Required subgroup cuts:

- `region_id`
- `category`

Useful later cuts:

- `subcategory`
- `property_type`
- investor
- project type

## Validation Checks

Before training, fail clearly when:

- the target column is missing
- no usable feature columns are present
- too few valid records remain after cleaning
- required region assignment fields are missing

## Non-Goals For The Prototype

- Deep learning.
- Automatic production retraining.
- Investor personalization before baseline quality is known.
- External website scraping without approval.
- Production API design before the local pipeline is useful.

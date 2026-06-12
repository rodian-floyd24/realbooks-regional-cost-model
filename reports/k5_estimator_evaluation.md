# K5 MVP Estimator Evaluation

This report evaluates exploratory median fallback and credibility-weighted estimators. No production model artifact is trained or saved.

## Overview

Primary evaluation is grouped property validation because repeated property records can make random row-level validation optimistic. Random 80/20 validation remains useful as a secondary diagnostic, but it should not govern model selection for this clustered dataset.

## Primary Evaluation: Grouped Property Validation

| model                         |     mae |
|:------------------------------|--------:|
| service_category_median       | 440.827 |
| credibility_weighted_fallback | 452.033 |
| region_category_median        | 453.997 |
| hierarchical_fallback         | 470.057 |
| global_median                 | 531.013 |

## Secondary Evaluation: Random 80/20 Split

| model                         | split        |     mae |   median_absolute_error |    rmse |   rmsle |   smape |         r2 |
|:------------------------------|:-------------|--------:|------------------------:|--------:|--------:|--------:|-----------:|
| region_category_median        | random_80_20 | 425.483 |                  85.94  | 1205.88 | 1.30425 | 73.8338 |  0.0759124 |
| service_category_median       | random_80_20 | 425.754 |                  80.915 | 1196.38 | 1.30273 | 73.0844 |  0.0904237 |
| hierarchical_fallback         | random_80_20 | 433.762 |                  76.645 | 1229.72 | 1.32577 | 70.9409 |  0.039013  |
| credibility_weighted_fallback | random_80_20 | 435.711 |                  76.703 | 1221.18 | 1.30626 | 71.5307 |  0.052313  |
| global_median                 | random_80_20 | 528.601 |                 112.995 | 1334.99 | 1.60388 | 94.7906 | -0.132552  |

## Model Selection Conclusion

Under grouped property validation, the service-category median currently has the lowest MAE. The credibility-weighted fallback estimator remains recommended for MVP testing because it provides auditable fallback paths, sparse-support warnings, support classification, geographic assignment diagnostics, and empirical ranges. However, the current evidence does not support claiming that the credibility-weighted estimator is more accurate than the simpler service-category median. More transaction data and additional grouped validation are required before asserting that geographic hierarchy improves predictive accuracy.

Full metrics are saved to `reports/tables/k5_estimator_evaluation.csv`.

## Limitations

This estimator is an internal MVP decision-support tool. It does not train a production machine-learning model, does not infer causal cost drivers, does not produce contractor quotes, does not validate final regional pricing zones, and should not be used as a customer-facing pricing engine without additional validation and human review.

# K5 Baseline Model Diagnostics

These are exploratory predictors only. They are evaluated with validation splits rather than training error alone and are not saved as production models.

## Median and Credibility Baselines

| model                   | split        |     mae |   median_absolute_error |    rmse |   rmsle |    mape |   smape |     r2 |
|:------------------------|:-------------|--------:|------------------------:|--------:|--------:|--------:|--------:|-------:|
| region_category_median  | random_80_20 | 424.157 |                  85.94  | 1205.68 |   1.306 | 232.591 |  73.293 |  0.076 |
| credibility_weighted    | random_80_20 | 424.725 |                  85.431 | 1201.81 |   1.304 | 226.324 |  73.435 |  0.082 |
| service_category_median | random_80_20 | 425.754 |                  80.915 | 1196.38 |   1.303 | 229.007 |  73.084 |  0.09  |
| subcategory_median      | random_80_20 | 427.735 |                  72.88  | 1218    |   1.32  | 233.332 |  72.867 |  0.057 |
| global_median           | random_80_20 | 528.601 |                 112.995 | 1334.99 |   1.604 | 281.364 |  94.791 | -0.133 |

Full random, k-fold, and grouped validation diagnostics are saved to `reports/tables/baseline_model_diagnostics.csv`.

## Error Breakdowns

The region/category median baseline is also scored by service category, region zone, support class, and amount quantile. Full tables are saved as `reports/tables/error_by_*.csv`.

### By Service Category

| service_category    |   count |      mae |   median_absolute_error |   median_amount |
|:--------------------|--------:|---------:|------------------------:|----------------:|
| septic              |       1 | 3850     |                3850     |         150     |
| contractor_labor    |      31 | 1099.23  |                 708.75  |        1665     |
| sealing             |       1 |  700     |                 700     |        2300     |
| plumbing            |       5 |  560.32  |                 427.36  |         492     |
| fencing             |       1 |  428.64  |                 428.64  |          96.36  |
| repairs_maintenance |     112 |  414.365 |                  87.135 |          96.955 |
| furnishings         |       4 |  251.3   |                 267.125 |        1095.66  |
| landscaping         |      35 |  185.571 |                  15     |         120     |
| pest_control        |       6 |  111.45  |                   0     |         315.65  |
| utilities           |      32 |   79.972 |                  56.972 |          80.245 |

### By Region Zone

| region_zone_id                 |   count |     mae |   median_absolute_error |   median_amount |
|:-------------------------------|--------:|--------:|------------------------:|----------------:|
| SRQ_CENTRAL_LWR_ADJACENT       |      49 | 747.837 |                 190.865 |          345.12 |
| SRQ_VENICE_OSPREY_NOKOMIS      |     171 | 348.826 |                  74.735 |          120    |
| SRQ_NORTH_PORT_ENGLEWOOD_SOUTH |      14 | 211.398 |                  27.115 |          140    |

## Regression Diagnostics

| model              | split        |     mae |   median_absolute_error |    rmse |   rmsle |    mape |   smape |    r2 | note                                                                                                                                                                 |
|:-------------------|:-------------|--------:|------------------------:|--------:|--------:|--------:|--------:|------:|:---------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| ols_raw_amount     | random_80_20 | 515.57  |                 277.137 | 1162.81 |   1.708 | 761.948 |  90.794 | 0.141 | nan                                                                                                                                                                  |
| ols_log1p_amount   | random_80_20 | 433.886 |                  96.914 | 1207.31 |   1.308 | 242.006 |  75.477 | 0.074 | nan                                                                                                                                                                  |
| ridge_log1p_amount | random_80_20 | 428.421 |                  97.658 | 1196.03 |   1.302 | 238.343 |  75.537 | 0.091 | nan                                                                                                                                                                  |
| gamma_glm_log_link | not_run      |         |                         |         |         |         |         |       | Deferred in script because this exploratory dataset includes very small amounts; log-scale ridge gives a comparable first diagnostic without adding GLM assumptions. |

OLS on raw dollars is useful as a diagnostic but is not recommended as the primary response model when residual plots show nonconstant variance. Log-scale regression is more defensible for comparison.

## Flexible Model Screening

| model                        | split                    |   train_mae |   validation_mae |   overfitting_gap_mae |     mae |   median_absolute_error |     rmse |   rmsle |    mape |   smape |    r2 |
|:-----------------------------|:-------------------------|------------:|-----------------:|----------------------:|--------:|------------------------:|---------:|--------:|--------:|--------:|------:|
| hist_gradient_boosting_small | group_property_id_fold_3 |     432.404 |          327.98  |              -104.424 | 327.98  |                  65.526 |  959.583 |   1.119 | 243.951 |  61.337 | 0.208 |
| gradient_boosting_small      | group_property_id_fold_3 |     448.53  |          330.641 |              -117.89  | 330.641 |                  72.509 |  993.828 |   1.117 | 225.19  |  62.985 | 0.151 |
| random_forest_small          | group_property_id_fold_3 |     437.253 |          335.227 |              -102.026 | 335.227 |                  65.77  |  967.258 |   1.126 | 225.193 |  63.362 | 0.195 |
| decision_tree_depth_4        | group_property_id_fold_3 |     443.414 |          340.316 |              -103.097 | 340.316 |                  66.111 |  981.672 |   1.159 | 229.825 |  67.07  | 0.171 |
| hist_gradient_boosting_small | group_property_id_fold_2 |     410.001 |          408.456 |                -1.545 | 408.456 |                  84.967 | 1158.48  |   1.189 | 160.546 |  74.282 | 0.192 |
| random_forest_small          | group_property_id_fold_2 |     414.79  |          410.689 |                -4.1   | 410.689 |                  80.931 | 1156.84  |   1.19  | 151.616 |  76.196 | 0.195 |
| decision_tree_depth_4        | group_property_id_fold_2 |     421.365 |          423.947 |                 2.582 | 423.947 |                  95.261 | 1168.69  |   1.255 | 171.741 |  81.581 | 0.178 |
| random_forest_small          | random_80_20             |     413.633 |          426.168 |                12.535 | 426.168 |                  88.189 | 1201.79  |   1.294 | 232.207 |  74.801 | 0.082 |
| gradient_boosting_small      | group_property_id_fold_2 |     430.069 |          426.285 |                -3.784 | 426.285 |                  86.929 | 1208.34  |   1.217 | 150.511 |  79.248 | 0.121 |
| hist_gradient_boosting_small | random_80_20             |     410.772 |          428.507 |                17.734 | 428.507 |                  89.954 | 1196.31  |   1.296 | 240.72  |  75.14  | 0.091 |

Tree-based models remain experimental until grouped validation is stable and overfitting gaps are acceptable.

The current analysis is exploratory. It does not train a production machine-learning model, does not infer causal cost drivers, does not validate final regional pricing zones, and does not create a customer-facing pricing engine. Any model recommendations are provisional and must be validated using out-of-sample prediction error, grouped validation where appropriate, and human review from people familiar with renovation pricing and RealBooks business requirements.

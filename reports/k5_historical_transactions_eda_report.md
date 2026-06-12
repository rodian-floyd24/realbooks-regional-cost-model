# K5 Historical Transactions Statistical EDA

## Statistical-Learning Problem Definition

This is a supervised regression problem because the response variable is quantitative transaction cost.

- Primary response: `amount`.
- Alternative transformed response: `log1p(amount)`.
- Candidate predictors: `service_category`, `sub_category`, `zip_code`, `city`, `county`, `state`, `metro_area`, `region_zone_id`, `cost_unit`, `property_type`, and date-derived month or quarter if justified.
- Audit-only or restricted variables: `observation_id`, `notes`, `source_type`, `project_id`, `property_id`, and `vendor_id`.
- Purpose: prediction and pricing support, not causal inference.
- Unsupervised summaries are used only to inspect structure; the final modeling problem is supervised regression.

## Data Integrity Profile

- Rows: 1169
- Columns: 29
- Date range: 2023-01-03 to 2023-12-31
- Duplicate observation ID rows: 0
- Duplicate-looking transaction rows: 9
- Unique counts: service_category=16, sub_category=31, zip_code=7, city=5, county=2, vendor_id=93, project_id=1, property_id=28, source_type=1, cost_unit=1, property_type=1
- Data quality flags: missing_amount=0, zero_amount=0, negative_amount=0, missing_zip=0, missing_category=0, missing_date=0, invalid_zip=0, invalid_state=0

Detailed missingness and unique-count tables are saved under `reports/tables/`.

## Response Distribution

- Raw amount mean / median: 599.49 / 138.06.
- Raw amount coefficient of variation: 2.19.
- Raw amount skewness / kurtosis: 5.17 / 36.87.
- log1p amount skewness / kurtosis: 0.28 / -0.06.
- Outlier table rows: 230.

Raw dollar costs are right-skewed and have high dispersion. The log transform materially compresses the upper tail, so `log1p(amount)` is a more defensible response for regression diagnostics than raw-dollar OLS. Raw-dollar medians remain useful for fallback estimates because stakeholders interpret dollars directly.

Figures saved: `amount_histogram.png`, `log1p_amount_histogram.png`, amount/log boxplots, ECDF, residual-vs-fitted plots, QQ plots, residual histograms, and scale-location plots.

## Residual Diagnostics

Raw-scale residual-vs-fitted diagnostics should be read for heteroscedasticity. A funnel shape indicates nonconstant variance and supports a variance-stabilizing transformation. The log-scale model is expected to reduce, not eliminate, this pattern because transactions still mix very different work scopes.

| model              | split        |     mae |   median_absolute_error |    rmse |   rmsle |    mape |   smape |    r2 | note                                                                                                                                                                 |
|:-------------------|:-------------|--------:|------------------------:|--------:|--------:|--------:|--------:|------:|:---------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| ols_raw_amount     | random_80_20 | 515.57  |                 277.137 | 1162.81 |   1.708 | 761.948 |  90.794 | 0.141 | nan                                                                                                                                                                  |
| ols_log1p_amount   | random_80_20 | 433.886 |                  96.914 | 1207.31 |   1.308 | 242.006 |  75.477 | 0.074 | nan                                                                                                                                                                  |
| ridge_log1p_amount | random_80_20 | 428.421 |                  97.658 | 1196.03 |   1.302 | 238.343 |  75.537 | 0.091 | nan                                                                                                                                                                  |
| gamma_glm_log_link | not_run      |         |                         |         |         |         |         |       | Deferred in script because this exploratory dataset includes very small amounts; log-scale ridge gives a comparable first diagnostic without adding GLM assumptions. |

## Predictor Distribution and Sparsity

| column           |   unique_levels |   top_5_record_pct |   levels_lt_2 |   levels_lt_5 |   levels_lt_10 |   levels_lt_25 |
|:-----------------|----------------:|-------------------:|--------------:|--------------:|---------------:|---------------:|
| service_category |              16 |             92.301 |             0 |             4 |              8 |             11 |
| sub_category     |              31 |             78.358 |             3 |            14 |             17 |             23 |
| zip_code         |               7 |             97.006 |             0 |             1 |              1 |              1 |
| city             |               5 |            100     |             0 |             1 |              1 |              1 |
| county           |               2 |            100     |             0 |             1 |              1 |              1 |
| metro_area       |               2 |            100     |             0 |             1 |              1 |              1 |
| region_zone_id   |               4 |            100     |             0 |             1 |              1 |              1 |
| property_type    |               1 |            100     |             0 |             0 |              0 |              0 |
| cost_unit        |               1 |            100     |             0 |             0 |              0 |              0 |
| source_type      |               1 |            100     |             0 |             0 |              0 |              0 |
| vendor_id        |              93 |             66.553 |            21 |            65 |             77 |             88 |
| project_id       |               1 |            100     |             0 |             0 |              0 |              0 |
| property_id      |              28 |             53.807 |             2 |             8 |              8 |             12 |

ZIP-level high-support cells: 6. Region-zone high-support cells: 3. This supports regional/county pooling over pure ZIP-level prediction.

Sparsity tables for service/subcategory crossed with ZIP, county, region zone, property type, and cost unit are saved under `reports/tables/`. Support classes use `k = 25` as an engineering credibility prior, not a learned actuarial parameter.

## Geographic Signal

Geographic summaries include unadjusted medians and category-adjusted residual medians by ZIP, city, county, and region zone. Category-adjusted residuals subtract the service-category median so geography is not mistaken for category mix.

| region_zone_id                 |   count |   median_amount |   mean_amount |   iqr_amount |   cv_amount |   median_category_adjusted_residual |   median_category_adjusted_log_residual | support_class   |
|:-------------------------------|--------:|----------------:|--------------:|-------------:|------------:|------------------------------------:|----------------------------------------:|:----------------|
| SRQ_VENICE_OSPREY_NOKOMIS      |     813 |          124.28 |       553.626 |      320.47  |       2.097 |                                0    |                                   0     | high support    |
| SRQ_CENTRAL_LWR_ADJACENT       |     284 |          192.06 |       733.015 |      658.258 |       2.058 |                               -5.63 |                                  -0.053 | high support    |
| SRQ_NORTH_PORT_ENGLEWOOD_SOUTH |      69 |          105    |       604.878 |      167.33  |       3.319 |                              -15    |                                  -0.132 | high support    |
| FL_GENERAL                     |       3 |          290    |       265.217 |       62.825 |       0.25  |                                0    |                                   0     | low support     |

Geography appears potentially useful, but ZIP-level estimates are sparse and provisional zone assignment requires human review. County or region-zone pooling is more defensible for the current MVP.

## Temporal Analysis

| transaction_month   |   transaction_count |   total_amount |   median_amount |   median_log_amount |   unique_projects |   unique_vendors |   unique_properties |
|:--------------------|--------------------:|---------------:|----------------:|--------------------:|------------------:|-----------------:|--------------------:|
| 2023-01             |                 106 |        67122.4 |         140     |               4.949 |                 1 |               21 |                  15 |
| 2023-02             |                 106 |        86965.8 |         224.765 |               5.419 |                 1 |               34 |                  16 |
| 2023-03             |                 102 |        70242.3 |         216.6   |               5.383 |                 1 |               31 |                  13 |
| 2023-04             |                 107 |        48687   |         109.85  |               4.708 |                 1 |               26 |                  18 |
| 2023-05             |                 117 |        77661.3 |         234.63  |               5.462 |                 1 |               26 |                  18 |
| 2023-06             |                  98 |        46197.2 |         168.75  |               5.134 |                 1 |               29 |                  17 |
| 2023-07             |                 104 |        70302.9 |         211.09  |               5.356 |                 1 |               24 |                  23 |
| 2023-08             |                 113 |        39231.2 |         120     |               4.796 |                 1 |               19 |                  22 |
| 2023-09             |                  90 |        73468.7 |          93.625 |               4.55  |                 1 |               22 |                  15 |
| 2023-10             |                  81 |        38512.7 |         120     |               4.796 |                 1 |               15 |                  21 |
| 2023-11             |                  76 |        23635.3 |         112.15  |               4.728 |                 1 |               18 |                  21 |
| 2023-12             |                  69 |        58779.3 |         105     |               4.663 |                 1 |               18 |                  19 |

One year of data is not enough to estimate a durable time trend. Month or quarter can be retained for diagnostics, but temporal adjustment should remain outside the deployable model until more years are available.

## Vendor, Project, and Property Clustering

### vendor_id
- Unique IDs: 93
- Top 5 concentration: 66.6%
- Top 10 concentration: 74.9%
- Top 20 concentration: 84.0%
| vendor_id                             |   transaction_count |   total_amount |   median_amount |   category_count |
|:--------------------------------------|--------------------:|---------------:|----------------:|-----------------:|
| vendor_lowes                          |                 250 |       93846.7  |           86.35 |                1 |
| vendor_home_depot                     |                 186 |       37602.7  |          100.49 |                1 |
| vendor_untouchable_landscaping        |                 178 |       20270    |          120    |                1 |
| vendor_florida_power_and_light        |                 103 |       16828.2  |          138.56 |                1 |
| vendor_rogerio_carneiro_da_fonseca    |                  61 |      102571    |         1665    |                1 |
| vendor_charlotte_county_water_service |                  23 |        2029.32 |           71.91 |                2 |
| vendor_say_no_to_bugs                 |                  23 |        7596.25 |          315.65 |                1 |
| vendor_unknown                        |                  21 |       23014.8  |          815.75 |                4 |
| vendor_comcast_xfinity                |                  17 |        1427    |           80    |                1 |
| vendor_bowersox_heating_and_air       |                  14 |       11762.1  |          290    |                2 |

### project_id
- Unique IDs: 1
- Top 5 concentration: 100.0%
- Top 10 concentration: 100.0%
- Top 20 concentration: 100.0%
| project_id   |   transaction_count |   total_amount |   median_amount |   category_count |
|:-------------|--------------------:|---------------:|----------------:|-----------------:|
| <missing>    |                1169 |         700806 |          138.06 |               16 |

### property_id
- Unique IDs: 28
- Top 5 concentration: 53.8%
- Top 10 concentration: 76.4%
- Top 20 concentration: 98.4%
| property_id            |   transaction_count |   total_amount |   median_amount |   category_count |
|:-----------------------|--------------------:|---------------:|----------------:|-----------------:|
| prop_1103_69th_ave     |                 218 |       162998   |         244.455 |                7 |
| prop_1327_piedmont_rd  |                 150 |        82756.8 |         156.895 |                8 |
| prop_20_laurel_rd      |                  95 |        43302.2 |         111.75  |                6 |
| prop_400_maraviya_blvd |                  85 |        68162.4 |         274.99  |                5 |
| prop_1076_alton_rd     |                  81 |        49297.8 |         127.45  |                8 |
| prop_113_kenwood_ave   |                  66 |        45177.8 |          63.12  |                6 |
| prop_1009_cazenovia_rd |                  62 |        49679.8 |         171.35  |                6 |
| prop_637_everest_rd    |                  51 |        25501   |          93.95  |                7 |
| prop_4480_englewood_rd |                  48 |        14150.7 |         120     |                7 |
| prop_455_palm_creek_pl |                  37 |        16195.8 |         114.42  |                5 |


Row-level random validation is optimistic when records from the same property or vendor appear in both train and validation sets. Grouped validation by property is feasible and should be preferred for model selection. `vendor_id` is diagnostic only unless the future workflow knows the vendor before estimating cost.

## Interaction and Non-Additivity Screening

| interaction                       |   unique_cells |   sufficient_cells_ge_10 |   sparse_cells_lt_3 |   base_cv_mae |   interaction_cv_mae | material_improvement   | decision       |
|:----------------------------------|---------------:|-------------------------:|--------------------:|--------------:|---------------------:|:-----------------------|:---------------|
| service_category_x_region_zone_id |             35 |                       14 |                  10 |       442.323 |              442.283 | False                  | do not add now |
| service_category_x_property_type  |             16 |                        8 |                   1 |       442.323 |              441.353 | False                  | do not add now |
| service_category_x_cost_unit      |             16 |                        8 |                   1 |       442.323 |              441.353 | False                  | do not add now |
| sub_category_x_region_zone_id     |             59 |                       19 |                  21 |       442.323 |              416.479 | True                   | test next      |
| property_type_x_region_zone_id    |              4 |                        3 |                   0 |       442.323 |              442.339 | False                  | do not add now |

Interactions may matter, especially category by region, but sparse cells make unrestricted interaction models risky. Add interactions only when cross-validated error improves materially and supported cells are sufficient.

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

Flexible models are exploratory benchmarks only. They should not be selected solely on random split error because grouped validation can reveal cluster overfitting.

## Uncertainty and Prediction Bands

Empirical interval rows generated: 50. Current sample size supports global or service-category residual bands better than fine region/category intervals. MVP outputs should eventually show low/expected/high estimates rather than only point predictions.

## Required Limitation Language

The current analysis is exploratory. It does not train a production machine-learning model, does not infer causal cost drivers, does not validate final regional pricing zones, and does not create a customer-facing pricing engine. Any model recommendations are provisional and must be validated using out-of-sample prediction error, grouped validation where appropriate, and human review from people familiar with renovation pricing and RealBooks business requirements.

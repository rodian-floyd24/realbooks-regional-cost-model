# Conformal interval challengers

The point-estimator specification is held fixed. Interval comparisons do not
constitute point-model improvement. All internal folds contain complete
properties, and the tracked membership file contains only hashed property
identifiers.

## Overall results

| method                                           | split                      | configuration                                  |    n |   coverage |   mean_interval_width |   median_interval_width |   median_interval_to_point |   interval_warning_rate |   undercoverage_severity |   upper_tail_interval_miss_rate |
|:-------------------------------------------------|:---------------------------|:-----------------------------------------------|-----:|-----------:|----------------------:|------------------------:|---------------------------:|------------------------:|-------------------------:|--------------------------------:|
| current_log_split_conformal                      | property_held_out          | production_specification                       | 1202 |     0.9176 |              2952.85  |                 907.89  |                     7.9707 |                  0.9551 |                  85.4685 |                          0.2479 |
| repeated_property_grouped_split_conformal        | property_held_out          | seed=20260723;policy=global                    | 1202 |     0.8827 |              2765.56  |                 754.489 |                     7.5731 |                  1      |                  97.8439 |                          0.2727 |
| tier_aware_grouped_split_conformal               | property_held_out          | seed=20260723;policy=supported_vs_nonsupported | 1202 |     0.8785 |              3471.76  |                 664.081 |                     6.5739 |                  1      |                  89.6861 |                          0.2479 |
| property_grouped_cv_plus_signed_log              | property_held_out          | folds=5                                        | 1202 |     0.906  |              3446.96  |                 972.953 |                     9.2626 |                  1      |                  80.4152 |                          0.2479 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out          | complete_property_lopo                         | 1202 |     0.9027 |              3349.6   |                 923.011 |                     9.141  |                  1      |                  79.3529 |                          0.2562 |
| current_log_split_conformal                      | zip_held_out_diagnostic    | production_specification                       | 1202 |     0.9301 |              3052.7   |                 993.641 |                     7.0974 |                  1      |                  96.1154 |                          0.3223 |
| repeated_property_grouped_split_conformal        | zip_held_out_diagnostic    | seed=20260723;policy=global                    | 1202 |     0.9151 |              2980.86  |                 926.217 |                     8.8211 |                  1      |                  86.4331 |                          0.3223 |
| tier_aware_grouped_split_conformal               | zip_held_out_diagnostic    | seed=20260723;policy=supported_vs_nonsupported | 1202 |     0.9077 |              3753.58  |                1516.8   |                     9.6383 |                  1      |                  64.1945 |                          0.2562 |
| property_grouped_cv_plus_signed_log              | zip_held_out_diagnostic    | folds=5                                        | 1202 |     0.901  |              3279.6   |                 988.89  |                     9.1537 |                  1      |                  88.5377 |                          0.3058 |
| current_log_split_conformal                      | future_time                | production_specification                       |  239 |     0.9372 |              3882.84  |                1091.44  |                    10.2056 |                  1      |                  56.9782 |                          0.1667 |
| repeated_property_grouped_split_conformal        | future_time                | seed=20260723;policy=global                    |  239 |     0.9205 |              3131.71  |                1469.88  |                    12.249  |                  1      |                  47.4998 |                          0.125  |
| tier_aware_grouped_split_conformal               | future_time                | seed=20260723;policy=supported_vs_nonsupported |  239 |     0.9038 |              3280.17  |                1266.24  |                    10.552  |                  1      |                  52.0966 |                          0.1667 |
| property_grouped_cv_plus_signed_log              | future_time                | folds=5                                        |  239 |     0.9079 |              2569.46  |                1019.07  |                     8.5302 |                  1      |                  54.6638 |                          0.1667 |
| current_log_split_conformal                      | source_held_out_diagnostic | production_specification                       |   33 |     0.7273 |               773.883 |                 773.883 |                     6.4474 |                  1      |                   9.3951 |                          0.25   |
| repeated_property_grouped_split_conformal        | source_held_out_diagnostic | seed=20260723;policy=global                    |   33 |     0.8485 |               666.157 |                 666.157 |                     5.2654 |                  1      |                  11.0936 |                          0.5    |
| tier_aware_grouped_split_conformal               | source_held_out_diagnostic | seed=20260723;policy=supported_vs_nonsupported |   33 |     0.9697 |               935.702 |                 935.702 |                     7.396  |                  1      |                   2.7883 |                          0.25   |
| property_grouped_cv_plus_signed_log              | source_held_out_diagnostic | folds=5                                        |   33 |     0.8485 |              1367.18  |                1367.18  |                    11.3931 |                  1      |                   1.4496 |                          0      |

## Natural evidence-tier results

| method                                           | split             | configuration                                  | group                        |   n |   unique_properties |   coverage |   median_interval_width |   median_interval_to_point |   underestimation_rate |
|:-------------------------------------------------|:------------------|:-----------------------------------------------|:-----------------------------|----:|--------------------:|-----------:|------------------------:|---------------------------:|-----------------------:|
| current_log_split_conformal                      | property_held_out | production_specification                       | global_fallback              |  38 |                   4 |     0.6316 |                 914.113 |                     6.5294 |                 0.6316 |
| current_log_split_conformal                      | property_held_out | production_specification                       | parent_category_fallback     |  81 |                  26 |     0.9383 |                1822.66  |                     6.6883 |                 0.4321 |
| current_log_split_conformal                      | property_held_out | production_specification                       | partially_pooled_subcategory | 198 |                  26 |     0.8939 |                2752.1   |                     6.5294 |                 0.399  |
| current_log_split_conformal                      | property_held_out | production_specification                       | supported_subcategory        | 885 |                  22 |     0.9333 |                 907.89  |                     9.0196 |                 0.4124 |
| tier_aware_grouped_split_conformal               | property_held_out | seed=20260723;policy=supported_vs_nonsupported | global_fallback              |  33 |                   2 |     0.6364 |                 996.716 |                     7.1856 |                 0.6061 |
| tier_aware_grouped_split_conformal               | property_held_out | seed=20260723;policy=supported_vs_nonsupported | parent_category_fallback     |  80 |                  26 |     0.9375 |                2268.14  |                     7.7774 |                 0.425  |
| tier_aware_grouped_split_conformal               | property_held_out | seed=20260723;policy=supported_vs_nonsupported | partially_pooled_subcategory | 204 |                  26 |     0.8873 |                4203.4   |                     7.7774 |                 0.4216 |
| tier_aware_grouped_split_conformal               | property_held_out | seed=20260723;policy=supported_vs_nonsupported | supported_subcategory        | 885 |                  22 |     0.8802 |                 604.2   |                     6.5739 |                 0.4226 |
| property_grouped_cv_plus_signed_log              | property_held_out | folds=5                                        | global_fallback              |  33 |                   2 |     0.6667 |                1011.42  |                     8.4285 |                 0.6061 |
| property_grouped_cv_plus_signed_log              | property_held_out | folds=5                                        | parent_category_fallback     |  78 |                  25 |     0.9231 |                2557.42  |                     9.3731 |                 0.4103 |
| property_grouped_cv_plus_signed_log              | property_held_out | folds=5                                        | partially_pooled_subcategory | 206 |                  26 |     0.8689 |                3495.21  |                     8.6238 |                 0.4126 |
| property_grouped_cv_plus_signed_log              | property_held_out | folds=5                                        | supported_subcategory        | 885 |                  22 |     0.922  |                 843.722 |                     9.3157 |                 0.4328 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out | complete_property_lopo                         | global_fallback              |  33 |                   2 |     0.6364 |                 935.568 |                     7.7964 |                 0.6061 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out | complete_property_lopo                         | parent_category_fallback     |  78 |                  25 |     0.9103 |                2461.93  |                     9.3575 |                 0.4103 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out | complete_property_lopo                         | partially_pooled_subcategory | 206 |                  26 |     0.8641 |                3786.6   |                     8.7156 |                 0.4126 |
| leave_one_property_out_jackknife_plus_signed_log | property_held_out | complete_property_lopo                         | supported_subcategory        | 885 |                  22 |     0.9209 |                 843.84  |                     9.3349 |                 0.4328 |

`property_grouped_cv_plus_signed_log` and the LOPO variant are empirical
grouped CV+/Jackknife+ research constructions on log cost. Exchangeability
across properties, time, metros, and source cohorts is not established; 90%
marginal coverage is not conditional coverage for every scope or request.
Tier pools below 30 rows or
3 properties fall back to the shared
global calibration pool rather than estimating an unstable tail quantile.

Research context: [Barber et al., *Predictive Inference with the
Jackknife+*](https://projecteuclid.org/journals/annals-of-statistics/volume-49/issue-1/Predictive-inference-with-the-jackknife/10.1214/20-AOS1965.full);
[Hjort et al., clustered conformal prediction](https://proceedings.mlr.press/v230/hjort24a.html).

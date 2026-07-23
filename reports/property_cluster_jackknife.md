# Property-cluster delete-one jackknife

Status: `DIAGNOSTIC_APPROVED`. Every fit omits all rows from one property,
reruns training-only shrinkage selection, refits the exact point/calibrator
pair, and recomputes grouped validation. Property identifiers below are
stable SHA-256 prefixes; no address-derived identifiers are exposed.

| metric                                |   full_data_estimate |   jackknife_mean |   jackknife_bias |   jackknife_standard_error |   minimum |   maximum | sign_changes   |
|:--------------------------------------|---------------------:|-----------------:|-----------------:|---------------------------:|----------:|----------:|:---------------|
| incumbent_mae                         |             419.455  |         422.507  |          82.3779 |                    51.7353 |  384.444  |  436.946  | False          |
| incumbent_coverage                    |               0.9176 |           0.9173 |          -0.008  |                     0.0482 |    0.888  |    0.9311 | False          |
| incumbent_mean_interval_width         |            2952.85   |        3044.08   |        2463.37   |                  1167.1    | 2538.19   | 3470.6    | False          |
| category_specific_minus_incumbent_mae |               0.3429 |          -1.0698 |         -38.1404 |                     8.7783 |   -4.8423 |    2.7801 | True           |
| incumbent_minus_category_mae          |             -18.6746 |         -16.3789 |          61.9835 |                    22.7845 |  -26.1185 |   -5.991  | False          |
| selected_strength                     |               2      |           1.5357 |         -12.5357 |                     9.6133 |    0.25   |   10      | False          |
| general_contractor_point              |            1594.21   |        1600.29   |         164.061  |                   304.234  | 1497.22   | 1888.28   | False          |

## Most influential property clusters for incumbent MAE

| omitted_property_hash   |   n_rows_retained |   incumbent_mae |   incumbent_minus_category_mae |   selected_strength |   influence |
|:------------------------|------------------:|----------------:|-------------------------------:|--------------------:|------------:|
| cb788daa40d8            |               982 |         384.444 |                       -26.1185 |                 0.5 |     35.0114 |
| a9d9ea839d7f            |              1170 |         436.946 |                       -13.8082 |                 1   |     17.4903 |
| 6a5c8dbcfeb5            |              1106 |         435.693 |                       -19.3285 |                 1   |     16.2374 |
| 66f337f3de7f            |              1174 |         434.55  |                       -11.667  |                 1   |     15.0945 |
| 1cc320e9c3e5            |              1121 |         433.882 |                        -5.991  |                10   |     14.4261 |

The paired comparison is challenger-minus-incumbent (or
incumbent-minus-category) within the same omitted-property sample. Promotion
is not inferred by comparing two unrelated confidence intervals.

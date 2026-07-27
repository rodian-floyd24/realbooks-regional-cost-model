# Property-cluster bootstrap

Status: `DIAGNOSTIC_APPROVED`. 100 deterministic replicates
sampled all 28 property draws with
replacement and evaluated on complete out-of-bag properties. All rows within
each selected property were retained; individual rows were never sampled.

| metric                          |   replicates |      mean |    median |   percentile_2_5 |   percentile_97_5 |
|:--------------------------------|-------------:|----------:|----------:|-----------------:|------------------:|
| selected_strength               |          100 |    7.065  |    2      |           0.25   |           25      |
| incumbent_mae                   |          100 |  419.359  |  415.094  |         303.001  |          535.588  |
| incumbent_median_absolute_error |          100 |   71.2498 |   71.3781 |          53.1701 |           91.4248 |
| incumbent_underestimation_rate  |          100 |    0.4228 |    0.4298 |           0.2936 |            0.5335 |
| incumbent_high_cost_tail_mae    |          100 | 2465.93   | 2432.07   |        1589.13   |         3503.83   |
| incumbent_coverage              |          100 |    0.8878 |    0.8993 |           0.7644 |            0.9558 |
| incumbent_mean_interval_width   |          100 | 3151.85   | 2769.34   |        1509.63   |         7289.04   |
| incumbent_median_interval_width |          100 | 1687.15   |  907.89   |         367.236  |         8794.3    |
| incumbent_minus_category_mae    |          100 |  -16.3906 |  -17.5226 |         -44.4424 |           21.4101 |

Percentile intervals are descriptive stability intervals. BCa intervals are
not reported because 28 independent clusters do not support the appearance of
high numerical precision and the delete-one acceleration can be unstable.

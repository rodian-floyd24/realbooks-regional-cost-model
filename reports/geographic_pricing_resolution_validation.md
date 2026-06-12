# Geographic Pricing Resolution Validation

## Executive Summary

Current geographic methods remain provisional because they do not yet outperform the service-category baseline on holdout error.

## Dataset Summary

{
  "row_count": 1169,
  "service_category_count": 16
}

## Strategy Comparison Table

| strategy                       |     mae |   median_absolute_error |    rmse |    mape |   coverage_rate |   average_support_count |   warning_frequency | selected_geo_level_distribution     |
|:-------------------------------|--------:|------------------------:|--------:|--------:|----------------:|------------------------:|--------------------:|:------------------------------------|
| service_category_baseline_only | 436.859 |                  75.935 | 1203.59 | 185.884 |               1 |                 320.496 |          0          | {'service_category_baseline': 1169} |
| zip_median                     | 451.306 |                  79.055 | 1259.87 | 198.198 |               1 |                 121.671 |          0.00598802 | {'zip': 1169}                       |
| nearest_zip_inheritance        | 451.306 |                  79.055 | 1259.87 | 198.198 |               1 |                 121.671 |          0.00598802 | {'nearest_zip': 1169}               |
| credibility_weighted_hierarchy | 451.306 |                  79.055 | 1259.87 | 198.198 |               1 |                 121.671 |          0.00598802 | {'zip': 1169}                       |

## Best-Performing Strategy

service_category_baseline_only

## Holdout Error Questions

| question                                              | strategy                       |     mae | answer                        |
|:------------------------------------------------------|:-------------------------------|--------:|:------------------------------|
| Does ZIP-level geography improve holdout error?       | zip_median                     | 451.306 | does not improve baseline MAE |
| Does zone-level geography improve holdout error?      | zone_median                    | nan     | not evaluated                 |
| Does county-level geography improve holdout error?    | county_median                  | nan     | not evaluated                 |
| Does CBSA-level geography improve holdout error?      | cbsa_median                    | nan     | not evaluated                 |
| Does nearest-ZIP inheritance improve or worsen error? | nearest_zip_inheritance        | 451.306 | does not improve baseline MAE |
| Does credibility weighting improve or worsen error?   | credibility_weighted_hierarchy | 451.306 | does not improve baseline MAE |

## Primary Method Right Now

Primary method should remain service-category baseline until geography improves holdout error.

## Provisional Methods

zip_median, nearest_zip_inheritance, credibility_weighted_hierarchy

## Support-Count Thresholds Used

- ZIP: 10
- Zone: 15
- County: 20
- CBSA: 25
- State: 30

## Cases Where Geography Helps

Review rows where geographic strategies reduce absolute error versus service-category baseline.

## Cases Where Geography Hurts

Review rows where geographic strategies increase absolute error versus service-category baseline.

## Sparse-ZIP Inheritance Diagnostics

Nearest-ZIP inheritance must remain explicitly tagged as inherited, not direct local evidence.

## Warning Distribution

| strategy                       |   warning_frequency |
|:-------------------------------|--------------------:|
| service_category_baseline_only |          0          |
| zip_median                     |          0.00598802 |
| nearest_zip_inheritance        |          0.00598802 |
| credibility_weighted_hierarchy |          0.00598802 |

## Recommendation

Current geographic methods remain provisional because they do not yet outperform the service-category baseline on holdout error.

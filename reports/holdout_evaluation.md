# Property / Vendor / Time Held-Out Evaluation (K5 transactions)

Dataset: `data/processed/k5_2023_historical_transactions_cleaned.csv` (1169 priced rows). Estimator: RandomForest on `log1p(amount)`. CIs: 2000× paired cluster bootstrap (property/vendor clusters; the time scheme clusters by property).

## Holdout results

| scheme   | arm      |   n_eval |    mae |   mae_ci_low |   mae_ci_high |   delta_vs_baseline |   delta_ci_low |   delta_ci_high | credible_improvement   |
|:---------|:---------|---------:|-------:|-------------:|--------------:|--------------------:|---------------:|----------------:|:-----------------------|
| property | baseline |     1169 | 445.97 |       358.83 |        516.96 |                0    |           0    |            0    | False                  |
| property | bls      |     1169 | 445.95 |       358.79 |        516.92 |               -0.03 |          -0.06 |           -0    | False                  |
| property | zhvi     |     1169 | 502.12 |       408.57 |        599.88 |               56.14 |          17.34 |          115.16 | False                  |
| property | bls_zhvi |     1169 | 502.11 |       408.54 |        599.94 |               56.14 |          17.33 |          115.3  | False                  |
| vendor   | baseline |     1169 | 470.41 |       314.97 |        830.04 |                0    |           0    |            0    | False                  |
| vendor   | bls      |     1169 | 470.4  |       314.96 |        830.05 |               -0.01 |          -0.03 |            0.01 | False                  |
| vendor   | zhvi     |     1169 | 598.75 |       384.91 |       1093.4  |              128.35 |          46.99 |          332.36 | False                  |
| vendor   | bls_zhvi |     1169 | 598.84 |       385.14 |       1093.55 |              128.43 |          46.91 |          332.28 | False                  |
| time     | baseline |      970 | 442.5  |       368.75 |        522.22 |                0    |           0    |            0    | False                  |
| time     | bls      |      970 | 442.49 |       368.75 |        522.19 |               -0.01 |          -0.03 |            0    | False                  |
| time     | zhvi     |      970 | 540.88 |       442.1  |        658.96 |               98.38 |          34.54 |          178.99 | False                  |
| time     | bls_zhvi |      970 | 541.16 |       442.26 |        659.16 |               98.66 |          34.84 |          179.39 | False                  |

## BLS labor-index coverage on K5

|   rows |   bls_observed |   bls_imputed |   pct_observed |
|-------:|---------------:|--------------:|---------------:|
|   1169 |              5 |          1164 |            0.4 |

K5's `service_category` is an accounting taxonomy, so the trade crosswalk maps few rows and the BLS arm is effectively the baseline here. These holdouts therefore primarily test the ZHVI covariate's generalization across properties, vendors, and time; the trade-specific BLS test lives in `external_feature_ablation` on the modeling dataset.

## Reading the result

No arm shows a credible (CI entirely below zero) MAE improvement over baseline under property-, vendor-, or time-held-out validation. This reinforces the paid-source gate: external geography has not yet earned promotion, so RSMeans/Xactware evaluation remains deferred.

# Temporal normalization experiment

Status: `PREFERRED_FUTURE_TIME_EXPERIMENT`, currently
`BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX`.

All 1,202 outcomes fall between 2022-09-19 and
2023-12-31. The available materials series is annual and rebased to
2023, while the labor series is 2025 data collected in 2026. Therefore there
is no eligible within-2023 request-time mechanism variation to estimate or
select a labor share. Applying constant 2023=1 indexes is a mathematical
no-op, shown below, not evidence of improvement.

|   labor_share | eligible_labor_index   | eligible_material_index   | identifiable_cross_time_variation   | normalized_equals_nominal   |   future_time_mae_delta | status                                    |
|--------------:|:-----------------------|:--------------------------|:------------------------------------|:----------------------------|------------------------:|:------------------------------------------|
|          0    | False                  | False                     | False                               | True                        |                       0 | BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX |
|          0.25 | False                  | False                     | False                               | True                        |                       0 | BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX |
|          0.5  | False                  | False                     | False                               | True                        |                       0 | BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX |
|          0.75 | False                  | False                     | False                               | True                        |                       0 | BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX |
|          1    | False                  | False                     | False                               | True                        |                       0 | BLOCKED_NO_VINTAGE_SAFE_WITHIN_YEAR_INDEX |

Nominal canonical outcomes were not overwritten. Historical-as-of prediction
and current-dollar restatement remain separate artifact lanes.

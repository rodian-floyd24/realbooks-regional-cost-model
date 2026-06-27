# External Feature Ablation: Free-Source Geography

Dataset: `data/processed/modeling_dataset.csv` (1375 priced rows, grouped by `project_id`). Estimator: RandomForest on `log1p(observed_cost)`, GroupKFold (5 folds). CIs: 2000× paired cluster bootstrap over `project_id` groups.

## Held-out MAE by arm

| arm      |     mae |   mae_ci_low |   mae_ci_high |   delta_vs_baseline |   delta_ci_low |   delta_ci_high | credible_improvement   | promoted   |
|:---------|--------:|-------------:|--------------:|--------------------:|---------------:|----------------:|:-----------------------|:-----------|
| baseline | 2735.26 |      2392.99 |       3084.33 |                0    |           0    |            0    | False                  | False      |
| bls      | 2745.73 |      2403.91 |       3095.51 |               10.47 |           1.37 |           19.99 | False                  | False      |
| zhvi     | 3162.24 |      2814.65 |       3535.08 |              426.98 |         335.93 |          534.96 | False                  | False      |
| bls_zhvi | 3153.48 |      2800.21 |       3521.31 |              418.22 |         328.25 |          524.98 | False                  | False      |

## Promotion decisions

### `bls` — DO NOT PROMOTE
- MAE improvement is not credible (delta CI includes 0 or is positive).
- No category deteriorates beyond tolerance.

### `zhvi` — DO NOT PROMOTE
- MAE improvement is not credible (delta CI includes 0 or is positive).
- Per-category deterioration: drywall_install (dense): 2,047->2,246; flooring_install (dense): 2,396->2,563; hvac_replacement (dense): 4,411->5,584; painting (dense): 2,519->2,795; plumbing_repair (dense): 2,269->2,562.

### `bls_zhvi` — DO NOT PROMOTE
- MAE improvement is not credible (delta CI includes 0 or is positive).
- Per-category deterioration: drywall_install (dense): 2,047->2,259; flooring_install (dense): 2,396->2,523; hvac_replacement (dense): 4,411->5,531; painting (dense): 2,519->2,801; plumbing_repair (dense): 2,269->2,589.

## Decision: evaluate paid sources (RSMeans / Xactware)?

**Not yet — do not spend on RSMeans/Xactware.** No free-source geographic feature produced a credible held-out MAE improvement without category regressions. Better geography has not yet been shown to materially help on this dataset, so paid finer geography is not justified until (a) the BLS SW-FL labor coverage is completed and (b) more geographically diverse observed transactions are available.

## Status & caveats

- **Implementation complete; BLS validation pending.** The six-metro OEWS pull (2025 release) is done; the only imputed BLS rows are those with no ZIP (see `reports/bls_coverage.md`). Pending validation: independent confirmation of the OEWS values and a re-test once more geographically diverse observed transactions exist.
- ZHVI is used only as a capped, time-aligned contextual covariate, never as a multiplier or target.
- Observed rows span few metros, so geographic contrast is limited by the data, not only by the features.

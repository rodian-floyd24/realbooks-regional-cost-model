# Reliable Cost-Estimation Loop Stage 3 Report

## STAGE 3 - Honest baseline - GREEN

Plan: Fit two baselines on `log(cost)` using training-fold data only: a scope median and an elastic-net model. Evaluate both under random, property-held-out, vendor-held-out, time-held-out, and spatial metro-held-out splits. Report MAE, MASE, log-MAE, bootstrap 95% CIs, and the random-vs-hard-split optimism gap.

What changed:

- Added `src/realbooks_cost_model/evaluation/stage3_honest_baseline.py`.
- Added `scripts/run_stage3_honest_baseline.py`.
- Added `tests/test_stage3_honest_baseline.py`.

Acceptance results:

- MAE + MASE reported for all split regimes with bootstrap CIs - PASS. `outputs/reports/stage3_honest_baseline_summary.md` reports MAE, MASE, log-MAE, and 95% bootstrap CIs for both models across all five modes.
- MAPE absent - PASS. Stage 3 metrics/report do not emit MAPE.
- Two baselines fit on `log(cost)` - PASS. `log_scope_median` and `elastic_net_log` are trained on log target using training-fold data only.
- Grouped, spatial, and temporal splits run - PASS. Modes: `random_80_20`, `property_held_out`, `vendor_held_out`, `time_held_out`, and `spatial_metro_held_out`.
- Random-vs-grouped-vs-spatial gap reported and interpreted - PASS. Random evaluation is optimistic. The log-scope median optimism gaps are property +7.9093, vendor +45.6794, time +73.8691, and spatial +92.5660 MAE.
- Baseline metrics checkpointed as Stage 4 promotion floor - PASS. The conservative promotion floor is the log-scope median hard-split performance: property MAE 431.6536, vendor 469.4237, time 497.6133, spatial 516.3102.
- Acceptance tests - PASS. `PYTHONPATH=src pytest -q tests/test_stage3_honest_baseline.py tests/test_stage1_baseline.py tests/test_modeling_contract.py` returned 32 passed.

Baseline evidence:

- `log_scope_median` beats `elastic_net_log` on every hard split.
- Elastic net hard-split MAE: property 445.6213, vendor 475.6184, time 500.7797, spatial 571.7859.
- Log-scope median hard-split MAE: property 431.6536, vendor 469.4237, time 497.6133, spatial 516.3102.

Self-corrections:

1. Root cause: the synthetic Stage 3 test fixture assigned multiple ZIPs to the same synthetic property, violating the existing asset-derived geography contract. Fix: made ZIP a deterministic property-level attribute in the fixture.

REVIEW flags raised:

- Spatial metro-held-out is much harder than random, especially for elastic net (+135.1577 MAE) and log-scope median (+92.5660 MAE). Prior random-only accuracy would be leakage/coverage optimistic.
- Elastic net did not beat the simpler log-scope median. Stage 4 should not advance any primary model that only wins on random splits.

DECISIONS made:

- Spatial-block validation uses `metro_area` grouped holdout. This is the available spatial block key in the canonical frame and is stricter than ZIP-only random leakage checks.

Re-evaluation triggers recorded:

- Re-run Stage 3 when materially more multi-metro mass arrives; the spatial holdout is currently dominated by one metro plus sparse secondary metros.

Checkpoint commit: `Stage 3: add honest log baselines`.


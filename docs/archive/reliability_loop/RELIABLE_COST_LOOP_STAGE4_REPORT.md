# Reliable Cost-Estimation Loop Stage 4 Report

## STAGE 4 - Primary model - BLOCKER / NOT PROMOTED

Plan: Add a real LightGBM primary-model evaluator rather than substituting a different sklearn model. Train a median quantile LightGBM model on `log(cost)`, using disciplined one-hot categorical encoding and only load-bearing numeric mechanism features. Compare directly against the Stage 3 log-scope median floor under the same random/property/vendor/time/spatial splits.

What changed:

- Added `lightgbm>=4.0` to `requirements.txt` and `pyproject.toml`.
- Added `src/realbooks_cost_model/evaluation/stage4_lightgbm_primary.py`.
- Added `scripts/run_stage4_lightgbm_primary.py`.
- Added `tests/test_stage4_lightgbm_primary.py`.

Acceptance results:

- LightGBM model trains and evaluates under the Stage 3 split set - PASS. Modes: `random_80_20`, `property_held_out`, `vendor_held_out`, `time_held_out`, `spatial_metro_held_out`.
- Disciplined categorical encoding - PASS. Categorical estimate-time features are one-hot encoded. Load-bearing numeric indices are passed through; `material_cost_index` is excluded because Stage 2 classified it `NON_LOAD_BEARING`.
- Feature outputs not treated as causal - PASS. The report contains only predictive metrics and promotion status, no causal feature-importance claims.
- Spatial/temporal degradation reported - PASS. Time and spatial metrics are reported separately.
- Beats Stage 3 baseline on MASE under hard splits by pre-registered margin - FAIL. Required average hard-split MASE improvement: `+2.00%`. Observed average hard-split MASE improvement: `-2.67%`. Hard splits improved: 0/4.
- Acceptance tests - PASS. `PYTHONPATH=src pytest -q tests/test_stage4_lightgbm_primary.py tests/test_stage3_honest_baseline.py tests/test_stage2_contract_hardening.py` returned 13 passed.

Deciding evidence:

| mode | baseline MASE | LightGBM MASE | improvement pct |
|---|---:|---:|---:|
| property-held-out | 0.8309 | 0.8423 | -1.37% |
| vendor-held-out | 0.9036 | 0.9427 | -4.32% |
| time-held-out | 0.9053 | 0.9389 | -3.70% |
| spatial-metro-held-out | 0.9939 | 1.0066 | -1.28% |

Self-corrections:

1. Root cause: the initial Stage 4 synthetic fixture used metro labels that did not resolve through the OEWS lookup, causing the labor index to fall back to 1.0 and fail the mechanism guard. Fix: changed the fixture to use real Florida metro names.

REVIEW flags raised:

- The 2% hard-split MASE promotion margin is a judgment-call threshold, set before interpreting the LightGBM result. The model missed it by moving in the wrong direction, not by falling slightly short.
- Tuning after seeing this miss would be threshold/model shopping unless tied to a new data finding. The honest action is to hold the gate.

DECISIONS made:

- Original criterion: primary model promotes only if it materially beats the Stage 3 baseline under grouped/hard splits.
- Finding: LightGBM is worse than the log-scope median in every hard split and also worse on random split.
- Decision: Stage 4 is `BLOCKER / NOT PROMOTED`. The scope median remains the current winner and downstream stages that require a promoted primary model are not eligible.

Re-evaluation triggers recorded:

- Re-run Stage 4 only after adding materially better pre-prediction scope/property features or materially more multi-metro/multi-scope transaction mass. Do not rerun just to tune around this failed gate.

Checkpoint commit: not a green checkpoint; blocker record committed as `Stage 4: evaluate LightGBM promotion gate`.


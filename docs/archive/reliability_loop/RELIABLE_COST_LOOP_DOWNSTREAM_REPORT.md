# Reliable Cost-Estimation Loop Downstream Report

## STAGE 5 - Conformal calibration + time-aware recalibration - SKIPPED / PRECONDITION_NOT_MET

Plan: Check entry precondition after Stage 4. Do not build calibrated intervals around a model that failed promotion.

What changed: No code changes.

Acceptance results: NOT RUN. Entry requires Stage 4 green; Stage 4 is `BLOCKER / NOT PROMOTED`.

Self-corrections: 0.

REVIEW flags raised: The existing legacy interval artifacts remain historical evidence, but the v2 Stage 5 path did not run.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-enter Stage 5 only after a primary model clears Stage 4 under hard splits.

Checkpoint commit: not applicable.

## STAGE 6 - Benchmark fusion - SKIPPED / PRECONDITION_NOT_MET

Plan: Check entry precondition after Stage 5.

What changed: No code changes.

Acceptance results: NOT RUN. Entry requires Stage 5 green; Stage 5 is skipped because Stage 4 did not promote.

Self-corrections: 0.

REVIEW flags raised: Existing legacy Stage 4 benchmark-fusion evidence remains in the repo, but the v2 Stage 6 path did not run.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-enter Stage 6 only after Stage 5 calibrated intervals exist for a promoted primary model.

Checkpoint commit: not applicable.

## STAGE 7 - Geography interaction test - HALT/PRECONDITION

Plan: Check the hard re-evaluation trigger without rerunning the known-underpowered interaction test.

What changed: No code changes.

Acceptance results:

- >=150 labor-intensive rows across >=3 Florida metros - FAIL. Labor-like rows are concentrated in North Port-Sarasota-Bradenton; Punta Gorda has only sparse rows. The data still does not provide three independent metro markets with >=150 qualified labor-intensive rows each.
- `material_cost_index` replaced with a metro-resolved non-seed series - FAIL. Stage 2 classifies `material_cost_index` as `NON_LOAD_BEARING`; it remains a provisional national temporal seed.
- Interaction test rerun - NOT RUN by design. The prompt explicitly forbids rerunning an underpowered test before the trigger is met.

Self-corrections: 0.

REVIEW flags raised: Current data remains unsuitable for adjudicating geography-through-labor. This is not evidence that geography is weak.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-run Stage 7 only when >=150 qualified labor-intensive rows exist in each of >=3 distinct Florida metros and the material index has been replaced with a richer BLS material series.

Checkpoint commit: not applicable.

## STAGE 8 - Explanation diagnostics - SKIPPED / PRECONDITION_NOT_MET

Plan: Check entry precondition after Stage 7.

What changed: No code changes.

Acceptance results: NOT RUN. Entry requires Stage 7 green with `INTERACTION_SUPPORTED`; Stage 7 precondition is not met.

Self-corrections: 0.

REVIEW flags raised: Do not generate SHAP/ALE/GWR narratives for an interaction the data cannot establish.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-enter only after a future Stage 7 returns `INTERACTION_SUPPORTED`.

Checkpoint commit: not applicable.

## STAGE 9 - Productionize reliability - SKIPPED / PRECONDITION_NOT_MET

Plan: Check optional productionization entry condition.

What changed: No code changes.

Acceptance results: NOT RUN. Entry requires Stages 1-6 green; Stage 4 blocked and Stages 5-6 skipped.

Self-corrections: 0.

REVIEW flags raised: No model registry/shadow-mode productionization should be built for a non-promoted primary model.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-enter only when Stages 1-6 are green.

Checkpoint commit: not applicable.

## STAGE 10 - Streamlit demo update - BLOCKED / PRECONDITION_NOT_MET

Plan: Check terminal demo entry condition.

What changed: No code changes.

Acceptance results: NOT RUN. Entry requires Stages 1-6 green and calibrated intervals/fusion. Stage 4 did not promote, Stage 5 did not calibrate, and Stage 6 did not run.

Self-corrections: 0.

REVIEW flags raised: The existing Streamlit demo remains usable for the current MVP, but the v2 terminal demo cannot honestly be updated to showcase a promoted primary model with calibrated intervals from this run.

DECISIONS made: None.

Re-evaluation triggers recorded: Re-enter Stage 10 only after Stages 1-6 are green.

Checkpoint commit: not applicable.


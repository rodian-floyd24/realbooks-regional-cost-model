# Reliable Cost-Estimation Loop Stage 2 Report

## STAGE 2 - Contract hardening - GREEN

Plan: Make the frame contract reviewable outside code, then encode the v2 prompt's "sourced != informative" rule as an explicit status on built index/mechanism features. Keep split-disjointness and per-cell evidence in pytest rather than burying it inside Pandera.

What changed:

- Added `docs/methodology/reliable_loop_data_contract.md` for reviewer-facing contract sign-off.
- Added `LOAD_BEARING` / `NON_LOAD_BEARING` informativeness statuses in `src/realbooks_cost_model/features/geography_mechanisms.py`.
- Added `classify_index_informativeness` and profile annotation based on within-scope variance evidence.
- Added informativeness fields to mechanism profile tables/reports.
- Added `tests/test_stage2_contract_hardening.py`.

Acceptance results:

- Pandera schema is a reviewable object - PASS. `modeling_contract.modeling_frame_schema()` remains the single declarative DataFrame schema object for the canonical modeling frame, with frame-wide checks for canonical date/flag, asset link/flag, asset-derived geography, and non-cost `job_size`.
- `# REVIEW:` judgment calls are surfaced - PASS. The reviewer-facing doc records the `project_id` gap, `job_size` line-count proxy, and non-load-bearing material index. Existing code comments also tag the mass and hand-mapping judgment calls.
- Informativeness check runs on all index features - PASS. Built mechanism profiles now carry `information_status`, `informative_group_count`, `overall_distinct_values`, `overall_variance`, and `variance_floor`.
- `material_cost_index` flagged non-load-bearing - PASS. It has 2 distinct values overall but only 1 informative scope cell, so it is `NON_LOAD_BEARING`.
- Demand pressure passes - PASS. `demand_pressure_index` has 7 distinct values and 12 informative scope cells, so it is `LOAD_BEARING`.
- Labor index classified explicitly - PASS. `labor_cost_index` has 7 distinct values and 3 informative scope cells, so it is `LOAD_BEARING`, but thin.
- Cross-frame disjointness + per-cell mass live in pytest - PASS. `tests/test_stage2_contract_hardening.py` checks disjointness through `grouped_validation.assert_group_disjoint`; Stage 0 mass is in `STAGE0_THRESHOLDS.md` and guarded by existing tests.
- Acceptance tests - PASS. `PYTHONPATH=src pytest -q tests/test_stage2_contract_hardening.py tests/test_stage5_geography_mechanisms.py tests/test_modeling_contract.py` returned 28 passed.

Self-corrections: 0.

REVIEW flags raised:

- Informativeness threshold is conservative: variance must clear `1e-8` in at least 3 scope cells. This prevents one sparse/off-year blip from making a sourced index load-bearing.
- `labor_cost_index` only clears the minimum with 3 informative scope cells; it is load-bearing for mechanism availability, not proof of a promoted geography effect.

DECISIONS made:

- Original criterion: every index/adjustment feature must clear a within-group variance floor or be flagged `NON_LOAD_BEARING`.
- Finding: actual measured informative cells are labor 3/17, material 1/17, demand 12/17.
- Decision: require at least 3 informative scope cells. This flags material as non-load-bearing while allowing labor/demand to remain available but explicitly thin. The rule is stricter than checking overall non-constant behavior.

Re-evaluation triggers recorded:

- Reclassify `material_cost_index` when the provisional PPI seed is replaced with a live, metro-resolved or otherwise materially richer BLS material series and/or when multi-year transaction mass increases.

Checkpoint commit: `Stage 2: harden contract informativeness`.


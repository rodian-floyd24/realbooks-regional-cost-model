# STAGE 2 — Provisional marginal intervals (scaffold only) — GREEN (2026-06-30)

Plan: Wrap the Stage-1 baseline in global split conformal for marginal coverage;
emit the §5 calibration artifact with every field populated; label everything
`provisional_marginal`; report coverage by scope_tier and job_size to *expose*
the blunt-instrument failure rather than hide it. No conditional claims (Stage 3).

What changed:
- `src/realbooks_cost_model/modeling/calibration_artifact.py` — `CalibrationArtifact`
  (all §5 fields + validation), `classify_exchangeability`, FAIL→`serves_silently`
  guard, `assert_all_section5_fields_present`.
- `src/realbooks_cost_model/modeling/provisional_intervals.py` — `conformal_quantile`,
  `fit_provisional_intervals` / `predict_intervals`, `empirical_coverage`,
  `coverage_by`, `run_stage2` / `write_stage2_report`. `INTERVAL_LABEL =
  "provisional_marginal"` stamped on every row + the artifact.
- `scripts/run_stage2_provisional_intervals.py` → report + `stage2_calibration_artifact.json`.
- `tests/test_stage2_provisional_intervals.py` — 12 acceptance tests.

Acceptance results (each criterion + the deciding number):
- **Global empirical coverage within tolerance of nominal** — **PASS**. Held-out
  test coverage **0.9136** vs nominal 0.90 (|Δ|=0.0136 ≤ 0.05 tolerance). Splits
  proper-train/calibration/test = 601/300/301.
- **Coverage reported by scope_tier and by job_size (to expose, not gate)** —
  **PASS**. Blunt-instrument signature present: job_size coverage **small 0.945 →
  medium 0.899 → large 0.890** with a ~flat global width (~$1,400) — over-covers
  cheap jobs, under-covers expensive ones. Per-scope_tier table emitted too.
- **Output + artifact carry `provisional_marginal`; nothing called conditionally
  reliable** — **PASS**. `interval_label` column == provisional_marginal on every
  row; `artifact.label` == provisional_marginal; a warning explicitly states the
  intervals are "NOT conditionally reliable."
- **Calibration artifact with all §5 fields populated** — **PASS**.
  `assert_all_section5_fields_present` green; grouping_strategy=global,
  coverage_level=0.90, n_calibration_rows=300, window 2022-09-20→2023-12-31,
  recent_vs_historical delta=+0.0127, exchangeability_flag=PASS, fallback_action set.

Full suite: **968 passed, 8 skipped**.

Self-corrections: none (green on first acceptance run).

REVIEW flags raised:
- Lower bound clamped at $0 (cost is non-negative); this slightly narrows
  intervals for cheap jobs but never widens beyond the conformal guarantee (§2.5).
- Drift fields are computed but informational at Stage 2 (flag=PASS); they become
  load-bearing in Stage 3.

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: none specific to Stage 2.

Checkpoint commit: pending (this report) — see git log for hash.

# STAGE 1 — Honest baseline under hard splits — GREEN (2026-06-30)

Plan: Build the dumb-but-honest median baseline (service_category → coarser tier →
benchmark-adjusted global) and evaluate it under the Stage-0-confirmed hard
splits (property / vendor / time held-out; NOT project — `project_id` empty).
Report the full metric stack + the random-vs-grouped optimism gap; pin seed +
feature_version. Reuse the existing split builders and metric helpers.

What changed:
- `src/realbooks_cost_model/evaluation/stage1_baseline.py` — `fit_baseline` /
  `predict_baseline` (fallback ladder), `stage1_metrics` (MAE $, MAE log-cost,
  median error, signed bias, underestimation rate, high-cost-tail miss rate),
  `deprecated_mape` (logged-warning secondary), `run_stage1` /
  `write_stage1_report`. Splits restricted to `gov.ACCEPTED_GROUPED_SPLITS`;
  builders reused from `grouped_validation` / `statistical_validation`.
- `scripts/run_stage1_baseline.py` → `outputs/reports/stage1_baseline_summary.md`.
- `tests/test_stage1_baseline.py` — 12 acceptance tests.

Acceptance results (each criterion + the number that decided it):
- **All accepted grouped/temporal splits implemented; no group spans a split** —
  **PASS**. property/vendor/time held-out run; `assert_group_disjoint` enforced and
  `test_no_group_spans_a_split` green; time split chronological
  (max(train) < min(test)). project-held-out documented not-run (data limit).
- **Metric stack computed & reported** — **PASS**. On the canonical frame (1,202
  rows): MAE $ random **423.71** → property **431.88** → vendor **469.28** → time
  **498.32**; signed bias ≈ **−$225…−$286** (baseline underestimates); high-cost-
  tail miss rate **0.95–1.00** (median baseline misses ~all upper-decile jobs).
- **MAPE deprecated-secondary only, with logged warning, not headline** — **PASS**.
  MAPE 276% on the hardest split, emitted as a warning; absent from the metric table.
- **Random-CV-vs-grouped-CV gap reported explicitly** — **PASS**. Optimism gap
  grows monotonically: property **+8.17**, vendor **+45.57**, time **+74.61**
  (random CV is optimistic / leaks entity+time structure).
- **Reproducible from pinned seed + feature_version** — **PASS**. seed=42,
  feature_version=`stage1-baseline.v1`; `test_reproducible_from_seed_and_feature_version`
  asserts identical re-runs.

Full suite: **956 passed, 8 skipped**.

Self-corrections: none (0 attempts; green on first acceptance run).

REVIEW flags raised:
- **Coarser-tier fallback is a documented no-op on this book**: the K5
  `service_category` vocabulary is an accounting taxonomy (repairs_maintenance,
  utilities, contractor_labor, …); only 3/17 categories map to the rehab
  crosswalk, so no defensible parent tier exists. The hook remains for a future
  real mapping; today the ladder degrades category → global. `# REVIEW:`.
- **Benchmark prior is a sanity bound, not a multiplier**: training data is
  already FL, so the Cost-To-Renovate FL prior (median ≈ $2,024) is carried for
  comparison only — applying it as a factor would double-count (§2.5).

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: revisit the coarse-tier no-op if/when a parent
taxonomy for the K5 expense categories is supplied.

Checkpoint commit: pending (this report) — see git log for hash.

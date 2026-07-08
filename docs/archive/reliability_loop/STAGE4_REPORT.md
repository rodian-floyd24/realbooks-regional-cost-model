# STAGE 4 — Benchmark fusion — GREEN (2026-06-30)

Plan: Integrate external benchmarks as priors / fallback bounds / reconciliation
layers (never training rows); blend by internal mass so benchmark pull decays as
internal data accrues; emit the internal-minus-benchmark residual series per
scope; keep the model runnable with benchmarks removed.

What changed:
- `src/realbooks_cost_model/modeling/benchmark_fusion.py` — `load_benchmark_priors`
  (FL state-level, refuses training-eligible rows), `assert_no_benchmark_in_training`
  (§3.5, column-based — no seed import), `fuse_estimate` (w=n/(n+25) credibility
  blend), `internal_minus_benchmark_residuals` (+ `reconciliation_flag`),
  `run_stage4` / `write_stage4_report`.
- `scripts/run_stage4_benchmark_fusion.py` (`--no-benchmarks` toggle) → report +
  residuals CSV.
- `tests/test_stage4_benchmark_fusion.py` — 12 acceptance tests.

Acceptance results (each criterion + deciding evidence):
- **No benchmark row enters the observed-training set (§3.5)** — **PASS**.
  `assert_no_benchmark_in_training` raises on any `evidence_role=external_seed_prior`
  / `cost_role∈{benchmark_prior,scope_structure_prior}` / `benchmark` source_type;
  `load_benchmark_priors` refuses `eligible_for_training_truth=True`.
- **Benchmark influence degrades gracefully with internal mass** — **PASS**.
  `w=n/(n+25)` is monotonic in n (fixture); on the real book, benchmark pull is
  **0.04 for repairs_maintenance (n=533)** vs **0.93 for fencing (n=2)**.
- **Internal-minus-benchmark residual series per scope** — **PASS**. Emitted for
  all 17 scopes with a `reconciliation_flag`.
- **Removing benchmarks still yields a runnable model** — **PASS**.
  `run_stage4(benchmark_path=None)` runs; fused == internal, benchmark_pull == 0.

Full suite: **993 passed, 8 skipped**.

Self-corrections: 1 acceptance-driven — the first cut imported the `seed` layer in
`assert_no_benchmark_in_training`, tripping the repo guardrail that canonical
`modeling/` must not import the additive seed package. Root cause: a redundant
row-wise `seed_roles` check duplicating the column-based guard. Fix: dropped the
import; the column-based check (matching the seed/provenance vocabulary) fully
covers §3.5. (Honoring the guardrail, not weakening it — §2.4.)

REVIEW flags raised (the central Stage-4 honest finding):
- **Scale-semantics mismatch.** The benchmark is a PROJECT-TOTAL renovation cost
  while K5 rows are LINE-ITEM expenses, so **11/17 scopes are flagged
  `review_scale_mismatch`** (e.g. `pool_service` $110/line vs `pool_spa` benchmark
  $41,400). The reconciliation residual series exists precisely to surface this;
  the blended point for thin scopes is therefore a bound / reconciliation signal,
  **not a production estimate**. `K5_TO_BENCHMARK_CATEGORY` must be curated (and the
  line-vs-project scale reconciled) before any production use. `# REVIEW:`.
- The benchmark→K5 taxonomy map covers only 6 obvious overlaps; the rest fall back
  to the global benchmark median.

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: revisit fusion once the benchmark taxonomy is
reconciled to line-item scale (turns the residual series from a mismatch detector
into a genuine local-vs-national price signal).

Checkpoint commit: pending (this report) — see git log for hash.

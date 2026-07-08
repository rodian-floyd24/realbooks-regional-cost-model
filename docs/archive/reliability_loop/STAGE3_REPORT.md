# STAGE 3 — Conditional & time-aware intervals (merged, mass-gated) — GREEN (2026-06-30)

Plan: Replace Stage-2's single global width with Mondrian (group-conditional)
split conformal that descends `global → scope_tier → scope_tier×job_size` only
where calibration mass clears the confirmed ≥50 gate (region OFF); choose the
window jointly with the grouping (expanding for conditional cells, rolling for
global); make the §5 drift fields load-bearing (a regime shift fires the
fallback); add a promotion-gating coverage regression vs a frozen historical
holdout, judged per-scope and per-job_size — not just global.

What changed:
- `src/realbooks_cost_model/modeling/conditional_intervals.py` —
  `ConditionalConformalModel` (mass-gated Mondrian fit, per-row pooled-upward
  prediction, `assert_joint_mass_gate`, `widen_for_fallback`),
  `assess_exchangeability` + `maybe_fire_fallback`, `evaluate_promotion`
  (PromotionDecision), `run_stage3` / `write_stage3_report`.
- `scripts/run_stage3_conditional_intervals.py` → report + `stage3_calibration_artifact.json`.
- `tests/test_stage3_conditional_intervals.py` — 13 acceptance tests.

Acceptance results (each criterion + the deciding evidence):
- **Promotion is per-scope AND per-job_size, not just global; level used only where
  mass passed; under-mass pooled upward (documented)** — **PASS**. On the canonical
  frame, 3 levels engage: global (rolling, n=272), scope_tier `repairs_maintenance`
  (n=130), scope×job_size `repairs_maintenance×{large,medium}` (n=58/56); **16
  scope cells pool upward to global**, recorded per row via `interval_level` and in
  warnings. `evaluate_promotion` judges per-scope and per-size coverage.
- **exchangeability_flag from recent-vs-historical delta; FAIL fires + logs
  fallback (synthetic regime shift)** — **PASS**. `test_synthetic_regime_shift_fires_fallback`
  injects a ×3 recent price shift → flag **FAIL**, fallback fired (intervals widened
  ×1.5, route-to-human), `artifact.serves_silently is False`. Clean data → flag PASS,
  no fallback.
- **No window narrowed below the mass its grouping requires (joint gate, asserted)**
  — **PASS**. `assert_joint_mass_gate` enforces every fitted cell n ≥ 50 (rolling
  global window only chosen when recent mass alone clears the gate);
  `test_joint_gate_detects_violation` proves the assertion bites.
- **Promotion-gating coverage regression vs frozen historical holdout exists;
  versioning without it rejected** — **PASS**. `evaluate_promotion` requires holdout
  coverage ≥ nominal−0.07 AND no supported scope/size cell under-covering;
  `run_stage3` always routes through it (no un-gated promotion path).

Full suite: **981 passed, 8 skipped**.

Honest data outcome (not a gate failure): on this 1,202-row book the model is
**not promotable** — `contractor_labor` under-covers (0.378 on recent test) and is
pooled to the global width. That is the promotion gate working as designed: the
machinery exists, is correct, and correctly refuses to promote an under-covering
estimator. Improving coverage is the job of more mass / a better point model, not
of weakening the gate (§2.4).

Self-corrections: 1 mechanical fix during implementation (a garbled expression in
`maybe_fire_fallback`), corrected before first acceptance run; 0 acceptance-driven
self-corrections.

REVIEW flags raised:
- Most scopes pool to the global width on this book — conditional intervals are
  real only for `repairs_maintenance` (the one high-mass scope). Honest given the
  measured mass; revisit as volume grows.
- Temporal calibration (historical) vs recent test means overall coverage (0.884)
  sits slightly below nominal — the time-aware design surfaces real drift rather
  than hiding it behind a random split.

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: re-run when materially more per-scope mass
accrues (ties to the Stage-0 gate re-confirmation and the Stage-6 trigger); a
larger book may make more scope/size cells promotable.

Checkpoint commit: pending (this report) — see git log for hash.

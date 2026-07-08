# STAGE 6 — ADR-critical interaction test (with power report) — GREEN (2026-06-30)

Plan: Fit base (`log_cost ~ scope + labor_index + material_index + geo_controls`)
vs interaction (`+ scope_tier:labor_cost_index`) under the same hard grouped/temporal
splits; set a promotion threshold up front; run a MANDATORY power/sensitivity
analysis (inject synthetic interactions of known magnitude → minimum detectable
effect); label the ADR-facing verdict; do NOT finalize the ADR if underpowered.

What changed:
- `src/realbooks_cost_model/evaluation/stage6_interaction.py` — `build_design`
  (base/interaction), `_grouped_eval` (Ridge, pooled grouped-CV log/dollar/tail MAE),
  `minimum_detectable_effect` (injection-based MDE), `classify_verdict`, `run_stage6`,
  `write_stage6_report`.
- `scripts/run_stage6_interaction.py` → `stage6_interaction_adr_evidence.md`.
- `tests/test_stage6_interaction.py` — 7 acceptance tests.

Acceptance results (each criterion + deciding evidence):
- **Both models fit & compared under the same grouped/temporal splits** — **PASS**.
  Ridge base vs interaction pooled over property/vendor/time folds; log-MAE
  0.9685→0.9654, dollar 452.79→451.89, tail 3012.58→2996.79.
- **Interaction promotion requires material improvement (threshold up front)** —
  **PASS**. Threshold **≥3%**; best observed improvement **0.52%** (tail) → not promoted.
- **Power/sensitivity emitted; verdict labeled** — **PASS**. Injected β∈{0.05…0.80};
  **MDE = ∞** (even β=0.80 undetected). Verdict **`INTERACTION_UNDERPOWERED`**.
  Power machinery validated: `test_power_detects_effect_when_identifiable` shows a
  finite MDE on a multi-metro synthetic frame, so ∞ means "unidentifiable here," not
  "test broken."
- **ADR not finalized if UNDERPOWERED; re-evaluation trigger recorded** — **PASS**.
  `adr_finalized=False`; trigger: *"Re-run Stage 6 when ≥150 qualified labor-intensive
  rows accumulate in each of ≥3 distinct FL metros."*

Full suite: **1009 passed, 8 skipped**.

Root cause of the underpowered verdict (the honest scientific finding): the book is
**99.3% one metro** (North Port-Sarasota-Bradenton), so `labor_cost_index` is
near-constant within each scope (15/17 scopes have one distinct value). The
`scope×labor` interaction is therefore near-collinear with scope and unidentifiable
— grouped CV cannot detect even a large injected effect because the scope dummies
absorb it. This is *not* evidence of no geography×labor effect; it is the absence of
the geographic variation needed to test for one.

Self-corrections: 0.

REVIEW flags raised:
- Promotion threshold (3%), plausible β (0.10), injection grid — all `# REVIEW:`
  engineering choices set up front.
- Verdict is data-limited, not method-limited; revisit when multi-metro mass accrues.

SPEC_QUESTIONs raised: none.

Re-evaluation triggers recorded: **geography×labor ADR** — re-run when ≥150
labor-intensive rows across ≥3 FL metros accumulate. The ADR text must NOT be
finalized before then.

## Stage 7 — SKIPPED (entry precondition not met)

Stage 7's entry precondition is "Stage 6 green **and** result `INTERACTION_SUPPORTED`."
The Stage 6 verdict is `INTERACTION_UNDERPOWERED`, so **Stage 7 (SHAP/ALE/GWR
explanation diagnostics) is skipped** per §6. Rationale: explaining an interaction
the data cannot even establish would manufacture a narrative around noise. Stage 7
becomes warranted only if a future re-run (per the trigger above) yields
`INTERACTION_SUPPORTED`.

Checkpoint commit: pending (this report) — see git log for hash.

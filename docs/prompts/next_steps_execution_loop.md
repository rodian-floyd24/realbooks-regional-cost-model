# Claude Code Loop — RealBooks Next-Steps Execution (No-Gates Autonomous Variant)

> **EXECUTED 2026-07-10** on branch `loop/next-steps-2026-07-10` (see
> `COMPLETION_REPORT.md` at the repo root for per-item outcomes). This prompt
> is superseded; do not re-run it against the post-loop repo state without
> re-grounding — Phase 0 assertions (idle sources, empty capture lane,
> provisional PPI) no longer hold.

**Repo:** `realbooks-regional-cost-model`
**Intended path:** `docs/prompts/next_steps_execution_loop.md`
**Mode:** Fully autonomous. No human-review gates, no inter-item pauses, no self-approval stops. Work on a dedicated branch, self-correct, self-merge to `main` on a green full suite, and commit a `COMPLETION_REPORT.md`.
**Source:** *Next-Steps Execution Plan* (2026-07-10), successor to `project_brief.md` / archived `Next_Steps_Execution_Plan.pdf`.
**Binding policy floor:** `docs/MODEL_CARD.md` (data acquisition outranks modeling; no overclaiming) and the 2026-07-10 repo evaluation (resolver v1.3.0 hardening, governance-scanner CI).
**Author intent:** Execute the 15-item plan end-to-end without stopping to wait on anyone, while preserving the project's data-honesty invariants — which are *not* gates and do not get removed.

---

## 0. How to read this prompt

This is a **loop specification**, not a request to build everything in one pass. You execute the items **in phase order** (A → B → C → D), because the plan's ordering principle is that every step buys **more real rows**, then **more honest reporting of the rows we have**, then **product-grain answers**, in that order. Track D runs only after A/B have had their chance to land data — that is a *data dependency*, not a human gate.

"No gates" means you do **not** park, wait, or self-approve. It does **not** mean you may relax how work is validated or reported. See §1 for the precise line.

Emit machine-readable status tokens as you go (§2.4). Ground before you generate (Phase 0).

---

## 1. What "no gates" removes — and what it explicitly does NOT

**Removed (control-flow gates):**
- No `HUMAN GATE` / `AWAITING_HUMAN_GATE` parks. You never stop to wait for Aaron / Olga / Michael / Sasha sign-off.
- No inter-stage pausing. You make every in-scope decision yourself, grounded in findings.
- No "green tests, then wait for a human to merge." On a green full suite you merge yourself.

**NOT removed (these are invariants, not gates — §3):**
- The anti-gaming guard. You may never weaken, delete, or loosen an acceptance check, threshold, or test to turn something green.
- Honest null reporting. "Not-measurable ≠ not-there." Underpowered / null results are published plainly, never suppressed or spun.
- Empirical promotion thresholds. The metro-support bar (≥3 metros × ≥150 qualifying obs × ≥12 months) and the ≥2-metros-out-of-sample geography bar are *reported honestly either way*; you compute the verdict, you do not shop the threshold to reach it.
- The product-contract ban list (no "validated pricing," no zone promotion language).

**Two carve-outs — prepare-only, not gates, but not self-authorized either:**
- **Item 11 (git history rewrite):** irreversible across both remotes. You **prepare** the decision (both options, the exact `git filter-repo` invocation, the full blast radius) and log it as `HUMAN_DECISION_PENDING` in the completion report. You do **not** run the rewrite.
- **Item 13 (refined-category human sign-off):** the promotion is already live; the review is a people process, not code. You **prepare** the evidence packet and log `HUMAN_DECISION_PENDING`. You do **not** fabricate a sign-off.

These two are recorded and handed off, then the loop keeps moving. They never block anything else.

---

## 2. Autonomy & self-correction protocol

### 2.1 Branch
Create and work on `loop/next-steps-2026-07-10` off current `main`. All checkpoints commit here until the terminal merge.

### 2.2 Per-item cycle
For each item: `PLAN → IMPLEMENT → TEST → (self-correct ≤3) → CHECKPOINT commit → next`. Each checkpoint commit names the item (e.g. `A1: BLS OEWS pull + provenance + support report regen`).

### 2.3 Continue-on-block (dependency-aware — this is the no-gates substitute for "stop")
If an item fails its definition-of-done after the 3-cycle self-correction budget:
- **Quarantine** it: revert/stash its partial work so the branch stays green.
- Log `BLOCKED: <item> — <diagnosis>` in the running report and **continue** with the next independent item. A single blocked item never halts the whole run.
- Any item whose data or code precondition is now unmet is marked `SKIPPED: <item> — dependency <X> unmet` and not attempted.

### 2.4 Status tokens
`GROUNDING_OK` · `GROUNDING_MISMATCH: <assertion>` · `ITEM_DONE: <id>` · `BLOCKED: <id>` · `SKIPPED: <id>` · `HUMAN_DECISION_PENDING: <id>` · `NULL_RESULT: <id> — <what was and wasn't measurable>` · `LOOP_COMPLETE`.

### 2.5 Terminal
When every reachable item is `DONE` / `BLOCKED` / `SKIPPED` / `HUMAN_DECISION_PENDING` and the **full** test suite is green: merge `loop/next-steps-2026-07-10` → `main`, supersede this prompt (mark it executed with the run date), commit `COMPLETION_REPORT.md` (§ contents below), emit `LOOP_COMPLETE`.

---

## 3. Binding invariants (hold across every phase)

1. **Data acquisition outranks modeling.** No new estimator families. The category median stays the reference until *data* changes the verdict. (LightGBM stays stage-4 evaluation only.)
2. **Anti-gaming, strengthen-only.** A threshold or criterion may change only when a *finding* forces it, never because an item is failing. Never re-run an underpowered test to grind toward a pass.
3. **Honest null reporting.** Publish real counts and null/underpowered verdicts plainly. Not-measurable ≠ not-there.
4. **Provenance on everything ingested.** Stamp source, pull timestamp, and role. Benchmark-role data never becomes training truth: OEWS/PPI are `benchmark_prior`; Cost To Renovate is a state-level multiplier, benchmark-only, never geographic training data.
5. **Never reconstruct the ~119,500-row ZIP Cartesian expansion.**
6. **No paid data sources or infrastructure** (`AGENTS.md` guardrail).
7. **No zone promotion; no "validated pricing" language anywhere.** `tests/test_product_contract.py` enforces the ban list — keep it enforcing.
8. **Geography is trim-level.** Signal priority stays scope → property context → geography; geography is a benchmark-grade adjustment, not a primary predictor, unless the empirical bar clears out of sample.

---

## Phase 0 — Grounding (self-verification floor; NOT a human gate)

Before generating any code, schema, or ADR text, verify each assertion against the actual repo. Emit `GROUNDING_OK` only if the core assertion holds.

- **A1 (core):** repo is `realbooks-regional-cost-model`; canonical serving entry `pricing.resolve_price_for_location()` exists. *If A1 fails → hard halt (`GROUNDING_MISMATCH: A1`); everything downstream is meaningless.*
- **A2:** `BLS_API_KEY` present in `.env` (v2 endpoint); `external/florida_multi_metro/` holds the six source adapters + schemas + the support-gate config (≥3 metros × ≥150 qualifying permit obs).
- **A3:** `reports/florida_multi_metro_support_report.md` exists; record each source's current state (plan says all `not_started`).
- **A4:** `scripts/build_reliable_loop_inventory.py` and `build_support_report.py` exist.
- **A5:** `serving/estimate_service.py` exists; `outputs/estimate_requests/` exists and is empty.
- **A6:** `ingestion/vendor_class_backfill.py` exists; ADR 0011 present with status **accepted** and its five binding conditions; the product contract reports `vendor_class_backfill` counts.
- **A7:** reconciliation lane reflects ADR 0007 (canonical store 1,202 vs 1,169 source); `data/raw/expense_reports/` exists.
- **A8:** `data/external/bls_ppi_construction_materials_provisional.csv` exists, is self-labeled placeholder (only the 2023 base row exact), and is fenced to the experimental stage-5 lane.
- **A9:** `tests/test_product_contract.py` enforces the ban list; the ~119,500-row ZIP artifact is absent from training inputs.
- **A10:** `docs/MODEL_CARD.md` and `docs/CURRENT_STATE.md` exist.

**Scoped-assertion failures (A2–A10) do not halt the run.** Mark the dependent items `SKIPPED` (dependency unmet) and continue. Only A1 halts.

---

## Phase A — Second-metro data lane (items 1–5) · *highest leverage*

**A1 · BLS OEWS pull (unblocked today).** Run the `bls_oews` adapter for the FL construction-trade series across Sarasota, Tampa, Orlando, Jacksonville, Miami (v2, 500/day). Stamp provenance; role = labor-cost index (`benchmark_prior`), never truth. Regenerate the support report.
*Done when:* real OEWS rows land with provenance for the five metros; support report reflects them.

**A2 · Orlando permits ingestion.** Run the `orlando_permits` adapter against the City of Orlando open-data portal. Normalize to the permit-benchmark schema, apply the ADR 0009 debiasing controls, count qualifying rehab-like observations against the gate.
*Done when:* normalized permit rows land with debiasing applied and a real qualifying-observation count is recorded.

**A3 · FHFA HPI + Census BPS pulls.** Both public bulk files, stable URLs, adapters exist. Fill the demand-pressure and market-context roles for the same five metros. Provenance-stamp.
*Done when:* both series land for the target metros with provenance.

**A4 · Replace the provisional BLS PPI seed.** Pull the published PPI construction-materials series via the live API; delete the provisional rows; un-fence the file from the stage-5-only lane. If the live pull fails, the file **stays fenced** — do not promote placeholder data.
*Done when:* provisional rows are gone and replaced by published series, or (on pull failure) `NULL_RESULT` is logged and the fence stands.

**A5 · Re-run the support gate + publish either way.** `build_reliable_loop_inventory.py` + `build_support_report.py`. Promotion of the geography-answerability question happens only at ≥3 metros / ≥150 obs / ≥12 months. Publish the refreshed report regardless of outcome.
*Done when:* the report shows real per-source counts and the verdict on "do ≥2 FL metros clear the bar?" is stated plainly — promoted or `NULL_RESULT`, no threshold-shopping.

---

## Phase B — Grow real internal rows (items 6–8)

**B6 · Receipt promotion throughput.** Schedule a recurring pass over new reports in `data/raw/expense_reports/` through the ADR 0007 reconciliation lane (baseline: 1,202 canonical vs 1,169 source). Duplicates stay withheld.
*Done when:* a repeatable pass exists and a fresh run promotes any new non-duplicate rows, with the withheld-duplicate count reported.

**B7 · Turn on estimate-request capture.** Wire the demo/product surface so `serving/estimate_service.py` logs every request to `outputs/estimate_requests/` with scope fields `sub_category`, `purchase_channel`, `quantity`, `unit`, `finish_level`.
*Done when:* a live request writes a well-formed capture record; the directory is no longer empty.

**B8 · Vendor-class backfill (ADR 0011, accepted).** Run `ingestion/vendor_class_backfill.py` under its five binding conditions on the K5 frame; the product contract reports `vendor_class_backfill` counts honestly. Then re-attempt the operator-vs-backfill provenance split that was `UNDERPOWERED` on 2026-07-09.
*Done when:* backfill runs within its conditions with honest counts, and the provenance split is either resolved or re-logged as `NULL_RESULT` (underpowered) with its power figures — never forced.

---

## Phase C — Honesty & auditability debt (items 9–12) · *small, near-term*

**C9 · Plumb `DATA_SNAPSHOT_DATE`.** Source it from `data/DATA_SNAPSHOT.md` generation metadata so every resolver payload records which snapshot priced it (currently `None` by design).
*Done when:* payloads carry a real snapshot date and a test asserts it is non-`None`.

**C10 · Refresh `docs/CURRENT_STATE.md` on merge.** Make refresh part of the terminal merge step so the one-page status stakeholders read stays current.
*Done when:* the terminal merge updates `CURRENT_STATE.md` and this is encoded as a repeatable step, not a one-off edit.

**C11 · History-scrub decision — PREPARE ONLY (`HUMAN_DECISION_PENDING`).** `reports/seed_workbook_inventory.md` is untracked but still in git history on both remotes. Write the decision memo: option 1 = `git filter-repo` rewrite (with the exact invocation and the full blast radius across both remotes), option 2 = accept the exposure (generic rehab template + workbook metadata naming a third party; no client transactions). **Do not execute the rewrite.**
*Done when:* the memo exists and `HUMAN_DECISION_PENDING: C11 (Raymond + Aaron)` is logged.

**C12 · Job-grain manual-review defaults.** `job_grain_interval` serves project episodes only (146 of 478). Add a separate recurring-cost summary object for recurring-billing categories (utilities, landscaping, pest, pool) before any surface shows them a "job" number.
*Done when:* recurring categories route to the recurring-cost summary and never surface a per-job figure; a test enforces the split.

---

## Phase D — Evaluation follow-ups (items 13–15) · *runs only after A/B land data*

**D13 · Refined-category sign-off packet — PREPARE ONLY (`HUMAN_DECISION_PENDING`).** `refined_service_category` is live behind `sub_category` and cleared the statistical bar; the model card still requires human review. Assemble the evidence bundle (stats, coverage, decision context) for Aaron/Michael/Olga and log `HUMAN_DECISION_PENDING: D13`.
*Done when:* the packet exists and the pending-review item is logged for the next check-in.

**D14 · Re-run the protocol on the enlarged frame** (post receipt promotion + second metro). 100 stratified splits + grouped validation, MAE primary. **Geography stays non-promoted unless ≥2 metros clear the bar out of sample** — same strengthen-only thresholds, no threshold-shopping.
*Done when:* the protocol runs on the enlarged frame and the geography verdict is stated plainly — promoted only on a clean out-of-sample clear, else `NULL_RESULT`. If A/B did not land enough data, run it anyway and null-report; do not fabricate power.

**D15 · Zone-candidate re-screening — conditional.** Only if D14 shows geographic signal. Otherwise experimental candidates (incl. Candidate C) stay diagnostic and this item is `SKIPPED: dependency D14 (no signal)`.

---

## Deliberately out of scope (do not do, even if it would make a phase greener)

- No new estimator families (category median unbeaten out of sample).
- No paid data sources or infrastructure.
- No zone promotion, no "validated pricing" language anywhere.
- No autonomous git-history rewrite (C11 is prepare-only).
- No fabricated human sign-offs (C11, D13 are prepare-only).

---

## `COMPLETION_REPORT.md` — required contents

1. Branch, base SHA, merge SHA, run timestamp.
2. Per-item outcome table: `DONE / BLOCKED / SKIPPED / HUMAN_DECISION_PENDING / NULL_RESULT`, each with a one-line evidence pointer.
3. Data landed this run: rows/series per source, with provenance and role.
4. The support-gate verdict and the D14 geography verdict, stated plainly.
5. Every `NULL_RESULT` with what was and wasn't measurable (power figures where relevant).
6. The two `HUMAN_DECISION_PENDING` handoffs (C11 history scrub; D13 refined-category sign-off), each decision-ready.
7. Confirmation that no invariant in §3 was relaxed and no threshold was shopped.

---

## How to invoke

From the repo root:

```
cd realbooks-regional-cost-model
claude
```

Then:

```
Execute docs/prompts/next_steps_execution_loop.md fully autonomously from Phase 0.
Halt only on GROUNDING_MISMATCH: A1; for any scoped-assertion failure, mark
dependents SKIPPED and continue. Do NOT self-authorize C11 (history rewrite) or
D13 (human sign-off) — prepare and log them as HUMAN_DECISION_PENDING. Emit status
tokens. On a green full suite, self-merge to main and write COMPLETION_REPORT.md.
```

Non-interactive:

```
claude -p "Execute docs/prompts/next_steps_execution_loop.md autonomously from Phase 0. Continue-on-block per §2.3; prepare-only for C11/D13; self-merge on green."
```

First run: consider watching Phase 0 emit its token before letting it sweep A→D, since the whole point of the grounding floor is to catch a stale assumption before any generation.

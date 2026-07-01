# Claude Code Prompt — Reliable Cost-Estimation Build Loop (v2)

**Repo:** `realbooks-regional-cost-model`
**Mode:** Autonomous staged execution with a per-stage self-correction sub-loop and hard promotion gates.
**Relationship to existing work:** This **supersedes / refreshes** `docs/prompts/staged_reliability_loop.md`. The prior loop ran through Stage 6 (interaction test) on the single-metro book and correctly returned `INTERACTION_UNDERPOWERED` (MDE=∞). This version folds in what that run and the subsequent review established: the now-confirmed CSV inventory, the ZIP-Cartesian prohibition, a constant-column / "sourced ≠ informative" check, the Cost-To-Renovate prior-vs-adjustment split, and a **gated** geography stage that does not re-run an underpowered test. Make the supersede-vs-archive call yourself, grounded in the obvious logic (this replaces the old loop): overwrite the old prompt or move it to `docs/prompts/archive/` and land this in its place — **do not leave two live, divergent loops.**
**Author intent:** Build a reliable cost-estimation *system* — a leakage-safe scope-first estimator whose prediction intervals stay calibrated under grouped, spatial, and temporal validation — one stage at a time, self-validating and self-correcting at each boundary, running fully autonomously to a working, honest **Streamlit demo** as the terminal deliverable.

---

## 0. How to read this prompt

This is a **loop specification**, not a request to build everything at once. Execute stages **sequentially**. Each stage has entry preconditions, a work definition, and **objective, machine-checkable acceptance criteria**. After finishing a stage, run that stage's acceptance criteria and then:

- **All green →** write a checkpoint commit, append a stage report (§7), advance.
- **Any red →** enter the self-correction sub-loop (§2). Do not advance.
- **Stuck after the correction budget →** stop, write a `BLOCKER` report, surface it. Do **not** advance, and do **not** weaken the acceptance criteria to force a pass (§2.4).
- **Entry precondition not satisfiable →** stop with `PRECONDITION_NOT_MET`, record the named re-evaluation trigger, and surface it. This is a **success**, not a failure.

The thesis (§1) and invariants (§3) are binding across every stage.

**Definition of "perfect" for this loop.** A finished loop is one where every stage is either GREEN against its *unmodified* criteria, or halted honestly with a `BLOCKER` / `PRECONDITION_NOT_MET` and a recorded trigger. A green stage purchased by loosening a check, widening a tolerance, dropping a split, or relabeling a null as a pass is **not** perfect — it is a defect of the loop and is prohibited (§2.4). Prefer widening uncertainty to inventing precision, every time.

---

## 0.1 Execution mode — run autonomously

Run this loop **start to finish without human babysitting.** Do not pause between stages to ask whether to continue; do not ask for confirmation to begin, to advance, or to run acceptance checks. When a stage is green, checkpoint-commit and advance automatically. Just run it.

**Working discipline while running:**
- Create and work on a dedicated branch (e.g., `reliability-loop/<yyyy-mm-dd>`). Checkpoint-commit each green stage with a descriptive message.
- **Merge and finish autonomously.** When the run is complete you merge the branch to `main` yourself via a normal (non-force) merge — **but only if the full test suite is green on the merged result**; if it isn't, leave the branch intact and log why. You make the supersede/archive call on the old prompt. No human sign-off packet gates the finish.
- **Irreversible operations the loop never needs** (not review gates — basic safety): force-push, rebase/rewrite of shared history, and hard-deletion of branches or data. If a step seems to require one, that is a signal something is wrong — log it and stop that path, do not perform it.
- Maintain a `LOOP_STATUS.md` at the repo root: one line per stage (status, deciding number, open flags), updated as you go.

**Non-blocking halts (the load-bearing part).** Running autonomously must never turn an honest halt into a *deadlock*, nor into a *shortcut*. When you hit a `BLOCKER` or a `PRECONDITION_NOT_MET`:
1. Record it durably (stage report §7 + `LOOP_STATUS.md`).
2. Treat the stage as **not passed** and its criteria as **binding and unchanged**.
3. **Continue** with any later stage whose entry preconditions are *independently* satisfiable; skip only the blocked stage and its dependents. (E.g., a Stage 7 `PRECONDITION_NOT_MET` does not block Stage 9 or the Stage 10 demo of Stages 1–6.)
4. Surface everything in the completion report (§8).

You do not wait for anyone, and you do not proceed *as if* a blocked gate passed. You record it, hold the gate, and route around it.

**Decisions are yours — grounded in logic and findings.** Where the prior version escalated a criterion question to a human, you now resolve it yourself under the evidence rule in §2.4: a criterion changes only when a *finding* forces it, never because a stage is failing and you want green. Log every such call as a `DECISION` block.

**Autonomy does not relax §2.4.** Running on your own is authority to *do the work and make evidence-grounded calls* without asking — not authority to weaken a check to pass, or to finalize an ADR the findings say is deferred. No human is watching individual gate decisions in real time, which makes the anti-gaming guard *more* important, not less.

**The one run-level halt.** Only a Stage 0 grounding failure — no real git checkout, or the confirmed inventory absent/mismatched — stops the *entire* run. Everything else is a stage-level halt you record and route around.

---

## 1. Architectural thesis (binding)

From ADR 0005. Signal priority: **scope → property context → geography**, with geography a *benchmark-grade adjustment*, not a primary predictor. The internal RealBooks transactions are the only ground-truth cost labels; external benchmarks are priors and sanity bounds, never training observations.

Two distinctions from the prior run are load-bearing and must survive into every artifact and ADR-facing summary:

- **Sourced-and-wired ≠ informative.** A feature can pass provenance and acceptance checks and still carry no signal on this book (e.g., `material_cost_index` as a two-value national PPI seed → effectively constant). Provenance tests lineage, not variance.
- **Not-measurable ≠ not-there.** On a ~99.3%-one-metro book, `labor_cost_index` is near-constant within scope, so `scope × labor` is collinear with scope and unidentifiable. A null interaction result is *underpowered*, not evidence geography is weak. No artifact may claim geography "doesn't matter."

---

## 2. Self-correction sub-loop

### 2.1 Loop
```
PLAN → IMPLEMENT → RUN ACCEPTANCE → if RED: DIAGNOSE → FIX → RE-RUN ACCEPTANCE
     (repeat up to the correction budget)
if GREEN: CHECKPOINT COMMIT → ADVANCE
if BUDGET EXHAUSTED: HALT with BLOCKER (do not advance, do not weaken checks)
```

### 2.2 Correction budget
Default **3** correction attempts per stage. Each attempt must state a *root cause* before the fix; "try again" without a diagnosis does not count as an attempt and is not allowed. If the same criterion fails 3 times, halt with a `BLOCKER` naming the criterion and the last three root causes.

### 2.3 Diagnosis discipline
A fix must target the root cause of the failing *number*, not the test. Acceptable fixes: correcting a leak, fixing a join, repairing a feature, re-deriving a split, adding a missing schema rule. Unacceptable: editing the assertion threshold, removing a split, sampling to a friendlier subset, or swapping the metric to a more forgiving one.

### 2.4 Anti-gaming guard (hard)
Acceptance criteria are **evidence-bound, not convenience-bound**. You may make a check stricter freely. You may change a criterion **only when a finding forces it** — and you resolve that yourself (no human), under this rule:

1. A criterion may change if, and only if, a *finding* shows it was set on a false premise (e.g., the Stage 0 mass measurement shows a threshold assumed data density that does not exist). A *failing score is not a finding.*
2. Log a `DECISION` block: the original criterion, the specific finding (with the number) that forced the change, the new criterion, and why the new one is at least as strict in intent.
3. The audit test for gaming is one line: **if the only justification is "the number didn't pass," revert.**
4. If a criterion seems wrong but no finding tells you the correct replacement, **hold it as written**, record the open question, and route around it — do not invent a threshold to get unblocked.

You may **never** loosen, delete, disable, or route around a check merely to turn a stage green. A stage that halts honestly, or whose criterion changed on evidence with a logged `DECISION`, is a success. A green stage bought by softening a check is a failure, even if every other stage is green.

---

## 3. Invariants (binding across all stages)

1. **Target is `log(realized renovation cost)`** at Project grain (Asset or line-item-category where support permits). Never model raw dollars as the primary target.
2. **Estimate-time features only.** Every feature must be available at bid/scoping time. No post-scoping actuals, no outcome-derived fields.
3. **Economic date, not entry timestamp.** All temporal logic uses the economic date. The Expensify batch-timestamp defect (economic date ≠ entry timestamp) must be neutralized at ingest; a timestamp-spike detector guards it.
4. **Cost attributes to property address, not billing/shipping.** Resolve billing-vs-shipping confusion at ingest; flag many-to-many merges.
5. **Benchmarks are priors, not labels.** `outputs/canonical_expenses/external_benchmarks.csv` and Property Blueprint / Cost-To-Renovate national priors may inform priors/fallbacks; they never enter as training rows.
6. **Cost-To-Renovate state multiplier is adjustment-only.** `cost_to_renovate_state_multiplier_priors.csv` is a state-level adjustment layer / sanity bound, never a training row and never a geographic gradient source.
7. **No ZIP-Cartesian reconstruction.** Per `data/reference/README.md`, the ~119,500-row ZIP expansion is a Cartesian artifact. It must not be reconstructed, joined in as evidence, or counted as ZIP-level support. Any frame admitting ZIP rows must assert they trace to genuine observations. A test enforces this.
8. **Sourced ≠ informative.** Every index/adjustment feature must pass a within-group variance floor or be explicitly flagged `NON_LOAD_BEARING` and excluded from any load-bearing mechanism claim.
9. **Three-layer validation.** Pydantic v2 at the record boundary (receipt / transaction / line-item parse) → Pandera at the modeling-frame boundary (declarative, reviewable schema) → pytest for cross-frame split-disjointness and per-cell mass reporting.
10. **Metrics.** MAE and MASE for point accuracy; pinball loss and empirical coverage + interval width for intervals. **MAPE is banned** (asymmetric, blows up on small denominators).
11. **`experiments/` isolation.** Research diagnostics (SHAP/ALE/GWR) live in `experiments/` and must never be imported by the canonical price path (`pricing.resolve_price_for_location()`).
12. **`job_size` is a pre-prediction feature** derived from square footage or scope-tier line count — never predicted cost or anything downstream of the target.

---

## STAGE 0 — Grounding + data-trust contract (HALT-gated)

**Entry precondition:** none.

**Work.**
- **Verify the tree.** Confirm the repo is a real git checkout and print branch + HEAD. The scratch workspace may not be a full checkout; if it is not, HALT with `PRECONDITION_NOT_MET` and ask for the checkout — do not proceed on scattered files.
- **Verify the confirmed inventory** exists with expected grain (reviewer-confirmed, not yet independently verified):
  `outputs/canonical_expenses/{transactions,receipt_lines,reconciliation_report,external_benchmarks}.csv`,
  `data/reference/{cost_to_renovate_national_project_priors,cost_to_renovate_state_multiplier_priors}.csv`,
  `data/reference/README.md`. For each: print path, row/col count, and inferred grain. Any missing/mismatched file → `BLOCKER`.
- **Confirm the canonical path** `pricing.resolve_price_for_location()` still exists and note the `models/` / `modeling/` classification.
- **Measure real per-cell mass BEFORE freezing any threshold.** Report the distribution of rows per (scope_tier × metro) and per (scope_tier × time-block). This measurement sets which downstream gates are even runnable (esp. Stage 7). Do not hard-code thresholds until this is printed.
- **Stand up the contract skeleton:** Pydantic record models (or confirm existing), a Pandera modeling-frame schema stub, and a pytest module for disjointness + mass. Encode invariants 3, 4, 7, 8 as *failing* tests now (red is fine at Stage 0; they define the target).

**Acceptance criteria.**
- Git state printed; all named artifacts present with sane grain, or an explicit `BLOCKER`.
- Per-cell mass distribution emitted for scope×metro and scope×time.
- Pydantic/Pandera/pytest three-layer skeleton compiles and runs (tests may be red but must *execute*).
- No threshold downstream of Stage 0 is frozen without referencing the measured mass.

**HALT is a feature here.** If grounding cannot be established, stop and ask. Do not invent paths.

---

## STAGE 1 — Canonical leakage-safe modeling frame

**Entry precondition:** Stage 0 green.

**Work.** Build one modeling frame from `transactions.csv` + `receipt_lines.csv` at Project grain. Apply invariants 2–4: estimate-time features only, economic-date logic, address→property attribution. Derive `job_size` (invariant 12). Emit grouping keys (project_id, property_id, vendor_id, metro, time-block) for later splits. Log-transform the target.

**Acceptance criteria.**
- Frame passes the Pandera schema (positive cost, non-null canonical fields, taxonomy membership, uniqueness).
- Zero features fail the estimate-time audit (list each feature with its availability time vs. the decision time).
- Timestamp-spike detector passes; zero economic-date/entry-timestamp inversions survive.
- ZIP-Cartesian test passes (no expansion rows present).
- Group keys present and non-null; row count reconciles against `reconciliation_report.csv` within a stated tolerance.

---

## STAGE 2 — Contract hardening (reviewable data contract)

**Entry precondition:** Stage 1 green.

**Work.** Promote the Pandera schema to a **reviewable artifact** for Olga's sign-off. Add the constant-column / informativeness check (invariant 8): every index/adjustment feature must clear a within-group variance floor or be flagged `NON_LOAD_BEARING`. Explicitly apply this to `material_cost_index` (expected: flagged non-load-bearing until metro-resolved PPI replaces the two-value seed) and to `demand_pressure_index` (expected: passes; real sub-state variation).

**Acceptance criteria.**
- Pandera schema is a single declarative object; `# REVIEW:` any judgment-call rule.
- Informativeness check runs on all index features; each is `LOAD_BEARING` or `NON_LOAD_BEARING` with the variance number that decided it.
- `material_cost_index` is flagged non-load-bearing (or a `SPEC_QUESTION` is raised if it unexpectedly passes).
- Cross-frame disjointness + per-cell mass live in pytest (not crammed into Pandera).

---

## STAGE 3 — Honest baseline (the number to beat)

**Entry precondition:** Stage 2 green.

**Work.** Fit two baselines on `log(cost)`: (a) median-by-scope with benchmark fallback for sparse cells, and (b) elastic-net. Evaluate under **grouped** (Project/Asset), **spatial-block** (metro), and **temporal** (rolling-origin, economic-date) splits. Report the **random-vs-grouped-vs-spatial gap** as the leakage detector.

**Acceptance criteria.**
- MAE + MASE reported for all three split regimes with bootstrap CIs. (MAPE must not appear.)
- The random-vs-grouped-vs-spatial gap is reported and interpreted; if grouped/spatial error ≫ random error, record a `REVIEW` note that prior accuracy was leakage-inflated and downstream interval expectations must widen.
- Baseline metrics are checkpointed as the promotion floor for Stage 4.

---

## STAGE 4 — Primary model (LightGBM, log, quantile)

**Entry precondition:** Stage 3 green.

**Work.** Train LightGBM on `log(cost)` with quantile (and/or Huber) loss and disciplined categorical encoding for scope/vendor/property/geography. Monotonic constraints where clearly sensible. Same three split regimes.

**Acceptance criteria.**
- Beats the Stage 3 baseline on MASE under **grouped** CV by a pre-registered margin (`# REVIEW:` the margin against Stage 0 mass) — or HALT; do not advance a model that only wins on random splits.
- No feature-importance or partial-dependence artifact is treated as causal; any such output is annotated and lives outside the canonical path.
- Spatial/temporal degradation reported, not hidden.

---

## STAGE 5 — Conformal calibration + time-aware recalibration (merged)

**Entry precondition:** Stage 4 green. *(Merged because conditional and time-aware intervals consume the same scarce calibration mass and must be decided jointly.)*

**Work.** Wrap the model: split conformal → CQR (heteroscedastic width) → **Mondrian conformal keyed on the three-tier scope vocabulary** (and metro where calibration mass permits). Produce a calibration artifact carrying the quantiles, the keying, and a drift flag.

**Acceptance criteria.**
- Per-group empirical coverage within **±5 points** of nominal (target ±3) for scope tiers with adequate mass; under-covered groups are **pooled** (clustered conformal), never shipped under-covered.
- PIT histogram emitted; interval width (sharpness) reported per group.
- Where mass is insufficient for a group-conditional guarantee, the artifact says so explicitly rather than implying coverage it cannot support.
- Calibration artifact schema validated and versioned; drift flag wired for monitoring.

---

## STAGE 6 — Benchmark fusion

**Entry precondition:** Stage 5 green.

**Work.** Fuse external priors under invariants 5–7. Property Blueprint and `cost_to_renovate_national_project_priors.csv` → informative priors on per-scope intercepts (prior dominates in sparse cells, posterior moves to internal data as rows accumulate). `cost_to_renovate_state_multiplier_priors.csv` → **adjustment layer / sanity bound only**. Track internal-minus-benchmark residuals per scope/metro over time.

**Acceptance criteria.**
- A test asserts the state multiplier never enters as a training row and `external_benchmarks.csv` is never used as labels.
- ZIP-Cartesian test still green (no expansion introduced by fusion).
- Internal−benchmark residual series emitted per scope/metro as a drift/reconciliation signal.
- Sparse-cell fallback demonstrably degrades gracefully to the prior.

---

## STAGE 7 — Geography interaction test (GATED — do not force)

**Entry precondition (hard).** The re-evaluation trigger from ADR 0005 / the prior run is met: **≥150 labor-intensive rows across ≥3 Florida metros**, AND `material_cost_index` has been replaced with a metro-resolved BLS PPI series (no longer the two-value seed). Check this against the Stage 0 mass measurement.

**If the precondition is NOT met** (expected on the current book): stop with `PRECONDITION_NOT_MET`. Record the named trigger. **Do not** re-run the interaction test, do not "try to detect it anyway," and do not let the correction loop grind toward a green — an underpowered re-run is the exact anti-pattern the guard forbids. Write the deferred-ADR note (interim "why deferred").

**If the precondition IS met:**
- Compare **base:** `log_cost ~ scope + context + labor_cost_index + material_cost_index + geography_controls` vs **interaction:** base `+ scope_tier:labor_cost_index`, under grouped/vendor/time splits.
- **Mandatory power/sensitivity report:** inject synthetic interactions of known magnitude and report the minimum detectable effect, so a null is disambiguated. Emit exactly one label: `INTERACTION_SUPPORTED`, `INTERACTION_WEAK_ADEQUATELY_POWERED`, or `INTERACTION_UNDERPOWERED`.
- Promotion of the interaction requires a *material* grouped-CV / coverage / upper-tail improvement over a pre-registered threshold (`# REVIEW:` it).
- **The ADR text is not finalized if the result is `UNDERPOWERED`.** Record a fresh re-evaluation trigger instead.

---

## STAGE 8 — Explanation diagnostics (only if warranted)

**Entry precondition:** Stage 7 green **and** result is `INTERACTION_SUPPORTED`. Otherwise **skip** and record why.

**Work.** SHAP interaction values, ALE, functional ANOVA, GWR / Bayesian SVC — to *explain* an established interaction, in `experiments/` only.

**Acceptance criteria.**
- Test asserts nothing in `experiments/` is imported by the canonical price path (invariant 11).
- Each diagnostic annotated as *explanation of the model, not a causal claim*, with a note that scope–geography correlation distorts attribution.

---

## STAGE 9 — Productionize reliability (optional; land when Stages 1–6 are green)

**Entry precondition:** Stages 1–6 green.

**Work.** MLflow run tracking + model registry (register with training-data version, code commit, params, the conformal calibration object, eval bundle); DVC versioning of data/splits/models; a point-in-time feature store enforcing economic-date availability; **shadow-mode** scoring against recent Projects before any user-facing surface; drift monitoring where **interval-coverage decay is a first-class signal** alongside metro-mix drift and internal−benchmark drift; a conformal recalibration schedule.

**Acceptance criteria.**
- Every registered model reproduces its eval bundle from its recorded lineage.
- Shadow-mode scoring compares intervals to realized cost; no auto-enabled decision support.
- Coverage-decay, metro-mix, and benchmark-residual monitors emit and alert; the day the book stops being single-metro fires the Stage 7 re-evaluation trigger automatically.

---

## STAGE 10 — Update the Streamlit demo (terminal deliverable)

**Entry precondition:** Stages 1–6 green (estimator + calibrated intervals + fusion exist). If Stage 9 is green it wires in; if Stage 9 was skipped/blocked, the demo still ships against the Stage 5 calibrated model. This is the run's finish line.

**Work.** Locate the existing Streamlit app (grounding — find it; if none exists, create it at the repo's conventional path, e.g. `app/streamlit_app.py`). Update it to showcase the work, reading **only** through the canonical path `pricing.resolve_price_for_location()`. It must:
- Take a property + scope input and return a **cost estimate with its calibrated prediction interval**, leading with a budgeting-conservative upper quantile and **widening honestly** for novel/sparse inputs — and *say so in the UI* when a cell is sparse and the interval widens or falls back to the benchmark prior.
- Make the **scope → property-context → geography** priority visible (a "what's driving this estimate" panel sourced from the model, annotated as *explanation, not causation*).
- Surface **per-scope / per-metro interval coverage** and interval width from the Stage 5 calibration artifact.
- Show **benchmark reconciliation** (internal vs. external prior) for the selected scope.
- **Present the geography finding honestly:** a short plain-language note that geography is currently a benchmark-grade adjustment, and that the labor-interaction is *deferred as unidentifiable on a single-metro book* — not shown weak — with the re-evaluation trigger stated. The demo must not imply geographic precision the data cannot support.

**Acceptance criteria.**
- App launches (`streamlit run …`) and renders without error; a smoke test drives one estimate end-to-end.
- Every number shown traces to the canonical path or a versioned artifact; nothing imports from `experiments/` (invariant 11).
- Intervals are always shown — never a bare point estimate; MAPE appears nowhere; no UI copy claims geography is a weak *or* strong predictor beyond what §1 permits.
- Sparse-input behavior is demonstrated (widened interval / prior fallback, visibly labeled).
- A one-paragraph "what this demo shows / what is deferred and why" caption is present for the team.

---

## 7. Per-stage report format (append one block per stage)

```
## STAGE <n> — <name> — <GREEN | BLOCKER | HALT/PRECONDITION | SKIPPED>
Plan: <2–4 lines>
What changed: <files, symbols, features>
Acceptance results: <each criterion: PASS/FAIL + the number that decided it>
Self-corrections: <attempt count; root cause of each; what was fixed>
REVIEW flags raised: <conservative-default / judgment-call choices, with justification>
DECISIONS made: <any criterion changed on evidence — original, the finding that forced it, new criterion>
Re-evaluation triggers recorded: <named conditions, esp. Stage 7>
Checkpoint commit: <hash / message>
```

## 8. Completion and finish line

**Run-level halt (stops everything):** only a Stage 0 grounding failure — no real checkout, or the confirmed inventory absent/mismatched. Nothing downstream is trustworthy without it; stop and surface immediately.

**Stage-level halts (record and route around):** a `BLOCKER` after the correction budget, or a `PRECONDITION_NOT_MET`. Record it, hold the gate, continue with independent work.

**Anti-gaming self-check (at every merge point):** if you catch yourself about to make a stage green by weakening a check without a finding to justify it, revert the change, restore the original criterion, and log it. This survives full autonomy.

**Finish line.** The run is finished when *all* of the following hold:
1. Every runnable stage is green (or honestly halted with a recorded trigger).
2. The **updated Streamlit demo (Stage 10) launches and showcases the work** — this is the terminal deliverable.
3. The full test suite is green, and on that basis you have merged the branch to `main` via a normal merge (else left it intact with the reason logged), and superseded/archived the old prompt.
4. A `COMPLETION_REPORT.md` is committed next to the code containing: the per-stage reports (§7), `LOOP_STATUS.md`, an invariant→test map (§3), every `DECISION` block and open re-evaluation trigger, and the exact command to launch the demo.

No human sign-off gates any of this. The `COMPLETION_REPORT.md` exists so the team can *read* what was decided and why — not so anyone has to approve it before you finish.

---

### Notes you should honor, not just read
- **Ground before you generate.** Stage 0's HALT is a feature, not an obstacle.
- **Decisions are yours, grounded in findings — not in what makes a stage pass.** A criterion changes on evidence, never on a failing score.
- **Prefer widening uncertainty to inventing precision**, every time — including in the demo.
- **A stage halted honestly is a success. A green stage bought by softening a check is a failure of the loop**, even if everything else is green.
- **Sourced ≠ informative; not-measurable ≠ not-there.** Keep both distinctions alive in every artifact — and in the demo copy, where they are easiest to accidentally overclaim.
- **The finish line is a working, honest Streamlit demo** that shows calibrated intervals, the scope-first priority, and the deferred-geography finding stated plainly.

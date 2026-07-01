# Claude Code Prompt — Staged, Self-Correcting Build of the RealBooks Reliability Layer

**Repo:** `realbooks-regional-cost-model`
**Mode:** Autonomous staged execution with per-stage self-correction loop and hard promotion gates.
**Author intent:** Convert the reviewed eight-stage reliability roadmap into working code, one stage at a time, where the agent validates and corrects its own work at each stage boundary and refuses to advance on a failing gate.

---

## 0. How to read this prompt

This is not a request to implement everything at once. It is a **loop specification**. You will execute stages **sequentially**. Each stage has entry preconditions, a work definition, and **objective acceptance criteria**. After finishing a stage you run that stage's acceptance criteria, and:

- **All green →** write a checkpoint commit, append a stage report, advance to the next stage.
- **Any red →** enter the self-correction sub-loop (§2) for that stage. Do not advance.
- **Stuck after the correction budget →** stop, write a `BLOCKER` report, and surface it. Do **not** advance, and do **not** weaken the acceptance criteria to force a pass (§2.4).

Treat the architectural thesis (§1) and invariants (§3) as binding across every stage. If any stage's work would violate an invariant, that is itself a red gate.

---

## 1. Architectural thesis (binding context — do not relitigate, but do test)

The model's product obligation is **not** "predict a price." It is **"quantify a plausible cost distribution with defensible, calibrated uncertainty."** Rehab cost is right-skewed, sparse per category, sensitive to scope definition, and contaminated by invoice/accounting defects. Therefore:

- **Scope is the pricing foundation; geography is an adjustment** whose importance is mediated by labor and material mechanisms, not a primary signal. Signal priority: **scope → property context → geography.**
- **Geography is weak as a main effect but may be materially important for labor-intensive scopes.** This qualifier is a *testable claim* (Stage 7), not an assumption to hardcode.
- **External benchmarks (Cost To Renovate, Property Blueprint, House Remodel Cost, Angi-style guides) are priors / fallback bounds / reconciliation layers — never observed training rows.** Cost To Renovate is a state-multiplier expansion, not independent ZIP-level evidence.
- **Point estimates are not the product.** The deliverable is a quantile/interval contract with provenance and confidence labels.
- **Validation must be harder than production.** Random k-fold is treated as invalid for reliability claims because line items from the same asset/project/vendor/period are correlated.

---

## 2. The execution loop (read this before touching code)

### 2.1 Per-stage loop

```
for stage in STAGES:
    assert entry_preconditions(stage)        # else HALT with PRECONDITION_FAIL
    plan(stage)                              # write a short plan to the stage report
    implement(stage)
    results = run_acceptance(stage)          # objective, scripted checks
    attempts = 0
    while results.has_red and attempts < CORRECTION_BUDGET[stage]:
        diagnosis = diagnose(results)        # root-cause, not symptom
        apply_fix(diagnosis)                 # fix code/features/data-contract, NOT the test
        results = run_acceptance(stage)
        attempts += 1
    if results.all_green:
        checkpoint_commit(stage)
        append_stage_report(stage, results, status="GREEN")
        continue
    else:
        append_stage_report(stage, results, status="BLOCKER")
        HALT_AND_SURFACE(stage)              # do not advance
```

### 2.2 Correction budget

`CORRECTION_BUDGET` defaults to **4 attempts per stage**. A single attempt = one diagnose→fix→re-test cycle. If exhausted, halt with a `BLOCKER` report containing: the failing criteria, the last three diagnoses tried, and a specific human-decision question. Do not silently continue.

### 2.3 What "self-correction" may touch

A correction may modify: model code, feature engineering, data-contract logic, calibration windowing, interval construction, or the report. A correction may **add** test cases.

### 2.4 Anti-gaming guard (hard invariant)

Acceptance criteria are **strengthen-only**. A self-correction may never:

- delete, loosen, skip, `xfail`, or comment out an acceptance check to turn a stage green;
- widen a numeric threshold (e.g., raise an allowed-miscoverage tolerance) to pass;
- replace a hard grouped/temporal split with an easier split to inflate a metric;
- narrow the evaluation set to the rows the model happens to fit.

If you believe an acceptance criterion is itself **wrong**, stop and raise it as a `SPEC_QUESTION` for human review with your reasoning. Changing a criterion requires an explicit human "approved" in the report. Gaming the gate is a worse failure than halting.

### 2.5 Conservative-default invariant

When a value, threshold, or data interpretation is uncertain, choose the option that **widens intervals / admits more uncertainty / flags for human review**, and tag the choice `# REVIEW:` with a one-line justification. Never resolve ambiguity in the direction of false precision.

---

## 3. Cross-cutting invariants (every stage must preserve)

1. **One canonical cost per modeling row**, or the row is excluded with a logged reason.
2. **One canonical date per row, or an explicit `date_quality_flag`.** Expensify batch-sentinel timestamps must be detected and flagged, never trusted as event time.
3. **One canonical asset/project link per row, or an `unresolved_provenance` flag.**
4. **Geography is derived from asset/project location, never billing/shipping address.** Any row whose geography cannot be resolved to the asset location is flagged, not guessed.
5. **Every benchmark-derived row is labeled `source_type = benchmark`** and is never mixed into the observed-transaction training set.
6. **Every train/test split keeps asset, project, and vendor groups intact.** No group spans the split.
7. **`job_size` is a pre-prediction feature** (see §4), never derived from predicted or actual cost. Bucketing coverage by predicted cost is forbidden (circularity).
8. **Every emitted interval/quantile artifact carries its calibration provenance** (§5). A bare static conformal quantile is not a valid artifact.
9. **Offline-by-default.** Any live API calls (Census Geocoder, BLS/FRED, FEMA/OpenFEMA, Overpass, municipal permit endpoints) are gated behind `REALBOOKS_LIVE_TESTS=1` and have offline fixtures for unit tests.

---

## 4. Shared definitions (resolve once, in Stage 0; reuse everywhere)

- **`job_size`** — a pre-prediction scalar bucket used for coverage stratification and the §5 conditional gate. Source it, in priority order, from: (a) gross floor area / square footage if present; (b) count of line items or distinct scope tiers in the project; (c) `# REVIEW:` fallback to a coarse small/medium/large bucket from a defensible non-cost field. **It must not be a function of cost.** If no non-cost size signal exists, record that as a Stage-0 finding and flag that size-conditional coverage cannot yet be evaluated.
- **`scope_tier`** — the existing closed three-tier controlled vocabulary. Do not invent new tiers.
- **grouped split keys** — `asset_id`, `project_id`, `vendor_id`, and a temporal key (event date or, if defective, ingestion-corrected date with `date_quality_flag`).
- **calibration mass** — count of qualified, exchangeable calibration rows available for a given (window, grouping) combination.

---

## 5. The calibration artifact (used from Stage 2 onward)

Every interval/quantile estimator emits a **versioned calibration artifact**, never a static quantile. Required fields:

```
calibration_window_start
calibration_window_end
n_calibration_rows
grouping_strategy            # global | scope_tier | scope_tier×size | scope×region (only if mass permits)
coverage_level              # nominal, e.g. 0.90
model_version
feature_version
generated_at
# drift / trust fields (REQUIRED — see refinement):
recent_vs_historical_coverage_delta   # empirical coverage on recent holdout minus on historical holdout
exchangeability_flag                  # PASS | WARN | FAIL based on the delta vs tolerance
fallback_action                       # what the serving layer does on WARN/FAIL (e.g., widen, degrade, route-to-human)
```

A calibration artifact with `exchangeability_flag = FAIL` must not silently serve; the `fallback_action` must be exercised and logged.

---

## 6. Stages

> Ordering note: the original roadmap separated "time-aware recalibration" and "heteroscedastic intervals" into two stages. **They are merged here (Stage 3)** because rolling-window freshness and conditional grouping both consume the same scarce calibration mass and must be decided jointly, not sequentially. Do not re-split them.

### Stage 0 — Repo grounding + data-trust contract

**This prompt was authored without live access to the repo. Stage 0 exists to remove every assumption.**

**Work:**
1. **Discover actual state.** Inventory the repo: existing modules, the canonical price path, the Receipt→Transaction→Project→Asset join code, current test layout, existing ADRs (esp. 0005), existing Pandera/GE usage, how scope vocabulary and benchmarks are represented today. Produce a `STAGE0_GROUNDING.md` that maps *intended* concepts in this prompt to *actual* repo symbols/paths. Where a concept has no home yet, say so.
2. **HALT for confirmation.** After writing the grounding map, stop and surface it. Do **not** generate downstream code until the human confirms or corrects the mapping. (This is a deliberate precondition gate, not a failure.)
3. On confirmation: implement **Pandera** contracts on the modeling DataFrame enforcing invariants §3.1–§3.7: canonical cost, canonical-date-or-flag, canonical-link-or-flag, asset-derived geography, benchmark labeling, group-intact split keys, and `job_size` as a non-cost feature. Add provenance columns. Detect Expensify batch-sentinel timestamps. Cross-check receipt geography against asset location via Census Geocoder (live-gated, offline fixture for tests).
4. Defer Great Expectations unless the repo already has a warehouse-style validation layer; Pandera first.
5. **Measure the real per-cell mass distribution and propose thresholds (do this on the validated, flagged modeling rows — after step 3).** For each candidate grouping level used downstream — `global`, `scope_tier`, `scope_tier × job_size`, `scope × region`, and the split keys `asset_id` / `project_id` / `vendor_id` — compute the cell-count distribution: number of cells, and the min / 25th / median / 75th / max qualified-row count per cell, plus the count and share of cells below candidate thresholds. From this, **propose** (do not freeze):
   - the **Stage 3 calibration-mass gate** (the minimum qualified rows to descend to each grouping level), set from where the distribution actually supports a stable quantile rather than the placeholder `≥ 100`;
   - the **finest grouping level that has any viable mass at all** (e.g., if no `scope × region` cell clears the gate, say so now so Stage 3 does not promise region-conditional coverage);
   - a realistic **rolling-window length** for Stage 3, inferred from how much recent mass accrues per month/quarter;
   - whether **size-conditional coverage is evaluable yet** given `job_size` cell counts.
   Write all of this to `STAGE0_THRESHOLDS.md` as *proposed* values with the supporting counts, and **HALT for human confirmation before any downstream gate treats them as frozen.** Until confirmed, the §6 numeric defaults remain `# REVIEW:` placeholders and no stage that depends on them may run.

**Acceptance criteria (all must pass):**
- `STAGE0_GROUNDING.md` exists and maps every §4 definition to a concrete repo symbol or an explicit "does not exist yet."
- Human confirmation recorded in the stage report before any non-contract code was written.
- Pandera schema rejects synthetic violation fixtures for each of §3.1–§3.7 (one targeted failing fixture per invariant).
- < 5% of real modeling rows end up with unresolved geography or sentinel timestamps **after** flagging; the exact % is reported (not assumed).
- `job_size` provenance documented; if no non-cost size signal exists, that limitation is explicitly recorded.
- `STAGE0_THRESHOLDS.md` exists with the per-cell count distribution for every downstream grouping and split key, and proposes the Stage 3 mass gate, the finest viable grouping level, a rolling-window length, and a verdict on size-conditional evaluability — each tied to the actual counts, not assumed.
- Human confirmation of the proposed thresholds is recorded before any stage consuming them runs; until then they stay flagged as placeholders.

### Stage 1 — Honest baseline under hard splits

**Entry precondition:** Stage 0 green.

**Work:** Build the dumb-but-honest baselines: median-cost by `scope_tier` / scope category, with fallback to coarser tier, then to benchmark-adjusted global median. Evaluate under **asset-held-out, project-held-out, vendor-held-out, and time-held-out** splits.

**Acceptance criteria:**
- All four grouped/temporal splits implemented; no group spans a split (assert programmatically).
- Metric stack computed and reported: **MAE on dollar cost, MAE on log-cost, median error, signed bias, underestimation rate, high-cost-tail miss rate.** MAPE may be reported only as a deprecated secondary with a logged warning; it must not be the headline.
- The random-CV-vs-grouped-CV error gap is reported explicitly (this quantifies leakage in any naive baseline).
- Baseline is reproducible from a pinned seed + feature_version.

### Stage 2 — Provisional marginal intervals (scaffold only)

**Entry precondition:** Stage 1 green.

**Work:** Wrap the selected baseline in **split conformal** for marginal coverage. Emit the §5 calibration artifact. **Label these intervals `provisional_marginal`** in code and in any output.

**Acceptance criteria:**
- Global empirical coverage within tolerance of nominal on held-out data.
- Coverage **reported** (not necessarily passing) broken down by `scope_tier` and by `job_size` bucket — to expose, not hide, the expected blunt-instrument failure (too wide for small jobs, too narrow for large).
- Output and artifact both carry the `provisional_marginal` label; nothing in the codebase describes these as conditionally reliable.
- Calibration artifact emitted with all §5 fields populated (drift fields may be `WARN`/unset at this stage but the fields must exist).

### Stage 3 — Conditional **and** time-aware intervals (merged, mass-gated)

**Entry precondition:** Stage 2 green.

**Work:** Replace provisional marginal intervals with intervals that are **simultaneously** heteroscedastic-conditional and time-fresh, **governed by a single calibration-mass gate**:

- Move to **CQR** or **pooled/Mondrian conformal**, with grouping granularity selected by available mass: `global → scope_tier → scope_tier×job_size → scope×region` — descend a level **only when that cell's calibration mass clears the minimum confirmed in `STAGE0_THRESHOLDS.md`** (the placeholder `≥ 100` applies only if Stage 0 measurement was skipped or the human accepted it). Do not descend to a grouping level Stage 0 already showed has no viable cells.
- Use **rolling-window or expanding-window** calibration chosen by recent mass: rolling when recent mass suffices, expanding/pooled when it doesn't. Freshness and conditionality are decided together — never narrow the window so far that the chosen grouping loses its mass.
- Track empirical coverage by prediction month/quarter; recompute conformal quantiles on a fixed cadence; populate the §5 drift fields (`recent_vs_historical_coverage_delta`, `exchangeability_flag`, `fallback_action`).

**Acceptance criteria:**
- Promotion criterion is **per-scope and per-`job_size` coverage with acceptable width**, not just global coverage. A grouping level is used only where its mass gate passed; under-mass cells are pooled upward (documented).
- `exchangeability_flag` is computed from the recent-vs-historical coverage delta; a `FAIL` triggers and logs the `fallback_action` (verified by a test that injects a synthetic price-regime shift and asserts the fallback fires).
- No calibration window is narrowed below the mass its grouping requires (assert the joint gate, not two independent gates).
- A **promotion-gating coverage regression** exists: a new calibration artifact may not be promoted unless it still covers a frozen historical holdout at nominal. Versioning without this gate is rejected.

### Stage 4 — Benchmark fusion

**Entry precondition:** Stage 3 green.

**Work:** Integrate external benchmarks as **priors / fallback bounds / reconciliation layers**. Property-Blueprint-style line-item structure may inform priors. **Cost To Renovate stays a state-level adjustment/sanity bound, never training data.** Track internal-minus-benchmark residuals per scope/region as a drift and reconciliation signal.

**Acceptance criteria:**
- A test asserts no `source_type = benchmark` row enters the observed-transaction training set (invariant §3.5).
- Benchmark influence degrades gracefully with internal mass (more internal data per cell → less benchmark pull); demonstrated on a fixture.
- Internal-minus-benchmark residual series is emitted per scope/region.
- Removing benchmarks entirely still yields a runnable model (benchmarks augment, never gate, the pipeline).

### Stage 5 — Canonical geography-mechanism buildout (availability-gated)

**Entry precondition:** Stage 4 green.

**Work:** Decompose "geography" into mechanisms, **each gated on real feature availability** — no empty scientific-looking columns. Each mechanism must carry source, resolution, freshness, and missingness profile.

| Mechanism | First-pass source | Build status |
|---|---|---|
| Labor cost index | BLS OEWS / ECI / RSMeans (if licensed) | **Build now** |
| Material cost index | BLS/FRED PPI construction materials | **Build now** |
| Administrative location | ZIP/county/CBSA/state | Available, **weak proxy — do not overinterpret** |
| **Permit cost** | Municipal fee schedules / permit-cost data | **Build now if geographically concentrated** (split from friction) |
| **Permit friction** (delay/rework/discretionary review) | — | **Research/proxy only** |
| Property/site access | Internal project/property fields | Requires schema change — gate on existence |
| Demand pressure | Permit volume, housing activity, local construction employment | Optional proxy |

> Refinement: **permit cost ≠ permit friction.** Fee schedules and permit-cost data are often available (especially for a Florida/Sarasota-concentrated book); friction-as-experienced-delay is not. Build the cost feature where sourceable; keep friction research-only.

**Acceptance criteria:**
- `labor_cost_index` and `material_cost_index` built, sourced, and provenance-stamped.
- Every other mechanism is either populated **with a documented source/resolution/freshness/missingness profile** or explicitly marked `unavailable` — never backfilled with county/state labels and passed off as mechanistic (assert: no mechanism column is silently equal to administrative location).
- Permit cost and permit friction are distinct symbols; friction is not faked from cost.

### Stage 6 — ADR-critical interaction test (with power report)

**Entry precondition:** Stage 5 green. **This stage produces evidence that governs the ADR; it is not optional research.**

**Work:** Test whether geography-through-labor matters by comparing:

- **Base:** `log_cost ~ scope + context + labor_cost_index + material_cost_index + geography_controls`
- **Interaction:** base `+ scope_tier:labor_cost_index` (and/or `labor_intensity:labor_cost_index`)

Evaluate whether the interaction improves **grouped-CV error, interval coverage, or upper-tail error** meaningfully.

**Refinement — mandatory power/sensitivity report.** Under hard grouped/vendor/time splits on sparse data, an interaction term is exactly the effect grouped CV may fail to detect even when real. Therefore a null result is **ambiguous** and must be disambiguated:

- Report whether the grouped-CV setup **could have detected** an effect of plausible size (minimum detectable effect / sensitivity analysis, e.g., via injected synthetic interaction of known magnitude, or analytic power given effective n).
- The stage's output must distinguish **"tested and found weak"** from **"underpowered to test."**

**Acceptance criteria:**
- Both models fit and compared under the same grouped/temporal splits.
- Promotion of the interaction term requires a *material* improvement in grouped-CV performance, calibration, or upper-tail error (define the threshold up front; `# REVIEW:` any change).
- A power/sensitivity result is emitted; the ADR-facing summary explicitly labels the conclusion as `INTERACTION_SUPPORTED`, `INTERACTION_WEAK_ADEQUATELY_POWERED`, or `INTERACTION_UNDERPOWERED`.
- **The ADR text is not finalized if the result is `UNDERPOWERED`** — instead, a re-evaluation trigger is recorded (named condition: e.g., "re-run when ≥ N qualified labor-intensive rows per metro accumulate").

### Stage 7 — Explanation & research diagnostics (only if warranted)

**Entry precondition:** Stage 6 green **and** Stage 6 result is `INTERACTION_SUPPORTED`. If Stage 6 is weak-but-powered or underpowered, **skip Stage 7** and record why.

**Work:** Only now use SHAP interaction values, ALE, functional ANOVA, GWR / Bayesian SVC to **explain/visualize** the established interaction. These live in `experiments/`, not the canonical estimator path.

**Acceptance criteria:**
- Nothing in `experiments/` is imported by the canonical price path (assert no production dependency on research diagnostics).
- Each diagnostic is annotated as *explanation of the model*, not a causal claim, with a note on scope–geography correlation distorting attribution.

---

## 7. Per-stage report format (append one block per stage)

```
## STAGE <n> — <name> — <GREEN | BLOCKER | HALT/PRECONDITION>
Plan: <2–4 lines>
What changed: <files, symbols, features>
Acceptance results: <each criterion: PASS/FAIL + the number that decided it>
Self-corrections: <attempt count; root cause of each; what was fixed>
REVIEW flags raised: <conservative-default choices, with justification>
SPEC_QUESTIONs raised: <if any acceptance criterion was challenged — needs human approval>
Re-evaluation triggers recorded: <named conditions, esp. Stage 6>
Checkpoint commit: <hash / message>
```

## 8. Final stop conditions

Halt and surface (do not advance) on any of: a `BLOCKER` after the correction budget; a `PRECONDITION_FAIL`; a raised `SPEC_QUESTION` awaiting human approval; or any attempt by your own loop to satisfy a gate by weakening it (§2.4). On clean completion of Stage 6 (and Stage 7 if warranted), emit a final summary mapping each invariant (§3) to the test that enforces it, and list every open `REVIEW` flag and re-evaluation trigger for human sign-off (Aaron / Michael / Olga).

---

### Notes you should honor, not just read
- Ground before you generate. Stage 0's HALT is a feature.
- Prefer widening uncertainty to inventing precision, every time.
- A halted stage with an honest BLOCKER is a success of this loop. A green stage bought by softening a check is a failure of it.

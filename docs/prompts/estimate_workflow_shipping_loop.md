# Estimate-Request Workflow Shipping Loop

**Path (target):** `docs/prompts/estimate_workflow_shipping_loop.md`
**Repo:** `realbooks-regional-cost-model`
**Loop class:** staged executable loop, product-shipping (not modeling-promotion)
**Canonical serving entry point:** `pricing.resolve_price_for_location()`
**Author gate owners:** Aaron (ADR sign-off / governance), Olga (data contract sign-off), Michael (review), Sasha/Alexander (backend join path)
**Gate-owner correction (2026-07-09):** no sign-off chain exists in practice — Raymond is the sole decision-maker for every gate above; the names are retained as originally drafted for traceability.

---

## 0. Framing (read before executing)

This loop is **not** a modeling-promotion loop. The refined-category baseline is already
promoted and the suite is green. The bottleneck is now **data volume**, not model quality.
The correct near-term product is a **transparent, range-based estimator with explicit
confidence, fallback level, and manual-review flags** — not a black-box model pretending to
know more than the current book supports.

The single blunt objective of this loop:

> Ship an internal estimate-request workflow, capture every request with provenance, wire a
> reconciliation path against actuals, and **do not reopen a modeling promotion loop** until
> the backfill governance decision is resolved **and** a preregistered actuals threshold is met.

Two prior distinctions remain binding throughout:

- **"sourced-and-wired ≠ informative"** — a field being present in the response contract does
  not mean it carries signal. Confidence and support must reflect the data, not the plumbing.
- **"not-measurable ≠ not-there"** — absence of measurable signal (e.g. `scope × labor_cost_index`
  returning `INTERACTION_UNDERPOWERED`) is reported honestly, never silently imputed away.

Signal priority is unchanged: **scope → property context → geography.** Geography is a
benchmark-grade adjustment, not the dominant axis. Any UI or contract that visually implies
geography is the primary driver is a **defect**, not a feature.

---

## Phase 0 run log

- **Run 1 (`cd9e0e8`): `GROUNDING_MISMATCH: assertion 1`.** 6/7 passed. Assertion 1 as originally
  written tested *universal conformance* (all live surfaces already route through the resolver)
  rather than the correct grounding question (*canonical path exists + legacy surfaces
  dispositioned*). The Streamlit demo computes via `modeling.grouped_estimator.GroupedMedianEstimator`
  directly (`app/demo_streamlit_app.py:161`; docstring at `line 9` disclaims the canonical path);
  the K5 CLI likewise serves through `models/`. **Amendment (this revision):** assertion 1 rescoped
  to existence-plus-disposition (passes under ADR 0001); demo convergence relocated to a hard
  **Stage 3 exit criterion**. Same run also corrected in this revision: backfill closure mechanism
  (test-enforced absence, **not** a config flag); ADR number confirmed **0011**; 0004/0005 subject
  labels deferred to the grounding report (strategic-brief labels were inaccurate); and the
  Receipt → … → Asset join confirmed **blocked** (`project_id` empty on all 1,169 rows) → Stage 5
  uses the documented stub. Evidence: `docs/prompts/_grounding/estimate_workflow.md`.

---

## Global invariants (apply to every stage — violation = HALT)

- **G1 — Grounding before generation.** No code, schema, or ADR text is emitted before Phase 0
  passes. If any Phase 0 assertion fails, HALT and emit `GROUNDING_MISMATCH` with the specific
  failed assertion. (This guard exists because of the prior domain-mismatch incident where an
  out-of-domain report was generated against unverified repo state.)
- **G2 — No Cartesian ZIP reconstruction.** The ~119,500-row ZIP expansion is a Cartesian
  artifact. It must never be rebuilt, joined against, or logged as ZIP-level evidence. Request
  logging records **actual request granularity only**.
- **G3 — Honest reporting.** Never tune, widen, or narrow an interval, confidence, or support
  count to force a friendlier output. Null / underpowered / low-support results are surfaced,
  not smoothed.
- **G4 — Provenance is mandatory.** Every served estimate and every logged request carries the
  `source_type × cost_role` provenance split and a `fallback_level`. An estimate with no
  traceable provenance is a defect.
- **G5 — Validation stack is fixed.** Record boundary → **Pydantic v2**; frame-level schema →
  **Pandera**; cross-frame disjointness / mass reporting → **pytest**. New request/response and
  log schemas enter through this stack, in this order.
- **G6 — Human gates are hard.** A gate marked `HUMAN GATE` cannot be self-satisfied by the
  agent. The agent drafts; a named human approves; the approval is recorded by the repo's chosen
  governance mechanism — which may be a flag, an ADR status, or an amendment to a test-enforced
  prohibition, and is **not** assumed to be a config flag. The loop parks at the gate and does
  not simulate sign-off.

Status tokens this loop emits: `GROUNDING_OK`, `GROUNDING_MISMATCH`, `STAGE_PASS`,
`STAGE_BLOCKED`, `AWAITING_HUMAN_GATE`, `ACTUALS_UNDERPOWERED`, `READY_FOR_MODELING_LOOP`.

---

## Phase 0 — Repo grounding (blocking; no generation before this passes)

**Objective.** Confirm the live repo state matches every assumption this loop depends on.
Assert, do not assume. Emit a grounding report at `docs/prompts/_grounding/estimate_workflow.md`.

**Assertions to verify (each PASS/FAIL with the file/line evidence):**

1. **Canonical path exists and is designated.** `pricing.resolve_price_for_location()` exists and
   is the *designated* single canonical serving path. Pre-existing non-canonical serving surfaces
   (the Streamlit demo, the K5 CLI) are acceptable **at grounding time** only if recorded as
   non-canonical support layers under an accepted ADR (ADR 0001 records this disposition).
   Converging the **demo** onto the canonical path is a **Stage 3 exit criterion**, not a grounding
   precondition. FAIL only if: the resolver is absent or not designated canonical, **or** a live
   serving surface bypasses it with **no** accepting ADR. Grounding confirms the bypass is
   dispositioned and tracked — it is not the place to *fix* it.
2. The refined-category baseline (`refined_service_category` promotion) is the active baseline,
   and the full suite is green on a clean checkout.
3. `purchase_channel` intake exists and its accepted values are enumerable from the enum in the
   repo, not guessed.
4. The `source_type × cost_role` provenance machinery is present and produces a `fallback_level`
   (or equivalent) that the serving path can already read.
5. The historical vendor-class backfill gate is **closed**. Confirm and record the enforcing
   mechanism verbatim. Note: closure is enforced by the **deliberate absence** of any enabling
   path, test-enforced — which is stronger than a flag set to `false`. Record the enforcing test,
   not a nonexistent flag.
6. Determine the **next available ADR number** by scanning the ADR dir. Confirmed **ADR 0011** for
   the new governance decision. Do **not** hardcode the subjects of existing ADRs from the
   strategic brief — the brief's labels for 0004/0005 are inaccurate; adopt the labels recorded in
   the grounding report.
7. Confirm the Receipt → Transaction → Project → Asset join path state. Current state: **open
   blocker** — `project_id` is empty on all 1,169 rows, so the join cannot be realized. Stage 5
   therefore uses the documented stub (see Stage 5), not a live join.

**Exit:**
- All 7 PASS → emit `GROUNDING_OK`, proceed to Stage 1.
- Any FAIL → emit `GROUNDING_MISMATCH: <assertion #>`, HALT. Do not proceed to any generation.

---

## Stage 1 — Backfill governance ADR (HUMAN GATE — draft only)

**Objective.** Convert the one remaining **non-technical** decision — whether historical
vendor-class backfill is permitted under current governance logic — into a reviewable ADR.
This is an accountability decision, not a code change.

**Dependency note.** This stage does **not** block Stages 2–4. The serving path, demo, and
logging can ship regardless of the backfill decision, because backfill affects *training data*,
not the serving contract. Stage 1 exists here because it **gates the next modeling loop**
(Stage 5 exit), and it should be opened early so the human decision runs in parallel with build.

**Actions:**
1. Author `docs/adr/0011-historical-vendor-class-backfill-governance.md` as a **new** ADR. Do not
   edit or reopen ADR 0004 — it is occupied and closed.
2. State the decision cleanly: *is historical vendor-class backfill allowed, under what
   conditions, and by what mechanism is the answer recorded?* Note the current mechanism is a
   **test-enforced prohibition** (absence of any enabling path), so an *approve* outcome means
   amending that prohibition — there is no flag to flip to `true`.
3. Include: context (why the gate was closed), the specific governance risk backfill would
   introduce, the provenance implications (`source_type × cost_role` — backfilled rows must be
   distinguishable from observed rows), and explicit **re-evaluation triggers** (what future
   evidence would flip the decision).
4. Present both outcomes (allow / disallow) with their consequences. Do not pre-decide.

**Anti-gaming guard:** the agent MUST NOT weaken the enforcing test, imply approval, or treat a
drafted ADR as an accepted ADR. A deferred ADR is a valid artifact and an acceptable resting state.

**Exit:** ADR drafted → emit `AWAITING_HUMAN_GATE: ADR-0011 (Aaron)`. Park. Continue to Stage 2.

---

## Stage 2 — Callable estimator service (one stable contract)

**Objective.** Expose exactly one stable callable (function + thin API route) that wraps
`pricing.resolve_price_for_location()`. No second estimation path. No logic in the route that
belongs in `pricing/`.

**Request contract (Pydantic v2 model — G5):**

```
location            # ZIP or city; validated, not free-text-trusted
service_category
sub_category
job_context         # scope-first payload: room/job type, finish tier, quantity, property context
purchase_channel    # optional; values constrained to Phase 0 #3 enumeration
```

**Response contract (Pydantic v2 model — G5):**

```
predicted_cost
range               # explicit interval — the interval IS the product, not a decoration
confidence
fallback_level      # from provenance machinery (Phase 0 #4)
support             # n backing the estimate; low support must be visible, not hidden (G3)
provenance          # source_type × cost_role split (G4)
warnings[]          # e.g. "low support", "geography fallback", "single-metro concentration"
manual_review       # bool flag; true when support/fallback cross preregistered thresholds
```

**Anti-gaming guards:**
- Confidence and `support` are read from the model/provenance layer, never fabricated to make a
  response look authoritative (G3, "sourced-and-wired ≠ informative").
- When the resolver returns a fallback or underpowered result, the response says so in `warnings`
  and sets `manual_review` — it does not paper over it with a plausible point estimate.
- The route adds **zero** modeling logic; it is transport + validation only.

**Exit:** contract models pass Pydantic v2 + Pandera + pytest; route returns a well-formed
response for (a) a well-supported input, (b) a low-support input, (c) a fallback-to-geography
input. All three must expose the correct `fallback_level`/`warnings`/`manual_review`. →
`STAGE_PASS: service`.

---

## Stage 3 — Internal demo UI + demo convergence (Streamlit, transparent by construction)

**Objective.** A simple internal form that renders the Stage 2 contract honestly, **and** the
point at which the demo is converged onto the canonical path. Repo reality at grounding: the demo
currently computes via `modeling.grouped_estimator.GroupedMedianEstimator` directly
(`app/demo_streamlit_app.py:161`) and its docstring (`line 9`) disclaims the canonical path. This
stage **removes that bypass** — the demo must serve **exclusively** through the Stage-2 service
contract, which wraps `pricing.resolve_price_for_location()`.

**Form inputs:** ZIP / city · room or job type · item / refined category ·
optional finish tier / quantity · optional purchase channel.

**Result panel (must render, not hide):**
- point estimate **with its range**, presented as co-equal — never the point alone;
- `confidence` and `support` (n);
- `fallback_level`, shown as plain language ("estimate is a regional fallback", etc.);
- `warnings[]`;
- a visible **manual-review** banner when the flag is set.

**Design guard (signal priority — scope → property context → geography):** the UI must not
foreground geography as the primary driver. Scope/property-context inputs lead; geography is
presented as an adjustment. A demo that markets geographic precision the model does not have is a
defect, per the validated product/engineering inversion.

**Exit (all required):**
- demo renders all three Stage 2 test cases with correct, honest surfacing;
- the direct `GroupedMedianEstimator` instantiation at `app/demo_streamlit_app.py:161` is removed
  and the `line 9` docstring updated; a grep for `GroupedMedianEstimator` (and any `models/` /
  `modeling/` estimator) under `app/` returns **zero** live callers;
- the demo's numbers now originate from the Stage-2 contract only.

→ `STAGE_PASS: demo`. This is the point at which assertion 1's strong form ("no live serving
surface bypasses the resolver") becomes true for the demo and can be enforced as-is by future
loops.

**K5 CLI (open decision — default recorded here):** the CLI also serves through `models/`. Default
disposition: **record it as a known non-canonical surface** (tracked follow-up / ADR note) with a
re-evaluation trigger if it ever becomes a user-facing serving surface — it is a developer tool
outside this product-shipping loop's scope. Flip to *converge now* if a single serving path across
**all** surfaces is required before Stage 5.

---

## Stage 4 — Estimate-request capture (highest-value data stream)

**Objective.** Log **every** estimate request. This is now the most valuable data the product can
generate: it is how the model graduates from a small historical dataset to a learning product.

**Log record (Pydantic v2 → Pandera → pytest — G5):**

```
request_id
ts_request          # true event time; keep economic-date vs entry-timestamp discipline
inputs              # full validated request payload
output              # full served response (estimate, range, confidence, fallback, support, warnings, manual_review)
provenance          # source_type × cost_role at serve time (G4)
actual_cost         # nullable — filled later via Stage 5 reconciliation
actual_source       # nullable — how the actual was obtained
```

**Data contract:** treat the log schema as a **formal reviewable data contract** and route it to
**Olga** for sign-off before it is declared stable. Until signed, mark it `provisional` in-repo.

**Guards:**
- **G2** — log real request granularity only; never expand to or join against the Cartesian ZIP
  grid.
- Timestamp discipline — record the true economic/event time, not just an entry timestamp
  (the known Expensify batch-timestamp defect class).
- Property attribution — if inputs carry an address, do not conflate billing vs shipping address
  (known defect class); log what was actually supplied.

**Exit:** every served request produces exactly one validated log record; schema passes the stack;
contract sent to Olga → `STAGE_PASS: capture` (+ `AWAITING_HUMAN_GATE: log-contract (Olga)`).

---

## Stage 5 — Actuals reconciliation + modeling-loop gate (HARD GATE)

**Objective.** Wire the path that fills `actual_cost` when a true cost becomes known, then measure
calibration — and hold the line against reopening a modeling promotion loop prematurely.

**Actions:**
1. Reconciliation harness: match logged requests to realized costs via the
   Receipt → Transaction → Project → Asset join path. Per Phase 0 #7 this path is **confirmed
   blocked** (`project_id` empty on all 1,169 rows), so **stub it behind a documented gap** and
   emit the blocker explicitly. Do not fabricate a join or infer `project_id`.
2. Calibration report over records with actuals: interval coverage vs nominal, point error,
   support-stratified. Report honestly, including `ACTUALS_UNDERPOWERED` when n is too small — do
   not manufacture a calibration story from a handful of points (G3).

**HARD GATE — do not open the next modeling promotion loop until BOTH:**
- (a) the Stage 1 backfill ADR (ADR 0011) is **resolved** (approved or rejected), with the
  enforcing mechanism updated accordingly by a human (Aaron), **and**
- (b) captured actuals meet a **preregistered** threshold (record the chosen N and coverage
  criterion in this file *before* looking at results — no post-hoc threshold tuning).

**Exit:**
- Both conditions met → emit `READY_FOR_MODELING_LOOP` and stop; the next loop is a *separate*
  modeling-promotion artifact, not an extension of this one.
- Either unmet → emit `ACTUALS_UNDERPOWERED` or `AWAITING_HUMAN_GATE`, and **hold**. Holding is the
  correct, honest state — not a failure.

---

## Re-evaluation triggers (revisit this loop if any fire)

- Backfill ADR (0011) is approved → training-data assumptions change; revisit Stage 1's downstream
  implications before the modeling loop.
- `project_id` becomes populated (Receipt → … → Asset join realizable) → Stage 5 stub is replaced
  with a live join; re-run reconciliation.
- K5 CLI becomes a user-facing serving surface → converge it onto the canonical path; its
  non-canonical disposition no longer holds.
- Single-metro concentration (~99.3%) materially decreases as capture grows → the previously
  `INTERACTION_UNDERPOWERED` `scope × labor_cost_index` interaction may become identifiable;
  that is a *modeling-loop* trigger, evaluated there, not here.
- `manual_review` fires on a large fraction of live requests → support/fallback thresholds or the
  serving contract need review before scaling the demo.

---

## Sequencing summary

```
Phase 0  grounding ............................. blocking, no generation before pass
Stage 1  backfill ADR 0011 (draft) ............. HUMAN GATE (Aaron); parallel; gates Stage 5 exit
Stage 2  callable service ...................... ships now
Stage 3  demo UI + demo convergence ............ ships now; removes the line-161 bypass (hard exit)
Stage 4  request capture ....................... ships now; HUMAN GATE (Olga) on log contract
Stage 5  reconciliation + modeling gate ........ HARD GATE; stubbed join; holds until ADR + actuals ≥ N
```

**One-line instruction to the agent:** ground first, draft ADR 0011 and park it, ship the
single-contract service + honest demo (removing the demo's direct-estimator bypass) + full request
capture, wire actuals reconciliation as a documented stub (join is blocked), and **hold at the
modeling gate** until a human resolves the ADR and the preregistered actuals threshold is met.

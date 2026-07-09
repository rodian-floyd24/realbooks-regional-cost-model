# Estimate-Request Workflow Shipping Loop

**Path (target):** `docs/prompts/estimate_workflow_shipping_loop.md`
**Repo:** `realbooks-regional-cost-model`
**Loop class:** staged executable loop, product-shipping (not modeling-promotion)
**Canonical serving entry point:** `pricing.resolve_price_for_location()`
**Author gate owners:** Aaron (ADR sign-off / governance), Olga (data contract sign-off), Michael (review), Sasha/Alexander (backend join path)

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
  agent. The agent drafts; a named human approves; a config flag records the approval. The loop
  parks at the gate and does not simulate sign-off.

Status tokens this loop emits: `GROUNDING_OK`, `GROUNDING_MISMATCH`, `STAGE_PASS`,
`STAGE_BLOCKED`, `AWAITING_HUMAN_GATE`, `ACTUALS_UNDERPOWERED`, `READY_FOR_MODELING_LOOP`.

---

## Phase 0 — Repo grounding (blocking; no generation before this passes)

**Objective.** Confirm the live repo state matches every assumption this loop depends on.
Assert, do not assume. Emit a grounding report at `docs/prompts/_grounding/estimate_workflow.md`.

**Assertions to verify (each PASS/FAIL with the file/line evidence):**

1. `pricing.resolve_price_for_location()` exists and is the single canonical serving entry point
   (no live callers routing around it via `models/` or `modeling/`).
2. The refined-category baseline (`refined_service_category` promotion) is the active baseline,
   and the full suite is green on a clean checkout.
3. `purchase_channel` intake exists and its accepted values are enumerable from the repo, not
   guessed.
4. The `source_type × cost_role` provenance machinery is present and produces a `fallback_level`
   (or equivalent) that the serving path can already read.
5. The historical vendor-class backfill gate is **closed** — locate the config flag and confirm
   its current state. Record the flag name and value verbatim.
6. Determine the **next available ADR number** by scanning `docs/adr/` (or repo ADR dir).
   ADR 0004 is occupied (vendor backfill gate) and ADR 0005 is occupied (modeling thesis); the
   strategic brief provisionally suggested **ADR 0011** for the new governance decision — confirm
   the real next number, do not hardcode.
7. Confirm whether the Receipt → Transaction → Project → Asset join path is resolved or still the
   open blocker (Sasha/Alexander). This determines whether Stage 5 actuals reconciliation is
   wireable now or must be stubbed behind a documented gap.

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
1. Author `docs/adr/00NN-historical-vendor-class-backfill-governance.md` (NN from Phase 0 #6) as
   a **new** ADR. Do not edit or reopen ADR 0004 — it is occupied and closed.
2. State the decision cleanly: *is historical vendor-class backfill allowed, under what
   conditions, and what config flag records the answer?*
3. Include: context (why the gate was closed), the specific governance risk backfill would
   introduce, the provenance implications (`source_type × cost_role` — backfilled rows must be
   distinguishable from observed rows), and explicit **re-evaluation triggers** (what future
   evidence would flip the decision).
4. Present both outcomes (allow / disallow) with their consequences. Do not pre-decide.

**Anti-gaming guard:** the agent MUST NOT set the backfill flag, imply approval, or treat a
drafted ADR as an accepted ADR. A deferred ADR is a valid artifact and an acceptable resting state.

**Exit:** ADR drafted → emit `AWAITING_HUMAN_GATE: ADR-00NN (Aaron)`. Park. Continue to Stage 2.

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

## Stage 3 — Internal demo UI (Streamlit, transparent by construction)

**Objective.** A simple internal form that renders the Stage 2 contract honestly. Target remains
the established Streamlit demo showcasing calibrated intervals via
`pricing.resolve_price_for_location()`.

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

**Exit:** demo renders all three Stage 2 test cases with correct, honest surfacing → `STAGE_PASS: demo`.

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
   Receipt → Transaction → Project → Asset join path. If Phase 0 #7 flagged this path as still the
   open blocker, **stub it behind a documented gap** and emit the blocker explicitly rather than
   fabricating a join.
2. Calibration report over records with actuals: interval coverage vs nominal, point error,
   support-stratified. Report honestly, including `ACTUALS_UNDERPOWERED` when n is too small — do
   not manufacture a calibration story from a handful of points (G3).

**HARD GATE — do not open the next modeling promotion loop until BOTH:**
- (a) the Stage 1 backfill ADR is **resolved** (approved or rejected) with its config flag set by
  a human (Aaron), **and**
- (b) captured actuals meet a **preregistered** threshold (record the chosen N and coverage
  criterion in this file *before* looking at results — no post-hoc threshold tuning).

**Exit:**
- Both conditions met → emit `READY_FOR_MODELING_LOOP` and stop; the next loop is a *separate*
  modeling-promotion artifact, not an extension of this one.
- Either unmet → emit `ACTUALS_UNDERPOWERED` or `AWAITING_HUMAN_GATE`, and **hold**. Holding is the
  correct, honest state — not a failure.

---

## Re-evaluation triggers (revisit this loop if any fire)

- Backfill ADR is approved → training-data assumptions change; revisit Stage 1's downstream
  implications before the modeling loop.
- Receipt → … → Asset join path is resolved → Stage 5 stub is replaced with a live join;
  re-run reconciliation.
- Single-metro concentration (~99.3%) materially decreases as capture grows → the previously
  `INTERACTION_UNDERPOWERED` `scope × labor_cost_index` interaction may become identifiable;
  that is a *modeling-loop* trigger, evaluated there, not here.
- `manual_review` fires on a large fraction of live requests → support/fallback thresholds or the
  serving contract need review before scaling the demo.

---

## Sequencing summary

```
Phase 0  grounding ............................. blocking, no generation before pass
Stage 1  backfill ADR (draft) .................. HUMAN GATE (Aaron); parallel; gates Stage 5 exit
Stage 2  callable service ...................... ships now
Stage 3  demo UI ............................... ships now
Stage 4  request capture ....................... ships now; HUMAN GATE (Olga) on log contract
Stage 5  reconciliation + modeling gate ........ HARD GATE; holds until ADR resolved + actuals ≥ N
```

**One-line instruction to the agent:** ground first, draft the backfill ADR and park it, ship the
single-contract service + honest demo + full request capture, wire actuals reconciliation (stub if
the join is still blocked), and **hold at the modeling gate** until a human resolves the ADR and
the preregistered actuals threshold is met.

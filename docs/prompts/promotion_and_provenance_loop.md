# Promotion & Provenance Loop

> **Historical execution specification — superseded.** The vendor-backfill
> sections below preserve the preflight proposal that incorrectly targeted ADR
> 0004 and required named sign-off. Current governance is ADR 0011, Accepted on
> 2026-07-09 under five enforced conditions. Do not use the historical status or
> authority language below as current state.

**Repo:** `realbooks-regional-cost-model`
**Kind:** Claude Code specification — staged, self-correcting, mixed-gate.
**Companion to:** `docs/prompts/staged_reliability_loop.md`
**Governs:** promotion of `refined_service_category`, adoption of `purchase_channel`, and the ADR-0004-gated vendor-class backfill.
**Terminal artifact:** a green test suite on a merged branch, an updated model card, ADR 0004 written (in one of three terminal states), and a product-contract estimator that returns ranges + confidence + support + warnings.

---

## 0. Why this loop exists (the line it protects)

The conservative position is **not** "never backfill." It is: *do not let a convenient historical proxy become an unreviewed model input.* Every decision below is an instance of that line.

Three decisions are being resolved:

- **A — `refined_service_category`:** approve for the canonical baseline path. This is the first candidate that cleared the statistical protocol, so it becomes the best available default estimator. **Agent may self-approve on a green protocol re-run** (`AUTO_GATE`).
- **B — `purchase_channel`:** approve going forward as a product intake field. It is a product field, not just a modeling field; an operator/user can answer "retail material purchase, contracted service, or unknown." **Agent may self-wire** (`AUTO_GATE`).
- **C — vendor-based historical backfill:** **not** auto-approved. Allowed only under ADR 0004 and only if the team explicitly agrees to the strict constraints in Phase 4. **Hard human gate** (`HUMAN_GATE`). The agent prepares the ADR and the reversible machinery but **must not** promote backfilled rows into any estimator or training path without a recorded human approval.

The loop is therefore a hybrid: autonomous on stabilization, `refined_service_category`, and `purchase_channel`; hard-stopped on backfill.

---

## 1. Operating contract

**Gate types**
- `AUTO_GATE` — the agent proceeds and self-merges on a green suite, exactly as in the reliability loop.
- `HUMAN_GATE` — the agent stops, emits a decision packet, and does not advance the gated artifact until a named human sign-off is recorded in the relevant ADR. It may continue *non-gated* work in parallel.

**Status tokens** (one per phase, machine-readable, logged to `outputs/loop_status/promotion_provenance.json`):
`REPO_STABILIZED` · `STABILIZE_BLOCKED` · `REFINED_CATEGORY_PROMOTED` · `PROMOTION_UNDERPOWERED` · `PURCHASE_CHANNEL_WIRED` · `INTAKE_BLOCKED` · `BACKFILL_GATED_PENDING_ADR` · `BACKFILL_APPROVED` · `BACKFILL_REJECTED` · `PROVENANCE_SPLIT_UNDERPOWERED` · `PROVENANCE_SPLIT_REPORTED` · `PRODUCT_CONTRACT_LIVE` · `COLLECTION_LOOP_ARMED`

**Honest-null requirement.** Any phase that cannot meet its support threshold emits the underpowered token and records *what it would take to clear it* (the re-evaluation trigger). Underpowered is a valid terminal state for a phase; a fabricated pass is not. This is the same discipline as Stage 6's `INTERACTION_UNDERPOWERED` (MDE=∞): not-measurable ≠ not-there.

**Grounding requirement (run before Phase 1).** This spec was written against a remembered repo state. Before acting, the agent re-derives current truth and reconciles any drift, rather than trusting the description here:

```
git status --porcelain && git log --oneline -15
rg -n "resolve_price_for_location" src/
ls docs/adr/ docs/prompts/ outputs/canonical_expenses/
sed -n '1,80p' data/reference/README.md   # confirm the ~119.5k ZIP-Cartesian guardrail is intact
```
If any assumption below is stale (paths, entry point, existing ADRs, whether `refined_service_category` already cleared its protocol), the agent records the delta in `outputs/loop_status/preflight_delta.md` and adapts the affected phase. It does **not** silently proceed on a wrong premise.

**Invariants that hold across every phase (from ADR 0005 and the reference guardrails):**
- Signal priority is scope → property context → geography. Geography stays a benchmark-grade adjustment / fallback context field, never a promoted pricing signal, until the geography guardrail clears (≥2 metros, ≥100 *real observed* rows per metro; synthetic/seed rows do not count).
- No reconstruction of the ~119,500-row ZIP Cartesian expansion; no ZIP-level evidence claims from it.
- Validation stack is unchanged: Pydantic v2 at record boundaries → Pandera at frame level → pytest for cross-frame disjointness and mass reporting. New fields extend this stack; they do not bypass it.
- `sourced-and-wired ≠ informative`: wiring a field in is not evidence it carries signal. Promotion requires the field to clear the protocol, not merely exist.

---

## Phase 1 — Stabilize the repo so current truth is protected  · `AUTO_GATE`

**Rationale.** You cannot build a usable product on a repo whose guardrails only run locally. CI is what makes the model card, the geography non-promotion policy, the synthetic-data separation, the refined-category tests, and the job-table logic *binding* rather than aspirational.

**Actions.**
1. Add CI (`.github/workflows/ci.yml`) whose minimum job is:
   ```
   python -m compileall src scripts tests
   pytest -q
   ```
2. Confirm the guardrail tests are wired into that suite and actually fail when violated (a guardrail that cannot fail is not a guardrail):
   - geography non-promotion policy,
   - synthetic/seed vs real-observed separation,
   - refined-category tests,
   - job-level table logic,
   - the ZIP-Cartesian prohibition.
3. Push `origin main` to `RealBooks-Inc`. The company repo needs the model card, guardrails, archive cleanup, job-level table, and the refined-category finding *before* any product work starts.

**Exit gate.** CI green on the pushed branch → `REPO_STABILIZED`.
**Failure / escalation.** If a guardrail test does not fail under a deliberate violation, that is a `STABILIZE_BLOCKED` — fix the test before advancing; a false-green guardrail is worse than none.

---

## Phase 2 — Promote the first defensible improvement: `refined_service_category`  · `AUTO_GATE`

**Decision A.** `refined_service_category` is approved for the canonical baseline path. Wire it into the canonical baseline estimator so it becomes the default estimator, because it is the first candidate to clear the statistical protocol.

**Actions.**
1. Re-run the promotion protocol on current data (do not trust the remembered pass; `sourced-and-wired ≠ informative`). Emit the protocol result to `outputs/loop_status/refined_category_protocol.json` with n, effect, and interval.
2. If it clears: route `resolve_price_for_location()` (or the canonical baseline resolver it delegates to) through a `refined_service_category` median with calibrated interval as the top of the fallback hierarchy. Make the resolver return **why** it used a level:
   ```
   Used refined_service_category median because n=42 real observed rows met the support threshold.
   ```
   or
   ```
   Fell back to broad service_category because refined category had insufficient support.
   ```
3. Update the model card: refined category is the promoted default; geography remains non-promoted.

**Fallback hierarchy (explicit, resolver returns the level it landed on):**
```
1. refined_service_category  (support ≥ threshold)
2. broad service_category
3. job / scope prior          (if available)
4. benchmark / synthetic scenario prior  →  planning-only, flagged
5. manual review required
```

**Exit gate.** Protocol clears + resolver routes through it + model card updated + suite green → `REFINED_CATEGORY_PROMOTED`.
**Honest-null.** If the protocol does **not** clear on current data, emit `PROMOTION_UNDERPOWERED`, keep broad `service_category` as the default, and record the row count / support that would flip the decision. Do not promote a field that no longer clears just because a prior run did.

---

## Phase 3 — Approve `purchase_channel` going forward  · `AUTO_GATE`

**Decision B.** `purchase_channel` is added to intake even though historical vendor backfill (Phase 4) is a separate, gated question. It is a product field first.

The stored feature is the **coarse class only** — never a vendor identifier:

```python
from enum import Enum

class PurchaseChannel(str, Enum):
    retail_materials   = "retail_materials"
    contracted_service = "contracted_service"
    unknown            = "unknown"
```

**Actions.**
1. Add `purchase_channel` to the intake schema (Pydantic record boundary → Pandera frame schema). Default for unanswered/ambiguous intake is `unknown`, never a guessed class.
2. Add `purchase_channel_source` at the same time (defined fully in Phase 4). New intake rows carry:
   ```python
   class PurchaseChannelSource(str, Enum):
       operator_entered      = "operator_entered"
       vendor_class_backfill = "vendor_class_backfill"
   ```
   Forward intake writes `operator_entered`. Nothing writes `vendor_class_backfill` yet — that path stays dark until Phase 4 is approved.
3. Expose the intake question in product terms: *"Is this a retail material purchase, a contracted service, or unknown?"*

**Exit gate.** Field + source present in intake schema, `unknown`-safe, suite green → `PURCHASE_CHANNEL_WIRED`.
**Failure.** If the field cannot be added without forcing a class on ambiguous rows, that is `INTAKE_BLOCKED` — fix the default before advancing.

---

## Phase 4 — Vendor-class historical backfill  · `HUMAN_GATE` (ADR 0004)

**This phase does not self-merge a promotion.** The agent builds the reversible machinery and writes the ADR; a named human must approve before any backfilled row influences an estimate or a training table.

**The strict constraints ADR 0004 must encode (all mandatory for approval):**

1. **Estimator firewall.** `vendor_name` and `vendor_id` **never** enter the estimator. They may exist in raw/staging frames for the backfill ETL only. A pytest guardrail asserts the estimator's feature frame contains neither:
   ```python
   def test_estimator_never_sees_vendor_identifiers(baseline_feature_frame):
       forbidden = {"vendor_name", "vendor_id"}
       leaked = forbidden & set(baseline_feature_frame.columns)
       assert not leaked, f"ADR 0004 firewall breach: {leaked} reached the estimator."
   ```
2. **Coarse class only.** The stored feature is one of `retail_materials`, `contracted_service`, `unknown`. The vendor→class map lives in the backfill ETL, not in the estimator path.
3. **Ambiguity → `unknown`, never forced.** A vendor whose class cannot be assigned above a stated confidence threshold is `unknown`. Forcing ambiguous vendors into a class is the exact "convenient proxy becomes unreviewed input" failure this ADR exists to prevent.
   ```python
   def vendor_class(vendor_row, threshold: float) -> PurchaseChannel:
       cls, conf = classify_vendor(vendor_row)   # backfill ETL only
       return cls if conf >= threshold else PurchaseChannel.unknown
   ```
4. **Provenance is mandatory and distinct.** Every row carries `purchase_channel_source`:
   - backfilled rows → `"vendor_class_backfill"`
   - operator-entered rows → `"operator_entered"`
   This is a first-class column (Pydantic + Pandera enforced), consistent with the existing `source_type × cost_role` provenance model.
5. **Temporary-bridge semantics + re-evaluation trigger.** ADR 0004 states in writing that backfill is a temporary bridge, not the permanent source of truth, and names the trigger at which backfilled rows are down-weighted or dropped:
   > **Re-evaluation trigger (ADR 0004):** once `operator_entered` rows reach ≥ N per class, re-run the Phase 5 provenance split; if `operator_entered` and `vendor_class_backfill` estimates diverge beyond the stated tolerance, down-weight or drop backfilled rows from the estimator.

**Agent actions in this phase (all reversible, none self-promoting):**
- Implement the backfill ETL behind a feature flag that is **off** by default and gated on `ADR-0004: approved`.
- Write `docs/adr/0004-vendor-class-backfill.md` in `proposed` status containing all five constraints, the firewall test, the ambiguity rule, the provenance schema, and the re-evaluation trigger.
- Produce a decision packet at `outputs/loop_status/adr_0004_decision_packet.md` summarizing the tradeoff for the team: what backfill buys, what it risks, and the exact reversal path.

**Exit gates (three terminal states):**
- No recorded human approval yet → `BACKFILL_GATED_PENDING_ADR`. The loop continues to Phases 5–7 using **operator-entered rows only**; the backfill flag stays off.
- ADR 0004 marked `approved` by a named signer (e.g., Aaron for ADR sign-off) with all constraints intact → `BACKFILL_APPROVED`; enable the flag, run the ETL, tag rows `vendor_class_backfill`.
- ADR 0004 marked `rejected` → `BACKFILL_REJECTED`; delete the ETL flag path, keep `operator_entered` as the only channel source.

The agent must not convert `BACKFILL_GATED_PENDING_ADR` into `BACKFILL_APPROVED` on its own authority under any circumstance.

---

## Phase 5 — Provenance-split validation  · reporting gate

Validation reports results **separately** for operator-entered vs. backfilled rows once each stratum has enough data. This is what keeps the bridge honest: if the proxy is distorting estimates, the split is where it shows up.

**Actions.**
1. Stratify the existing reliability-loop validation by `purchase_channel_source`.
2. For each stratum compute the interval, coverage, and support count independently. Only emit a *comparison* (operator vs backfill divergence) once **both** strata reach n ≥ threshold.
3. If backfill is not approved, the backfill stratum is empty by construction — report the operator-entered stratum alone and mark the comparison not-yet-computable.

```python
def provenance_split_report(df, min_n: int):
    out = {}
    for src, g in df.groupby("purchase_channel_source"):
        out[src] = summarize_interval(g)          # interval, coverage, n
    both_ready = all(out.get(s, {}).get("n", 0) >= min_n
                     for s in ("operator_entered", "vendor_class_backfill"))
    out["comparison"] = compare(out) if both_ready else "UNDERPOWERED"
    return out
```

**Exit gate.** Both strata clear `min_n` and the comparison is written → `PROVENANCE_SPLIT_REPORTED`.
**Honest-null.** Otherwise `PROVENANCE_SPLIT_UNDERPOWERED`, with the per-stratum counts and the N needed to compute the comparison recorded. This directly feeds the ADR 0004 re-evaluation trigger.

---

## Phase 6 — Build the product around ranges, scope fields, and warnings  · `AUTO_GATE`

The estimator returns a **range with confidence, support, and warnings** — not a point estimate presented as a regional AI price.

**Input contract (minimum viable scope-item intake):**
`scope_item`, `refined_service_category`, `purchase_channel`, `quantity`, `unit`, `finish_level`, `zip_code`
(full set adds `room_or_area`, `service_category`, `urgency`, `property_type`).

**Output contract** — the resolver returns estimate + interval + confidence + support (with `purchase_channel_source` counts) + the fallback level it landed on + warnings, e.g.:

```json
{
  "estimate": { "point_estimate": 1100, "low": 650, "high": 1900, "currency": "USD" },
  "confidence": { "level": "low-medium",
    "reason": "Based on limited Sarasota-area historical line items. Geography is not validated." },
  "support": { "real_rows": 28, "operator_entered": 28, "vendor_class_backfill": 0,
    "synthetic_rows_used_for_training": 0, "geography_status": "not_promoted" },
  "fallback_level": "refined_service_category",
  "warnings": [
    "This is a planning estimate, not a contractor quote.",
    "Regional pricing is not validated with the current dataset.",
    "Large jobs may require manual review."
  ]
}
```

The product says *"Planning estimate: likely \$650–\$1,900, low-medium confidence, based on 28 similar real rows"* — never *"AI regional rehab estimate: \$1,100."*

**Manual-review lane.** The resolver returns a planning prior but flags `manual_review_recommended` when: support < threshold; `high/low` interval too wide; job total exceeds threshold; category unknown; `purchase_channel` unknown; `scope_item` unseen; or a synthetic/benchmark prior is the only source.

**Interval calibration at job grain.** Port the reliability-loop intervals from line grain to job-episode grain so the product reports Expected / Planning range / Confidence at the grain rehab budgeting actually uses.

**Public language guardrail (test-enforced).** Copy may say "Sarasota-informed rehab planning estimates with uncertainty ranges." It may **not** say "validated regional AI pricing" until the geography guardrail clears. Add a test that fails on the forbidden phrasing in product-facing strings.

**Exit gate.** Resolver returns the full contract, manual-review lane live, job-grain intervals in place, public-language test green → `PRODUCT_CONTRACT_LIVE`.

---

## Phase 7 — Collect better real data through product usage  · `AUTO_GATE`

Every estimate request becomes a structured record, closing the loop that lets the model outgrow the 2023 Sarasota accounting book:

```
estimate_request_id, input_scope_fields, estimate_returned, confidence,
human_override, actual_invoice_amount, receipt_link,
project_id, property_id, final_outcome_date
```

This creates: **estimate → human correction → actual cost → receipt → model table.** Persist requests to a canonical outputs table alongside the existing `outputs/canonical_expenses/*` artifacts, under the same Pydantic → Pandera → pytest stack, and preserve `purchase_channel_source` on every captured actual so Phase 5's split stays computable as data accumulates.

**Exit gate.** Request capture live, schema-validated, feeding a table the reliability loop can consume → `COLLECTION_LOOP_ARMED`.

---

## Terminal state & re-evaluation triggers

**Terminal artifact:** merged branch, green CI on `RealBooks-Inc`, updated model card, ADR 0004 in one of `{approved, rejected, proposed-pending}`, product-contract estimator returning ranges + confidence + support + warnings, and an armed data-collection loop.

**Named re-evaluation triggers (do not fire until met):**
- **Backfill down-weight/drop:** `operator_entered` ≥ N per class *and* Phase 5 divergence beyond tolerance → revisit ADR 0004.
- **Geography promotion:** ≥2 metros *and* ≥100 real observed rows per metro (synthetic/seed excluded) → only then reconsider geography as a promoted signal; until then it stays a fallback/context field.
- **Scope × labor interaction (deferred, from Stage 7):** ≥150 labor-intensive rows across ≥3 Florida metros plus metro-resolved BLS PPI → re-run the interaction test that currently returns `INTERACTION_UNDERPOWERED`.

Nothing in this loop promotes geography, promotes a field that fails its protocol on current data, or lets a vendor proxy reach the estimator without a recorded human decision. That is the line being protected.

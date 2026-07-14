# ADR 0011 — Governance of historical vendor-class backfill for `purchase_channel`

- **Status:** Accepted
- **Decision date:** 2026-07-09
- **Implementation:** implemented
- **Promotion:** n/a
- **Evidence:** Outcome A's five conditions are enforced; a fresh replay exactly reproduces the recorded 761-of-1,169 backfill with every classified row inside the approved mapping and confidence rule.
- **Related:** ADR 0004 (job-scope residualization — contains the original
  vendor-identity inference gate; occupied and closed, not reopened here),
  ADR 0010 (synthetic scenario prior — the provenance-separation precedent),
  `reports/repairs_maintenance_split_summary.md` (the finding that motivates
  backfill), `tests/test_vendor_backfill_gate.py` (the enforcing mechanism),
  `outputs/loop_status/promotion_provenance.json` (GATE_CLOSED record).

## Decision

**Is historical vendor-class backfill of `purchase_channel` allowed — under
what conditions — and by what mechanism is the answer recorded?**

Concretely: 436 of the 478 `repairs_maintenance / general_materials` rows
(the largest single block in the K5 book) are purchases from two retail
building-supply chains. A one-time ETL could classify each historical row's
`purchase_channel` (`retail_materials` | `contracted_service` | `unknown`)
from its vendor identity, filling a field that forward intake now collects
from operators. The question is whether that convenience is permissible
under the repo's governance line: *do not let a convenient historical proxy
become an unreviewed model input.*

## Context — why the gate is closed today

- ADR 0004 deliberately did **not** implement vendor-name inference: it
  risks encoding vendor identity into model features (privacy/fairness) and
  required a separate recorded decision.
- The promotion & provenance loop (2026-07-09) closed the gate in the
  strongest available form. **There is no config flag to flip.** Closure is
  enforced by the deliberate absence of any enabling path, guarded by
  `tests/test_vendor_backfill_gate.py`:
  - `test_no_backfill_feature_flag_exists` — no
    `enable_vendor_class_backfill` may exist anywhere in `src/`;
  - `test_nothing_writes_vendor_class_backfill` — an AST detector rejects
    any code that assigns `purchase_channel_source = "vendor_class_backfill"`;
  - `test_canonical_estimator_is_vendor_blind` — the resolver's output is
    proven identical with vendor columns dropped.
- Consequently, **an "allow" decision means amending a test-enforced
  prohibition** — a reviewed code change relaxing those guards under the
  conditions below — not setting a flag to `true`.

## The governance risk backfill introduces

The vendor→class map is a proxy built from procurement outcomes. If
backfilled rows are indistinguishable from operator answers, the proxy's
systematic errors (e.g., a retail chain also selling installation services;
a contractor invoicing through a retail account) become invisible model
input, and the Phase-5 provenance split loses the very contrast it exists
to measure. The failure mode is not the ETL being wrong — it is the ETL
being *unauditable after the fact*.

## Provenance implications (both outcomes)

`purchase_channel_source` is already first-class (Pydantic enum + Pandera
vocabulary): `operator_entered` | `vendor_class_backfill`. Backfilled rows
would be permanently distinguishable, the provenance-split harness
(`evaluation/provenance_split.py`) already reports the two strata
separately, and its comparison stays `UNDERPOWERED` until both strata reach
n ≥ 25. This machinery works today with an empty backfill stratum; approval
would populate it, rejection leaves it empty forever.

## Outcome A — ALLOW, under strict conditions

Backfill is permitted as a **temporary bridge**, only with all of:

1. **Estimator firewall (unchanged).** `vendor_id`/`vendor_name` never
   enter any estimator feature frame; the vendor→class map lives in the
   backfill ETL only. The vendor-blindness test stays.
2. **Coarse class only; ambiguity → `unknown`.** A vendor below a stated
   classification-confidence threshold is `unknown`, never forced.
3. **Mandatory provenance.** Every backfilled row carries
   `purchase_channel_source="vendor_class_backfill"`; the AST guard is
   amended to permit exactly the reviewed ETL module and nothing else.
4. **Temporary-bridge semantics.** Once `operator_entered` rows reach
   **≥ 25 per class**, the Phase-5 split is re-run; if strata diverge
   beyond the recorded tolerance (median divergence > 15%), backfilled
   rows are down-weighted or dropped from any estimator path.
5. **Acceptance recorded here.** This ADR's status moved to `Accepted` in the
   same change that amended the guards.

*Consequences:* the 478-row `general_materials` block becomes splittable
retroactively (the strongest known taxonomy lever on the historical book);
cost: a proxy enters the training lane, bounded by conditions 1–4, and the
guard amendment is a permanent widening that future reviewers must read.

### Execution-scope reconciliation

The 478-row `repairs_maintenance / general_materials` block motivated the
decision; it was not an execution limit. Outcome A permits the coarse
historical backfill wherever the same mapping, confidence threshold, provenance,
and estimator-firewall conditions hold. A read-only replay on the 1,169-row
historical frame exactly reproduces the recorded 761 classified rows: 475 in
the motivating block and 286 elsewhere. All 761 map to an approved coarse class
at confidence at least 0.90; the remaining 408 rows stay honest `unknown`s.

## Outcome B — DISALLOW

The prohibition stands as-is. `purchase_channel` accrues only through
operator intake going forward; the historical block stays unsplit until
enough operator-entered rows exist (the Phase-5 threshold, ≥ 25 per class,
doubles as the "when do we have enough forward data" marker).

*Consequences:* zero proxy risk and no guard changes; the cost is time —
the retail/contracted contrast on historical data is simply unavailable,
and the modeling gain identified in
`reports/repairs_maintenance_split_summary.md` waits on forward capture.

## Re-evaluation triggers (either outcome)

- `operator_entered` reaches ≥ 25 rows per class → run the provenance
  split; its result is evidence for revisiting this ADR in either
  direction.
- A second metro's transaction book lands → vendor mix changes; any
  approved vendor→class map must be re-validated before use there.
- The Phase-5 comparison, once computable, shows divergence beyond
  tolerance → immediate down-weight/drop per condition A4.

## Recording mechanism (explicit, per the shipping-loop spec)

The answer is recorded by: (1) this ADR's status line; and
(2) if Outcome A, a reviewed amendment to `tests/test_vendor_backfill_gate.py`
scoping the producer allowance to the approved ETL module. There is no
flag.

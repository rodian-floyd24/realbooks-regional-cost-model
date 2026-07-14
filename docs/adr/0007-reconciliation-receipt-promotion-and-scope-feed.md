# ADR 0007: Reconciliation promotes triaged receipts to ground truth and feeds scope

- **Status:** Accepted
- **Decision date:** 2026-07-11
- **Implementation:** partial
- **Promotion:** n/a
- **Evidence:** reconciliation and receipt promotion are landed, but extraction does not yet capture quantity, so the scope feed remains inactive for current receipts.

Relates to: ADR 0004 (job-scope residualization), ADR 0006 (geography is a
benchmark-grade adjustment, not the primary pricing signal)

## Context

The ingestion layer parses Expensify receipts into a triage audit table and
deliberately stops there: nothing is promoted into the cost model and every line
defaults to `needs_manual_review`. Separately, ADR 0004's scope residualizer is an
honest no-op on cleaned K5 because that data carries no numeric scope fields. Two
gaps, one shape — triaged receipt lines are precisely the missing line-item scope
evidence, but nothing decides which lines are genuine new economic events versus
duplicates of charges already in K5.

A parallel research line built a reconciliation/dedup layer that does exactly that:
classify each expense line against K5 (exact / probable / extract-unique), run
non-exact duplicate diagnostics (tax/rounding, split-receipt, refund, many-to-one),
and withhold high-confidence duplicates from canonical truth. Its cleaned-K5 schema
matches ours (`observation_id` / `service_category` / `amount` / `property_id` /
`vendor_id` / `zip_code`), so it ports directly.

## Decision

Adopt reconciliation as the promotion layer **downstream of triage**:

```
triage audit table -> triage_to_expense_rows -> reconcile_and_promote -> to_scope_frame
```

1. **Reuse, don't duplicate.** The existing parser, PII scrub, provenance stamping,
   and project-ZIP attribution stay; the adapter only reshapes *observed* lines
   (benchmark cost guides remain firewalled) and signs `is_return` negative so the
   refund diagnostic fires.
2. **Promotion stamps the highest provenance class.** Surviving lines are
   stamped `source_type=realbooks_transaction` /
   `cost_role=ground_truth_label` — the only combination the provenance rules
   admit as transaction truth (`data/provenance.py`) — and the frame is
   validated with `validate_cost_frame_provenance`. This classification is not
   a claim that extraction or reconciliation is error-free. High-confidence
   duplicates never enter the frame.
3. **Scope feed.** Reconciled per-line `quantity` is surfaced as the `scope_quantity`
   proxy, so ADR 0004's residualizer becomes scope-adjusted exactly when reconciled
   scope data is present, and stays a no-op when it is not.

## Consequences

This makes **scope — the ADR 0006 primary signal — feedable from receipts** instead
of blocked on absent K5 scope fields, and the dedup prevents double-counting expense
lines against K5 charges. The residualizer remains an honest no-op until the receipt
extraction actually captures `quantity`; **capturing quantity in the extraction is
the next ingestion enhancement** (the triage schema omits it today), at which point
the scope baseline goes live with no further wiring.

The geography machinery is untouched and stays tertiary (ADR 0006). No estimate
changes from this ADR; it changes only what data is eligible to *be* ground truth
and how scope reaches the residualizer.

## Confidence boundaries

Four distinct confidences must remain separate:

1. **Source credibility / provenance class:** whether the surviving line is a
   RealBooks transaction eligible to be transaction truth.
2. **Extraction confidence:** how reliably the receipt content was parsed.
3. **Reconciliation confidence:** how reliably the line was classified as a
   genuine new event rather than a duplicate or ambiguous match.
4. **Modeling weight:** the support- and evidence-dependent weight assigned in
   an estimator; promotion never fixes this at a maximum value.

## Recorded intake recommendation

Future intake should require quantity when the underlying receipt or invoice
states one. This is a recommendation only: accepting this ADR does not change
intake, make quantity mandatory, or fabricate missing values.

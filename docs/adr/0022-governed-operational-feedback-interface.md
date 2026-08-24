# ADR 0022: Governed operational feedback interface

- Status: Accepted
- Date: 2026-08-24
- Decision owner: Raymond Odian-Floyd

## Decision

Extend the accepted property operational-learning store with a UI-neutral,
append-only feedback interface. The interface binds every event to the exact
bytes and SHA-256 fingerprint of an existing `ProspectiveEstimateRecord`; it
does not introduce a second estimator or mutable outcome column.

The public/demo adapter is structurally read-only. A write-capable adapter can
be selected only by an explicit `private_research` call with an authorized
temporary fixture or repository `outputs/` SQLite path, authenticated tenant
and account context, and the repository-verified authority manifest. Each
private store is bound to that one context. Environment variables, imports,
missing configuration, and adapter failures cannot select a writer.

The governed event order is:

```text
immutable estimate
  -> optional user override
  -> contractor quote
  -> accepted bid
  -> approved contract
  -> optional approved change order(s)
  -> invoice
  -> receipt/payment event(s)
  -> final paid
  -> explicit project outcome
  -> append-only evidence/anomaly review
```

Every financial stage stays typed. No `latest amount` field exists. Approved
change orders split original-scope price correction, added scope, and quantity
growth, and those parts must reconcile through contract, invoice, payment, and
final paid. Project totals require allocations covering every immutable scope
line, in frozen order, with line amounts carried from contract through price
changes and invoice. A changed quantity requires a positive quantity-growth
classification. Final paid is comparable only on the frozen original-scope
basis.

## Eligibility boundary

A final-paid event has positive evaluation/learning weight only when all of
the following are true:

- it is current (not superseded), prospective-live, nonsynthetic, and linked
  to the immutable tenant/account/property/project/calculation/line snapshot;
- scope, variant, action, quantity, unit, grain, component, amount basis,
  currency, market basis, time-normalization basis, mapping version/hash, and
  normalization version/hash remain compatible with the snapshot;
- invoice and payment lineage reconcile, the original-scope document identity
  and content hash are present, and no scope/quantity growth is relabeled as
  original-scope price error;
- the current active project outcome is explicitly `completed`; every other
  outcome state is censored and has zero learning weight;
- the current review explicitly verifies the exact event payload hash and
  evidence hash set plus the authority manifest, anomaly policy, catalog,
  mapping, and normalization hashes; and
- the accepted scope-catalog ratio/robust anomaly policy admits the reviewed
  event. A flagged event has exactly zero weight before that decision.

Overrides retain a separately reported preference weight of 0.1 and never
become final-paid truth. Quotes, bids, contracts, invoices, receipts, and
final-paid events never substitute for one another.

## Consequences

- Event/document retries are idempotent only when bytes match; changed bytes
  under a stable ID, optimistic-version conflicts, duplicate document hashes,
  cross-tenant links, and illegal transitions fail closed.
- Corrections append a new same-type event with explicit supersession. Reviews
  do not transfer to the correction.
- Historical reports require both effective/reviewed time and recorded time to
  be on or before the requested as-of date.
- Open, canceled, not-performed, rejected-bid, partial, disputed,
  lost-to-follow-up, and unknown outcomes remain explicit censored states.
- Tracked reports contain allowlisted counts and totals only. Private identities,
  reviewer tokens, document references, source rows, and paths remain in the
  ignored local store. The validator independently enforces five-project
  small-cell suppression and exact governed policy identifiers.
- Missing project status remains `unknown`; final payment never implies
  completion. Aggregate final/review/anomaly/censoring/readiness counts and
  financial totals must reconcile before a report can be written; eligible
  outcomes require project/scope/market support, exposed final-paid totals are
  positive, and scope/quantity-growth totals are nonnegative.
- Verification authorizes only later explicit evaluation. It never triggers
  training, tuning, release mutation, promotion, deployment, or publication.
- With zero genuine reviewed final-paid outcomes, readiness remains `NOT_READY`.

# Operational feedback lifecycle v1

Status: accepted research contract

Version: `operational-feedback.v1`

Date: 2026-08-24

## Storage and adapter boundary

`OperationalFeedbackAdapter` is the UI-neutral boundary for Streamlit, CLI,
tests, and a future private service. The local implementation adds estimate
bindings, events, documents, and reviews to the existing operational SQLite
file. The existing v5 property estimate snapshot is retained unchanged.

Only explicitly injected temporary fixtures and ignored repository `outputs/`
paths are writable. `public_demo` returns a distinct read-only adapter. The
contract has no environment-driven adapter selection and no production
database connector. A private adapter additionally requires an authenticated
tenant/account context and the accepted, repository-hash-verified
`operational_feedback_authority.v1.json`; the store permanently records that
binding and rejects another context.

## Immutable estimate binding

The canonical JSON bytes contain tenant/account, request/calculation,
property/project/estimate/line IDs, exact request inputs, controlled scope
semantics, model result or abstention, the untouched model amount, served
amount, any request-time user-entered amount as a separate field, serving
mode, currency/market/time basis, trust/head decision, blockers, component
eligibility, assumptions, privacy class, creation time, and these bound
artifacts:

- model and policy version/hash;
- release manifest ID/hash;
- evaluation ID/hash;
- mapping and normalization version/hash;
- geography and output-contract version/hash; and
- every immediate source-artifact hash.

`fingerprint_sha256 = SHA256(canonical_snapshot_bytes)`. No later event or
review can update those bytes. Request inputs are reconstructed from the
frozen estimate and compared exactly. Scope variant, action, component, grain,
quantity, and unit are compared to the hash-bound accepted catalog. Caller
assertions cannot replace those checks.

## Event and document rules

Event fields include stable ID, type, stream version, snapshot version/hash,
all tenant and scope links, amount/currency/basis, quantity/unit, market/time
basis, effective and recorded times, document ID/reference/hash, relation and
supersession IDs, censoring status, the three change-order variance parts, and
complete line allocations for a project-total amount.

The adapter enforces compare-and-append semantics:

- exact same-ID retries return the existing row;
- same ID with different bytes fails;
- stream versions increase by exactly one from the caller's expected version;
- one document ID maps to one tenant/reference/hash tuple, and duplicate bytes
  under a different ID fail;
- corrections supersede one current event of the same type and never delete it;
- accepted bid references a matching quote; contract references the bid;
  invoice references the contract; payments reference the invoice; and final
  paid reconciles both invoice and payment evidence;
- invoice and final totals reconcile contract plus every approved original
  price, scope-growth, and quantity-growth change. Reconciled totals preserve
  immutable per-line original-scope allocations. Multi-line accepted bids,
  contracts, invoices, and finals cannot use a single-line basis. Each invoice
  allocation equals the corresponding contract allocation plus that line's
  approved original-price changes. A quantity mismatch is allowed only with a
  positive quantity-growth classification; and
- reads and review writes are authorized through the adapter's tenant/account
  context, not possession of an estimate or event ID.

The raw document reference is private. Tracked reports never serialize it.

An existing store can be included in the aggregate report without creating or
migrating it:

```bash
PYTHONPATH=src python scripts/report_operational_feedback_lane.py \
  --lifecycle-store outputs/property_operations/private-feedback.sqlite
```

The reader opens SQLite with `mode=ro`, validates the v5 and feedback migration
records, immutable row hashes, document links, event transitions, and review
lineage, and returns counts only.

## Review and readiness rules

Reviews are stable, append-only, optimistic-versioned decisions. A review binds
the event payload SHA-256 and exact evidence SHA-256 set, reviewer token,
timestamp, rationale, disposition (`verified`, `rejected`, `corrected`, or
`deferred`), anomaly decision, authority-manifest hash, catalog/anomaly policy,
mapping and normalization versions/hashes, and superseded decision when
applicable. Any interpretation change requires a new review. Aggregate callers
cannot inject a replacement catalog; the adapter always reloads the exact
authority-bound repository catalog.

Eligibility requires the current active project outcome to be explicitly
`completed`. Open, canceled, not-performed, rejected-bid, partial, disputed,
lost-to-follow-up, and unknown outcomes remain censored even when a final-paid
document was previously verified. Any scope or quantity growth also makes the
final event incompatible with original-scope learning. Absence of a status
event is reported as `unknown`, never inferred as completed from payment.

Aggregate output is restricted to schema/policy identifiers, truth-stage,
censoring, compatibility, review, and anomaly counts; independent support
counts; date coverage; separated financial totals; and readiness. It never
contains tenant, account, property, project, reviewer, document, reference, or
filesystem values.

Financial totals and exact date coverage are suppressed for nonempty cells with
fewer than five independent projects. Separate public support counts cover the
change-order and eligible-final-paid financial cells; support from one cell
cannot authorize disclosure from the other. Counts remain available for operational
follow-up, but a one-project amount or date can never be reconstructed from the
tracked aggregate.

The aggregate validator reconciles final-paid, compatibility, review, anomaly,
completed-outcome, independent-support, readiness, and learning-weight counts.
Zero eligible/change-order cells require zero corresponding financial totals;
eligible outcomes require nonzero project, scope, and market support. Exposed
final-paid totals must be positive, and scope/quantity-growth totals cannot be
negative. Injected totals or disputed-only readiness fail closed before report
writing.

Historical aggregates include an event only when both `effective_at` and
`recorded_at` are on or before `as_of`; reviews likewise require both
`reviewed_at` and `recorded_at`. Delayed entry therefore cannot leak into a
retrospective readiness view.

The mechanical research gate requires at least 30 compatible reviewed
final-paid outcomes across at least 30 independent properties. Passing that
gate still returns `HUMAN_APPROVAL_REQUIRED`; it never trains or promotes.

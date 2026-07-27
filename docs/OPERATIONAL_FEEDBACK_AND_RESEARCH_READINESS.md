# Operational Feedback and Research Readiness

## Production boundary

The production estimator remains the frozen positive-billing hierarchical
estimator and paired conformal calibrator. Its request-time predictors are
only `service_category` and `sub_category`. Quantity, unit, work action,
composition, room, system, finish tier, property ID, project ID, geography,
and external features do not change the point estimate or interval.
Production geography weight remains exactly `0.0`.

## Finalized outcomes

Every served request has an immutable request ID, timestamp, point/range or
abstention, evidence and interval states, support/pooling metadata, model and
policy versions, artifact ID, zero geography weight, and original request-time
scope. A later update targets exactly one request ID. The current-state CSV is
atomically replaced only after schema validation, while the companion private
`*_outcome_updates.csv` ledger retains the update ID, version, timestamp,
payload, and before/after outcome state. Reusing the same update ID and payload
is idempotent; reusing it with different content is rejected.

Amount type and workflow status are separate. A quote or approved estimate is
pre-completion evidence, not a realized cost. The primary prospective outcome
order remains final paid, invoice, receipt, user-entered documented actual, then
other documented actual. Eligible scoring additionally requires a completed
status, completed censoring state, controlled compatible provenance, a
prediction with complete frozen lineage, and request time before outcome time.
Canceled, not-performed, lost-to-follow-up, open, and unknown requests remain
distinct. They are not converted to zero-dollar outcomes.

The follow-up queue is deterministic. It identifies initial outcome,
completion-status, final-amount, provenance, property-linkage, and
project-linkage work. Priority uses explicit points for a completed job without
a final amount, incomplete provenance, an interval warning, weak fallback
evidence, high value, missing linkage, and age. It sends no messages.

## Request-time scope

Quantity must be positive and finite when present. A measurable quantity and
controlled unit are required together. `unknown` and `not_applicable` are
explicit states. Raw quantity/unit text, normalized values, conversion method,
and conversion version are stored separately; the current implementation uses
identity normalization and performs no cross-unit conversion. Later-confirmed
invoice scope is stored in `outcome_*` fields and never overwrites the
request-time fields.

Work action uses controlled repair, partial/full replacement, new installation,
inspection/diagnostic, maintenance, unknown, and not-applicable values, with
legacy `replace`/`install` retained for old records. Cost composition separates
material only, labor only, labor and material, subcontracted full scope,
unknown, and not applicable. Optional intake is progressively disclosed and
may remain missing without changing the estimate.

## Property and project identity

The linkage registry issues internal `prop_*` and `proj_*` IDs. Address strings,
same-property assumptions, nearby dates, categories, vendors, and derived
episodes are not primary keys. Upstream mappings retain system, identifier,
timestamp, method, confidence, and review decision. A project must reference a
registered property. Provisional date-gap episodes cannot be approved as stable
projects. Human-approved merges and splits append audit events and preserve the
related identifiers. Identity fields support grouping and leakage prevention
but are prohibited from the production predictor contract.

## Historical-as-of external features

External observations distinguish reference period, public release date,
`available_at`, repository ingestion time, source/geography vintage, revision
state, raw snapshot checksum, transformation, source role, eligibility,
missingness, and terms. Historical evaluation selects only records satisfying:

```text
external_feature.available_at <= estimate_request.ts_request
```

Later releases and revisions are blocked. Missing, disclosure-suppressed,
unpublished, source-error, invalid, not-applicable, and geography-unresolved
states remain null; `1.0` is an observed value, never a missing-value default.
The tracked BLS PPI fixture tests the official-source adapter contract offline.
Live priority-source ingestion has not been run and is reported as blocked.
External features are research artifacts and are not accepted by the production
request schema.

## Prospective monitoring and upper-tail risk

Prospective scoring is derived only from immutable requests and eligible linked
outcomes. It reports signed and absolute error, normalized error,
underestimation, interval misses and coverage, widths, warnings,
evidence/category/scope/version/calendar strata, and independent
property/project counts. Retrospective rows are never pooled into these results.

Samples below 30 are descriptive and suppress bootstrap/Wilson intervals. The
prespecified large-cost monitor uses `$1,712.00`, the 90th percentile of the
frozen 1,202-row training snapshot with fingerprint
`fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4`.
A realized prospective 90th percentile may also be displayed, but is labeled
retrospective and kept separate from the prespecified threshold. Case-level
small-sample output omits request, property, and project identifiers.

## Challenger gate

ADR 0014 remains controlling:

- Integrity review eligibility: 30 completed eligible outcomes and 10 unique
  properties.
- Preliminary prospective review eligibility: 100 completed eligible outcomes,
  20 unique properties, 90 calendar days, and at least 30 outcomes in a tier
  reviewed independently.

Synthetic rows, fixtures, external benchmarks, permit values, quotes, approvals,
and unfinalized outcomes do not satisfy these gates. Mechanical status progresses
from `NOT_READY` to `APPROACHING_GATE` and then
`READY_FOR_RESEARCH_REEVALUATION`; when the mechanical gate is met, the
operational decision becomes `HUMAN_APPROVAL_REQUIRED`. It never authorizes
automatic retraining or promotion. Governed hard-split validation, tail and
calibration safety, offline/service artifact equivalence, prospective evidence,
and an explicit recorded human decision remain required.

## Running the reports

```bash
PYTHONPATH=src python scripts/report_operational_feedback_lane.py \
  --as-of 2026-07-23
```

The seven tracked Markdown reports and JSON companions contain aggregate,
privacy-safe evidence only. The private live queue remains in Streamlit and
`EstimateRequestStore.outcome_backlog()`.

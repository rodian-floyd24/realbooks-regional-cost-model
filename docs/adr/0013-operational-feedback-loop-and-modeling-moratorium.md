# ADR 0013: Operational feedback loop and modeling moratorium

- Status: Accepted
- Date: 2026-07-22

## Decision

RealBooks will prioritize governed scope intake and actual-outcome linkage over
additional model complexity. Production responses use four artifact-derived
evidence tiers: `supported_subcategory`, `partially_pooled_subcategory`,
`parent_category_fallback`, and `global_fallback`. Support is read from the
serialized point-fit artifact, never recomputed from the full dataset at
request time.

The interface collects user-supplied quantity, unit, room, building system,
finish quality, work action, cost composition, stable project ID, and stable
property ID. These fields support interpretation, linkage, and future
evaluation; none currently changes the two-feature category/subcategory model.

A provisional operational interval-utility warning is triggered when
`(upper - lower) / max(abs(point), 1e-9) > 3.0`. Policy version:
`relative-width-provisional.v1`. This communication rule does not alter
conformal endpoints or statistical coverage.

## Modeling moratorium

Do not invest further production effort in LightGBM tuning, deep learning,
geographic point adjustment, high-capacity interactions, project-total ML, or
billing-occurrence ML until the feedback lane contains linked actual outcomes
and the dataset has materially more independent properties, temporal coverage,
reliable project IDs, quantity/unit coverage, room/system fields,
repair-versus-replacement, and labor/material composition. Occurrence modeling
also requires a governed exposure/non-event table and censoring information.

Research modules may remain, but documentation and interfaces must not describe
them as promoted production estimators.

## Outcome semantics

Quoted, approved, invoiced, receipted, final-paid, and user-entered amounts
remain distinguishable through controlled provenance and amount-type fields. A
quote is not silently treated as a final paid cost. Updates are keyed to one
estimate request, atomically validated, and cannot mutate the original model,
point, interval, or version lineage.

## Re-evaluation trigger

Revisit the moratorium only after the outcome-completion and coverage metrics
above are reported from real operational data. Synthetic or fixture outcomes
do not satisfy the trigger.

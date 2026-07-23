# ADR 0013: Operational feedback loop and modeling moratorium

- Status: Accepted
- Date: 2026-07-23

## Decision

RealBooks will prioritize governed scope intake and actual-outcome linkage over
additional model complexity. Production responses use four artifact-derived
evidence tiers: `supported_subcategory`, `partially_pooled_subcategory`,
`parent_category_fallback`, and `global_fallback`. Support is read from the
serialized point-fit artifact, never recomputed from the full dataset at
request time.

The central serving policy maps these tiers to:

| Evidence tier | Product behavior |
|---|---|
| `supported_subcategory` | numerical `PLANNING_ESTIMATE_AVAILABLE` |
| `partially_pooled_subcategory` | numerical `LOW_CONFIDENCE_PLANNING_ESTIMATE` |
| `parent_category_fallback` | numerical `CATEGORY_LEVEL_PLANNING_ESTIMATE` |
| `global_fallback` | `ABSTAIN_INSUFFICIENT_EVIDENCE`; no validated point or bounds |

Natural global-fallback property coverage was 63.16% and controlled global
masking coverage was 81.28%; neither supports presenting the global median as
a validated estimate. A retained global historical median must be separate and
labeled `DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.

The interface collects user-supplied quantity, unit, room, building system,
finish quality, work action, cost composition, stable project ID, and stable
property ID. These fields support interpretation, linkage, and future
evaluation; none currently changes the two-feature category/subcategory model.

A graduated provisional interval-utility policy applies to available
validated intervals: `NORMAL` at relative width `<=2`, `BROAD` above 2
through 5, and `VERY_BROAD` above 5. Policy version:
`relative-width-severity-provisional.v2`. Global abstention precedes interval
classification. The v1 policy remains readable for historical responses.
This communication rule does not alter conformal endpoints or statistical
coverage. Optional fields may improve scope interpretation and future
learning but may not change the current estimate; the present model reads
only category and subcategory.

Artifact `caab2afe37f66d59` is frozen as
`positive-billing-pilot-caab2afe37f66d59.v1`. Future outcomes are evaluated
against the immutable prediction and versions recorded when each request was
created. New outcomes never retrain or replace the baseline automatically.

## Modeling moratorium

Do not invest further production effort in LightGBM tuning, deep learning,
geographic point adjustment, high-capacity interactions, project-total ML, or
billing-occurrence ML. Recurring-service prediction is also under moratorium.
Reconsideration requires genuine prospective outcomes, materially more
independent properties and temporal coverage, reliable project IDs,
quantity/unit coverage, room/system fields, repair-versus-replacement,
labor/material composition, and—before occurrence modeling—a governed
exposure/non-event table with censoring.

Research modules may remain, but documentation and interfaces must not describe
them as promoted production estimators.

## Outcome semantics

Quoted, approved, invoiced, receipted, final-paid, and user-entered amounts
remain distinguishable through controlled provenance and amount-type fields. A
quote is not silently treated as a final paid cost. Updates are keyed to one
estimate request, atomically validated, and cannot mutate the original model,
point, interval, or version lineage.

Prospective evaluation is separate from retrospective validation. Its
data-integrity review gate is 30 eligible outcomes across 10 properties. Its
preliminary review gate is 100 outcomes, 20 properties, 90 days, and 30
outcomes in any independently evaluated tier. Gates trigger human review only;
promotion additionally requires a new versioned artifact, repeated hard-split
validation, prospective comparison with the frozen baseline, and a documented
decision.

## Re-evaluation trigger

The real store has 12 requests and zero actual outcomes, so current
prospective status is `NO_PROSPECTIVE_OUTCOMES_AVAILABLE`. Revisit the
moratorium only after the outcome-completion and coverage metrics above are
reported from real operational data. Synthetic or fixture outcomes do not
satisfy the trigger.

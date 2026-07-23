# ADR 0014: Evidence-tier serving, global abstention, and prospective pilot governance

- Status: Accepted
- Date: 2026-07-23

## Context

ADR 0012 defines the scientific target, selected transparent estimator,
production feature restrictions, zero-weight geography, and challenger
promotion boundary. ADR 0013 prioritizes governed outcome linkage and retains
the modeling moratorium. Neither Accepted ADR originally decided how each
evidence tier should be presented, whether global fallback should return a
number, or which measurable gates govern the prospective pilot.

Retrospective property-holdout coverage for natural global fallback was
63.16%. Controlled category-masking stress coverage was 81.28%. The binary
interval policy in ADR 0013 also made broad intervals appear exceptional even
though threshold sensitivity showed they are common under current data.

## Decision

### Evidence-tier serving

The artifact-derived evidence tier controls product presentation:

| Evidence tier | Product behavior |
|---|---|
| `supported_subcategory` | Return `PLANNING_ESTIMATE_AVAILABLE` with the point estimate, calibrated predictive interval, support, pooling, and versions. |
| `partially_pooled_subcategory` | Return `LOW_CONFIDENCE_PLANNING_ESTIMATE`; explain limited direct evidence and material borrowing from the parent category. |
| `parent_category_fallback` | Return `CATEGORY_LEVEL_PLANNING_ESTIMATE`; preserve the exact fallback reason and state that favorable natural-validation MAE does not establish superiority. |
| `global_fallback` | Return `ABSTAIN_INSUFFICIENT_EVIDENCE` with no validated point estimate or predictive interval. |

Any retained global historical median or range is descriptive evidence only.
It must be isolated from production estimate fields and labeled
`DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE`.

These outputs estimate positive billing-event cost conditional on a recorded
event and controlled scope. They are not contractor quotes, occurrence
predictions, recurring-service predictions, full-project totals, or
geographically adjusted prices.

### Interval-utility policy

For new responses, `relative-width-provisional.v1` is superseded by
`relative-width-severity-provisional.v2`:

- Relative width `<= 2.0`: `NORMAL`, without a broad-interval warning.
- Relative width `> 2.0` and `<= 5.0`: `BROAD`, code
  `BROAD_PREDICTIVE_INTERVAL`.
- Relative width `> 5.0`: `VERY_BROAD`, code
  `VERY_BROAD_PREDICTIVE_INTERVAL`.

Global abstention precedes interval classification because no validated
interval exists. Historical requests retain their original response and policy
versions. The v1 policy remains readable. Neither policy changes conformal
endpoints or claims conditional coverage.

Optional quantity, unit, room, building system, finish/quality,
repair-versus-replacement, and labor/material fields are collected for scope
interpretation and future learning. They may not change the current estimate
because the present model uses only category and subcategory.

### Frozen prospective pilot

Artifact `caab2afe37f66d59` is frozen as pilot
`positive-billing-pilot-caab2afe37f66d59.v1` with:

- model `positive-billing-partial-pool.v2`;
- calibrator `positive-billing-log-split-conformal.v2`;
- validation contract `positive-billing-hard-holdout.v2`;
- feature contract `category-subcategory-request-features.v1`;
- evidence policy `artifact-support-routing.v1`;
- serving policy `positive-billing-serving-policy.v1`;
- interval policy `relative-width-severity-provisional.v2`; and
- geographic production weight `0.0`.

Future outcomes are evaluated against the immutable prediction and versions
recorded when each request was created. New outcomes do not automatically
retrain, replace, or promote the baseline.

### Outcome precedence and prospective separation

The primary prospective accuracy outcome is the highest-quality finalized cost
linked to the original request, in this order:

1. Final paid amount.
2. Invoice-supported actual.
3. Receipt-supported actual.
4. User-entered actual.
5. Other documented finalized actual.

Contractor quotes and approved estimates are supplementary pre-completion
outcomes. They are not completed actual costs. Open, canceled, and missing
outcomes are not zero-cost observations.

Prospective results remain separate from retrospective training and
validation. Synthetic outcomes, fixture outcomes, backfilled predictions, and
historical requests without immutable prospective lineage cannot satisfy
operational prospective review gates. Fixtures may exercise gate calculations
only in isolated temporary stores; their reported readiness has no governance
effect.

### Minimum review gates

The gates below permit review; they do not prove model quality and do not
authorize automatic retraining or promotion.

**Data-integrity review**

- At least 30 eligible completed outcomes.
- At least 10 unique properties.

Review linkage, provenance, missingness, censoring, and outcome definitions.

**Preliminary prospective review**

- At least 100 eligible completed outcomes.
- At least 20 unique properties.
- At least 90 calendar days of observation.
- At least 30 eligible outcomes in any evidence tier evaluated independently.

Any production replacement still requires correct request-time features,
training-only feature and support construction, governed property-held-out and
future-time validation, no material tail-risk or calibration regression,
offline-to-service artifact equivalence, prospective comparison with the
frozen baseline when newly collected intake fields are used, a new versioned
artifact, and an explicit recorded human promotion decision or new ADR.

## Consequences

- The global historical distribution can support diagnostics and coverage-gap
  learning but cannot masquerade as a validated prediction.
- Broad intervals are communicated by severity without changing calibration.
- Abstained requests remain in the request log and may later receive outcomes,
  while remaining identifiable as abstentions rather than failed predictions.
- The current real-store state of 12 requests and zero actuals renders
  `NO_PROSPECTIVE_OUTCOMES_AVAILABLE`; retrospective metrics are not
  substituted.
- The ADR 0013 modeling moratorium remains in force. Reaching a gate triggers
  review only and does not authorize a new model.

## Relationship to prior ADRs

ADR 0012 remains Accepted and unchanged except for its dated scientific
clarification. ADR 0013 remains Accepted in its original form. This ADR
supersedes ADR 0013's v1 interval policy prospectively and supplies the
previously undefined quantitative review gates without reopening either prior
decision.

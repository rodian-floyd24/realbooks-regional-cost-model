# ADR 0012: One positive-billing estimator; zero-weight geography

- Status: Accepted
- Date: 2026-07-22

## Decision

The production target is **cost amount conditional on a positive billing
event and controlled request-time scope**. The authoritative individual-
expense estimator is a service-category/subcategory hierarchical median with
training-selected partial pooling. Its point model and fixed-tail log split-
conformal calibrator are serialized together.

Only controlled `service_category` and `sub_category` may influence the
current point estimate. Geography remains diagnostic and its centrally
governed production weight is exactly `0.0`. Equivalent Florida metro aliases
are normalized before research splitting. User-declared context is captured
for future validation but is not silently learned when coverage is inadequate.

Derived property history, `job_size`, vendor identity, provenance, completed-
episode statistics, future external vintages, permits, benchmarks, and
synthetic scenarios are excluded from the official production feature list.
Project episodes and recurring streams remain descriptive research lanes.

## Rationale

Geographic variants and corrected ElasticNet/LightGBM challengers did not
materially and consistently beat the transparent scope hierarchy on governed
holdouts. The data contain positive billing events but no exposure/non-event
table, so occurrence, survival, zero-inflated, horizon-spend, and full-project
claims would be scientifically invalid.

## Consequences

- Identical scope returns the same point estimate for every ZIP.
- Predictive intervals are calibrated for the exact served point estimator.
- Historical P10–P90 ranges are secondary descriptive evidence.
- Sparse subcategories shrink continuously toward their category parent.
- Outcome-linked requests are the governed path to future supervised models.

## Promotion rule

Geography or a more complex challenger may be restored only through the
existing promotion gates using request-time features, property-held-out and
future-time validation, intact thresholds, and a new recorded decision.

## Clarification — 2026-07-23 (decision unchanged)

This clarification does not reopen or replace the Accepted decision above.
It makes two existing scientific boundaries explicit:

- Geographic invariance covers the full prediction. Identical controlled
  scope returns the same point estimate, predictive interval, evidence tier,
  and pooling metadata for every ZIP. Only diagnostic geographic metadata may
  differ.
- Conformal coverage is a retrospective marginal property of the serialized
  estimator/calibrator under the governed validation splits. It is not a
  guarantee of conditional coverage for every category, property, or
  individual request.

The promotion rule is interpreted as requiring all of the following:

1. Correct request-time features.
2. Training-only feature construction and support counts.
3. Property-held-out and future-time improvement.
4. No material tail-risk or calibration regression.
5. Offline-to-service artifact equivalence.
6. A new ADR or explicit recorded human promotion decision.
7. Prospective evidence when the challenger relies on newly collected intake
   fields.

Evidence-tier presentation, global abstention, interval-utility communication,
the prospective pilot freeze, and review gates are serving and operational
governance decisions recorded separately in ADR 0014.

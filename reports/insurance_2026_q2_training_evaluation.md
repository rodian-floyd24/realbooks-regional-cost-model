# Insurance 2026 Q2 grouped training evaluation

**Training-table SHA-256:** `86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d`

**Target contract:** `insurance-costbook-targets.v1`

**Evaluation policy:** `insurance-costbook-grouped-evaluation.v1`

**Candidate model:** `insurance-costbook-hierarchy-ridge.v1`

## Promotion decision

**Not promoted into the active property estimator.** This evaluates the
authorized costbook's source-unit target only. It does not establish contractor
bid/final-paid accuracy, geographic calibration, or comparability with the
frozen positive-billing estimator.

## Grouped split and leakage controls

- Family algorithm: `insurance-item-family.v1`.
- Row counts: `{"calibration": 413, "evaluation": 813, "training": 2723}`.
- Family counts: `{"calibration": 385, "evaluation": 742, "training": 2466}`.
- Cross-partition family overlap: `0`.
- Synthetic rows: `0`; geography features: none.
- Weighting: equal mass per source, then equal mass per item family.

## Validation metrics

| Candidate | n | MAE | Median AE | Weighted MAE | Underestimate rate | P90 AE | P95 AE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deterministic hierarchy | 813 | 277.7440 | 19.0900 | 252.0992 | 49.57% | 470.3800 | 958.1400 |
| Interpretable ridge | 813 | 535.9109 | 31.0197 | 435.6438 | 52.52% | 994.7489 | 1932.1261 |

## Required comparison boundaries

- Existing catalog baseline: `not_evaluated_without_unit-consistent_scope_matches`.
- Costbook plus RealBooks allowance calibration: `blocked_zero_admitted_realbooks_rows_and_no_approved_unit_bridge`.
- Frozen positive-billing estimator: `not_scientifically_comparable` because its billing-event target is incompatible with source-unit cost.

These figures are internal grouped-split diagnostics, not an accuracy claim.

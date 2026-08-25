# Temporal and market normalization v2 experiment

Status: `NOT_READY_NO_IDENTICAL_FOUR_ARM_ELIGIBLE_EVIDENCE`.

Normalization v2 is an additive candidate record under
`pricing-normalization.v2`. It does not overwrite canonical nominal evidence,
alter the accepted release, or promote a time, market, model, or pricing-head
factor. The current governed serving release remains
`unified-pricing-release.2026-08-19.v2` with no production heads
promoted.

The hash-bound unified-pricing operator runbook records that the normalization-v2
evaluation contract is implemented. It remains `NOT_READY` because there is no
identical four-arm eligible evidence, so no time or market factor is promoted
into the accepted serving layer.

## Formula and precision

- Temporal factor: `target index / source index`.
- Time-only value: unrounded nominal value multiplied by the temporal factor.
- Market factor: `target market factor / source market factor`.
- Time-plus-market value: unrounded nominal value multiplied by both factors.
- Calculations persist exact `Decimal` values; USD rounding to cents occurs only
  at final display with `ROUND_HALF_UP`.
- Market identity without separate evaluated market evidence is informational
  factor 1 and has no price effect.

## Current source dispositions

| Source | Source records | Time | Market | Four-arm eligible | Blocker(s) |
|---|---:|---|---|---|---|
| insurance_2026_q2 | 11649 | documented_factor_one_inside_2026_q2_only | unavailable_missing_market_identity_or_factor | no | missing_source_market_identity, compatible_market_factor_unavailable |
| faster_freedom | 56 | ineligible | identity_only_no_price_effect | no | faster_freedom_source_price_effective_time_unverified, faster_freedom_cpi_u_all_items_not_construction_compatible, legacy_adjustment_not_reused_by_normalization_v2 |
| k5 | 1202 | nominal_only | candidate_unavailable | no | k5_no_vintage_safe_compatible_index |
| realbooks | 613 | ineligible | not_applicable_until_time_eligible | no | realbooks_allowance_effective_time_missing, snapshot_time_rejected_as_price_effective_time |

The 2026 Q2 Insurance no-adjustment result applies only from 2026-04-01
through 2026-06-30. Faster Freedom's legacy St. Louis CPI result remains
immutable lineage, but CPI-U All Items and the catalog/build period do not
establish a construction-compatible v2 price-effective adjustment. K5 remains
nominal. RealBooks `snapshot_as_of`, export, creation, and ingestion timestamps
are rejected as allowance-effective time.

QCEW may be evaluated only as a compatible labor trend/market candidate;
construction PPI or Inputs-to-Industry only as a compatible nonlabor/all-in
input candidate. OEWS pooled estimates are not represented as clean annual
escalation, and CPI-U All Items is not a construction-compatible default.

## Identical-universe evaluation

| Split | Arm | n | MAE | Weighted MAE | Bias | Underestimate | P90 AE | P95 AE | Interval coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| group_holdout | nominal | 0 | — | — | — | — | — | — | — |
| group_holdout | time_only | 0 | — | — | — | — | — | — | — |
| group_holdout | market_only | 0 | — | — | — | — | — | — | — |
| group_holdout | time_plus_market | 0 | — | — | — | — | — | — | — |
| future_time | nominal | 0 | — | — | — | — | — | — | — |
| future_time | time_only | 0 | — | — | — | — | — | — | — |
| future_time | market_only | 0 | — | — | — | — | — | — | — |
| future_time | time_plus_market | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-01-01 | nominal | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-01-01 | time_only | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-01-01 | market_only | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-01-01 | time_plus_market | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-07-01 | nominal | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-07-01 | time_only | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-07-01 | market_only | 0 | — | — | — | — | — | — | — |
| rolling_future_2023-07-01 | time_plus_market | 0 | — | — | — | — | — | — | — |

All 13,520
source records considered are currently pre-evaluation ineligible (100%), and
there are zero rows with all four compatible predictions, so all numerical
metrics are null rather than manufactured factor-1 results. The connected
property/family/project/vendor/account holdout, future-time holdout, and
recorded rolling future-time cutoffs use identical empty membership across
nominal, time-only, market-only, and time-plus-market arms.
No calibrated predictive interval exists, so interval coverage is not imputed.
Future interval coverage is eligible only from the controlled
`normalization-interval-builder.v1` artifact: the evaluator recomputes its
content hash and fitted residual quantile, verifies identity disjointness, and
requires every reported bound to equal the evaluated prediction plus or minus
that verified quantile.

## Decision

`not_promoted`. Required next evidence is a price-effective, publication-vintage
safe, component/basis-compatible temporal series and separately evaluated market
evidence with independent property, family, and market support. Any promotion
still requires the existing reviewer-approved, versioned, hash-bound workflow.

This report is aggregate-only and contains no private rows, property or tenant
identifiers, or local filesystem paths. Rebuild with:
`python scripts/build_temporal_normalization_v2_report.py`.

# Florida Multi-Metro Support Report

Generated for branch `feat/florida-multi-metro-support` on 2026-07-01.

This report documents the committed state of the source-support scaffold. It
does not include raw source downloads or private RealBooks data.

| Source ID | Metro coverage in committed fixtures | Role | Support status | Training eligible count | Benchmark observation count |
| --- | ---: | --- | --- | ---: | ---: |
| `orlando_permits` | 0 | External benchmark observation | `not_started` | 0 | 0 |
| `census_bps` | 0 | Aggregate market context | `not_started` | 0 | 0 |
| `fdor_parcels` | 0 | Property context | `not_started` | 0 | 0 |
| `bls_oews` | 0 | Labor-cost index | `not_started` | 0 | 0 |
| `bls_ppi` | 0 | Material/time index | `not_started` | 0 | 0 |
| `fhfa_hpi` | 0 | Demand-pressure index | `not_started` | 0 | 0 |

## Minimum Support Gate

Current committed data does not meet the minimum support gate. The gate requires
at least 3 metros, 150 qualifying residential rehab-like permit benchmark
observations, at least 30 observations per metro, at least 5 normalized scopes,
and at least 12 months of date coverage.

The test suite includes synthetic fixtures that prove the gate promotes only
when the threshold is met. The branch intentionally avoids committing source
downloads or private processed data.

## Deferred Work

- Add permitted, small, source-specific fixture samples after terms review.
- Add additional municipal permit adapters for Tampa, Jacksonville, Miami, and
  other Florida metros before claiming multi-metro permit depth.
- Compare external permit benchmark distributions against reconciled RealBooks
  transactions only after enough internal sample size exists.

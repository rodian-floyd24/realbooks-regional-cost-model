# ADR 0020: Authoritative Insurance costbook and canonical RealBooks rehab adapter

- Status: Accepted
- Date: 2026-08-18
- Decision owners: RealBooks business instructions supplied by Raymond; schema
  authority supplied by Aaron

## Context

The repository previously treated all non-transaction price sources as
external benchmark priors and did not encode Aaron's production rehab graph.
That classification is wrong for the exact authorized Insurance 2026 Q2
costbook, while treating it as a paid outcome would also be wrong. Historical
RealBooks `typical_cost` values likewise need a financial semantic distinct
from bids, contracts, invoices, and payments.

## Decision

1. The exact hash-verified Insurance workbook is
   `authoritative_costbook_training_truth`; the approved reporting view has
   the separate role `authoritative_reporting_costbook`. Rows may support
   governed base-cost training, reporting, and internal costbook validation
   only after row-level gates. The source is not an observed transaction or
   final-paid outcome.
2. The workbook supplies no geographic evidence. No location is inferred from
   its filename, provenance, or row content.
3. Aaron's shared SQLAlchemy/MariaDB schema is canonical. A dedicated adapter
   validates it without replacing the production models.
4. `RehabCalculationItem.typical_cost` maps to `system_allowance`. The six
   non-interchangeable stages are `system_allowance`, `user_override`,
   `contractor_bid`, `approved_contract`, `final_invoice`, and `final_paid`.
5. Item-to-property/scope identity is a governed sidecar relationship because
   the canonical item table contains labels rather than a RehabProperty UID.
   Approved mappings require real production UIDs and reviewed evidence.
6. Synthetic data is excluded from default training, evaluation, and
   reporting. Costbook family/source weighting and grouped splits prevent
   source-volume domination and variant leakage.
7. Reporting uses exact period/version selection, Decimal arithmetic,
   explicit rounding, and row-level lineage. It is methodology implementation,
   not legal or tax advice.

## Consequences

The costbook retains a separate target meaning from observed positive-billing
records and geographic calibration, but ADR 0021 places all compatible evidence
in one canonical source-aware table and one target-aware estimator artifact.
Target separation is not application separation. Clean clones can validate
contracts, manifests, reference files, and tests without private inputs;
private rebuilds fail with an actionable message. An authorized read-only
development-database export has exercised the adapter for both the reconstructed
613/116 cohort and the current 652/124 cohort. Development-database canonical
UID candidates remain review-only and do not establish production identity.
Source-graph defects, absent reviewed mappings, and missing quantity on all six
mapping-reachable historical rows yield zero admissions. Database writes are
outside this decision, the database principal still needs least-privilege remediation,
and no active serving model is promoted.

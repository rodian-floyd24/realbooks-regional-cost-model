# ADR 0019: Frozen property contract and prospective operational learning

- Status: Accepted
- Date: 2026-08-03
- Decision owner: Raymond

## Decision

Freeze the current scope-first property estimator as `property-product-contract.v1` and put the estimate → bid → approved change order → final outcome loop around immutable estimate snapshots. Every captured estimate records calculation policy, construction taxonomy, scope catalog, median artifact, contingency policy, and application versions. Comparisons must expose version differences rather than silently combine unlike estimates.

Operational estimates require stable property and project identifiers. Missing construction type, job type, or inspection information remains missing. Contractor documents retain an identity token, document reference, original text, inclusions, exclusions, amounts, and mapping confidence. Ambiguous lump sums remain unmapped instead of being divided into falsely precise scope rows.

Final outcomes distinguish price variance on the originally defined work from approved scope growth and quantity changes. Prospective metrics are diagnostic until the specified gates are met. Evidence can become eligible for Raymond's review only after all promotion criteria pass; the application never promotes evidence automatically.

## Consequences

- The pricing hierarchy and frozen positive-billing pilot are unchanged.
- Operational records are append-only and do not mutate estimates or source medians.
- Planning low/high remains source dispersion unless prospective coverage is demonstrated.
- Passing a sample gate permits the named evaluation; it does not authorize an accuracy claim.
- No estimate accuracy claim is made by this decision.

## Governance remediation - 2026-08-03

`property-product-contract.v2` supersedes v1 for new operational capture. It
deduplicates eligible evidence by stable property/project identity, excludes
demo and nonpositive records from gates, requires accepted-bid ownership,
rejects comparison version mismatches, and serves construction medians only
from production-eligible SHA-verified manifests. The changed taxonomy and
application versions are `construction-taxonomy.v1.1` and
`realbooks-property-estimator.v1.1`. Existing v1 snapshots remain immutable and
must not be silently relabeled.

## Governed application implementation note - 2026-08-03

New calculations are bound to `estimate-input-fingerprint.v1`. The application
service rejects stale and legacy-unverifiable snapshots and enforces explicit
roles below Streamlit. Append-only document, acceptance, change-order, reviewed
line, terminal-outcome, and audit tables surround the frozen estimator. This
does not change numerical pricing, authorize an accuracy claim, promote the
research median, or authorize automatic artifact replacement.

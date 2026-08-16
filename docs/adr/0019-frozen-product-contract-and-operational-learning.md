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

## Governance amendment - 2026-08-13

`property-product-contract.v4` is the active contract for new estimates;
intermediate and v2 snapshots retain their recorded versions. The active
manifest is `data/reference/property_pricing_contract.v1.json`, while
`data/reference/property_estimator_product_contract.json` is retained as v2
lineage only.

The v4 contract adds explicit quantity-basis arithmetic, finish and geographic
policy lineage, provisional public-market guardrails, stable Florida
pricing-zone identity, and complete geographic provenance without rewriting
the frozen catalog. Operational schema v5 and performance policy v5 require the
causal estimate → user budget → comparable bid → approved contract →
documentary final-paid chain. Manual line adjustments are stored separately as
signed deltas and are scored against the untouched system amount. These changes
do not authorize an accuracy or competitor-superiority claim; promotion still
requires prospective, scope-aligned evidence and Raymond's explicit review.

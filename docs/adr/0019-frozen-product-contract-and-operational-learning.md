# ADR 0019: Frozen property contract and prospective operational learning

- Status: Accepted
- Date: 2026-08-03
- Decision owner: Raymond Odian-Floyd

## Decision

Freeze the current scope-first property estimator as `property-product-contract.v1` and put the estimate → bid → approved change order → final outcome loop around immutable estimate snapshots. Every captured estimate records calculation policy, construction taxonomy, scope catalog, median artifact, contingency policy, and application versions. Comparisons must expose version differences rather than silently combine unlike estimates.

Operational estimates require stable property and project identifiers. Missing construction type, job type, or inspection information remains missing. Contractor documents retain an identity token, document reference, original text, inclusions, exclusions, amounts, and mapping confidence. Ambiguous lump sums remain unmapped instead of being divided into falsely precise scope rows.

Final outcomes distinguish price variance on the originally defined work from approved scope growth and quantity changes. Prospective metrics remain diagnostic under the named gates in the [operational accuracy loop](../OPERATIONAL_ACCURACY_LOOP.md) and the summary below. Evidence can become eligible for Raymond's review only after all promotion criteria pass; the application never promotes evidence automatically.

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
from governed-serving-eligible, SHA-verified manifests. The serialized manifest
field remains `production_eligible`; as clarified by ADR 0018, it represents
artifact-integrity and governed-serving requirements only, not prospective
accuracy or product production readiness. The changed taxonomy and
application versions are `construction-taxonomy.v1.1` and
`realbooks-property-estimator.v1.1`. Existing v1 snapshots remain immutable and
must not be silently relabeled.

## Governance amendment - 2026-08-13

`property-product-contract.v4` is the active contract for new estimates;
versions 1-3 are superseded only for new estimate capture. Historical snapshots
retain their original versions and remain readable according to their recorded
lineage. The active manifest is [the v4 property-pricing contract](../../data/reference/property_pricing_contract.v1.json),
while the [legacy product contract](../../data/reference/property_estimator_product_contract.json)
is retained as v2 lineage only.

`property-product-contract.v3` was an intermediate governed contract. No
standalone v3 product-contract manifest is tracked in this repository, which is
an audit-trail limitation rather than permission to infer undocumented policy.
The only nearby version-3 lineage that is recoverable is the separate
[persistence schema 3](../architecture/property_estimate_persistence.md):
reviewed v1/v2 snapshot migrations add indexed state, county, and pricing-zone
identity plus unique append-only override events without recalculating
historical estimates. That persistence lineage is not a product-contract
manifest and does not establish additional v3 pricing-policy changes.

The v4 contract adds explicit quantity-basis arithmetic, finish and geographic
policy lineage, provisional public-market guardrails, stable Florida
pricing-zone identity, and complete geographic provenance without rewriting
the frozen catalog. Operational schema v5 and performance policy v5 require the
causal estimate → user budget → comparable bid → approved contract →
documentary final-paid chain. Manual line adjustments are stored separately as
signed deltas and are scored against the untouched system amount. These changes
do not authorize an accuracy or competitor-superiority claim; promotion still
requires prospective, scope-aligned evidence and Raymond's explicit review.

### Active geographic precedence and supersession

For new v4 estimates, the governed county-to-Florida-zone crosswalk supersedes
the earlier metro-profile lookup described in ADR 0017. ZIP codes are used only
to resolve counties; ZIP itself is not an independently learned pricing level.
The active order is:

1. technically reviewed Florida county-to-zone identity, with stakeholder
   approval still pending and every multiplier fixed at 1.00;
2. provisional state benchmark multiplier; and
3. neutral national/default multiplier of 1.00.

Metro profiles remain historical or explicitly named research lineage; they
are not a second active v4 pricing adjustment. Florida zone and state
multipliers are benchmark priors, not validated local effects.

### Operational governance gates

The controlling policy is the [operational accuracy loop](../OPERATIONAL_ACCURACY_LOOP.md),
using operational schema v5, performance policy `prospective-performance.v5`,
and governance policy `operational-gates.v3`:

| Gate | Requirement | What passing permits |
| --- | ---: | --- |
| Intake validation | 25 complete prospective estimates | Evaluate workflow completeness |
| Bid comparison | 20 projects with comparable bids | Measure estimate-to-bid error |
| Early outcomes | 15 completed projects | Diagnostic analysis only |
| Calibration candidate | At least 30 independently linked completed properties | Test interval calibration |
| Accuracy claim | A larger, stable, multi-market prospective sample and Raymond Odian-Floyd's decision | Consider an external claim |

Passing one threshold authorizes only its associated analysis. It never
auto-promotes evidence or authorizes an accuracy claim. Promotion also requires
comparable scope and quantity, real property/project linkage, causal timing,
resolved accounting, sufficient independent-property support, and demonstrated
prospective improvement over the active fallback.

## Final approval boundary

These ADRs support presenting a governed, scope-first property-estimation
architecture with reproducible pricing policies and an operational learning
pathway. They do not support claims that the calculator is locally accurate;
that Florida geographic effects are validated; that national coverage is
complete; that the displayed low/high range is prospectively calibrated; that
the system is production-ready; or that operational outcomes have already
improved prices.

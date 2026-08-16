# ADR 0018: Construction taxonomy and all-source median hierarchy

- Status: Accepted
- Date: 2026-07-31
- Decision owner: Raymond Odian-Floyd

## Context

The 56-scope catalog needs a construction-aware starting price even though the
available sources have different evidence roles, taxonomies, quantities, and
levels of specificity. Historical RealBooks accounting rows do not reliably
identify every new scope or quantity, external and synthetic rows are priors,
and reviewed operational outcomes are not yet available at sufficient scale.
The architecture therefore needs a deterministic fallback hierarchy that
preserves evidence provenance and missingness without presenting a blended
benchmark as observed local truth.

## Decision

For starting-price construction, this decision supersedes ADR 0016's catalog-
only starting allowance and ADR 0017's direct static-geography initialization.
Their scope catalog, evidence roles, credibility feedback, anomaly review, and
no-ZIP-learning controls remain in force. ADR 0018 makes the all-source median
hierarchy the default property-estimator starting-price path.

The 56 Faster Freedom scopes remain the primary catalog. Each estimate also
records a construction subcategory and controlled job type. Job type means the
action performed on the construction system: full or partial replacement, new
installation, repair, refinishing, maintenance, demolition, cleaning, or
documentation.

Geography supplies construction defaults and applicability rules. For example,
Florida exterior-wall choices include stucco, concrete block, and vinyl siding;
Ohio choices include vinyl siding, brick, and fiber cement. The user confirms
the construction system. Geography alone is not treated as the construction
system.

Usable, unit-normalized observations from RealBooks history, operational
outcomes, external benchmarks, synthetic priors, and the workbook catalog are
aggregated as medians. Every result retains counts, P10/P90 dispersion, source
composition, and mean mapping confidence. The lookup order is:

1. exact scope + construction subcategory + job type;
2. scope + construction subcategory;
3. scope;
4. Faster Freedom catalog price.

Historical records without trustworthy quantity are usable only for job-basis
scopes. Ambiguous accounting mappings retain reduced confidence. External and
synthetic records remain labeled priors even when included in the starting
median; they do not become observed transaction truth.

### Aggregation and source-volume policy

The implemented builder includes eligible observations row by row after each
source adapter applies its own normalization and eligibility rules. Historical
rows without defensible quantities are limited to job-basis scopes; external
rows must satisfy the normalized observation contract; and operational rows
must be prospective, completed, scope-reconciled, accounting-resolved, and
reviewed for median use. Duplicate scope-line IDs within one final outcome are
rejected, while stable operational record uniqueness is enforced by the
operational store.

The current median calculation does **not** summarize within source first, cap
the number of rows contributed by a source, weight rows by source role, or
weight price values by `mapping_confidence`. Mapping confidence must be a valid
value from 0 to 1 and is reported as an unweighted mean; source composition and
observation counts are retained for audit. No general cross-source
deduplication is performed. Consequently, a high-volume source can dominate a
median. That is a known architectural limitation and a required review item
before a new median artifact can be approved for governed serving. The retained
v1 artifact is not serving eligible, so the active runtime visibly falls back
to the catalog.

Broad geographic benchmark factors are applied only after the applicable
construction system and its median fallback have been resolved. Future direct
outcomes retain the existing anomaly, linkage, and credibility gates.

## Consequences

- Every resolved price names its fallback level and retains source-role
  composition rather than collapsing all evidence into transaction truth.
- Construction system and job type are resolved before geography is applied.
- The row-level policy is deterministic and auditable, but it is sensitive to
  unequal source volume. A future serving artifact needs an explicit approved
  balancing, deduplication, or weighting policy if review finds dominance.
- P10/P90 are source dispersion summaries, not prospectively calibrated
  prediction intervals.
- Neither artifact integrity nor hierarchy coverage establishes local accuracy
  or production readiness.

## Implementation

- Taxonomy and aggregation: `pricing.construction_taxonomy`
- Aggregate builder: `scripts/build_construction_price_medians.py`
- Estimator: `pricing.scope_catalog.estimate_scope_cost`
- Interface: `app/demo_streamlit_app.py`
- Florida hierarchy tests: `tests/test_faster_freedom_scope_catalog.py`

## Implemented composition clarification - 2026-08-01

The property estimator composes any number of catalog scopes through the same
hierarchy. Quick mode only proposes a basket; detailed mode exposes the full
taxonomy. Overrides remain separate from resolved medians, property square
footage is diagnostic only, and contingency is a deterministic planning policy.
This clarification does not reopen or alter the accepted taxonomy decision.

## Artifact and missingness clarification - 2026-08-03

A generated median is usable only with a matching SHA-256 manifest, complete
governed input hashes, generation metadata, and a governed-serving-eligible
status. The serialized manifest field remains named `production_eligible` for
schema compatibility. In this field, eligibility means only that the required
governed inputs are present, the artifact hash matches, and a recorded promotion
authorizes that artifact version. It does not establish prospective accuracy,
local accuracy, product production readiness, or an accuracy claim.
Missing or unverified artifacts fail to the visibly versioned catalog fallback;
they are never labeled `construction-price-medians.v1`. Missing job type and
unconfirmed construction remain null and select broader hierarchy nodes.
Reviewed, accounting-resolved operational line outcomes are an explicit builder
input; property-level lump sums cannot be forced into exact median nodes.

# ADR 0018: Construction taxonomy and all-source median hierarchy

- Status: Accepted
- Date: 2026-07-31
- Decision owner: Raymond Odian-Floyd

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

Broad geographic benchmark factors are applied only after the applicable
construction system and its median fallback have been resolved. Future direct
outcomes retain the existing anomaly, linkage, and credibility gates.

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
governed input hashes, generation metadata, and a production-eligible status.
Missing or unverified artifacts fail to the visibly versioned catalog fallback;
they are never labeled `construction-price-medians.v1`. Missing job type and
unconfirmed construction remain null and select broader hierarchy nodes.
Reviewed, accounting-resolved operational line outcomes are an explicit builder
input; property-level lump sums cannot be forced into exact median nodes.

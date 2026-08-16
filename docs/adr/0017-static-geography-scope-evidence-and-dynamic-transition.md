# ADR 0017: Static geography, scope evidence, and dynamic transition

- Status: Accepted
- Date: 2026-07-28
- Decision owner: Raymond Odian-Floyd
- Supersedes: the catalog-lane geography behavior in ADR 0016

## Context

ADR 0016 established the Faster Freedom scope catalog and direct-outcome
credibility loop. The next implementation requires every catalog scope to show
what current RealBooks history can describe, make synthetic development data
use the exact scope contract, initialize prices by location, and remain ready
to learn from future finalized outcomes.

The current 1,202-row canonical RealBooks table predates `scope_id`, exact
quantity/unit, and several new scope fields. It can support honest accounting
category or subcategory aggregates, but it cannot be retroactively presented
as direct evidence for a new catalog scope. Synthetic rows can match the new
schema but cannot prove RealBooks accuracy.

## Decision

### Three separate evidence layers

Each scope estimate may display:

1. a Faster Freedom static catalog prior;
2. a versioned historical RealBooks proxy aggregate; and
3. a scope-aligned synthetic scenario aggregate.

The three roles remain explicit in storage, response payloads, the interface,
and tests. Historical proxy and synthetic rows have
`eligible_for_dynamic_weight=False`.

### Historical RealBooks aggregates

Every catalog scope maps to the narrowest available historical
`service_category/sub_category` pair. The mapping records its match level,
rationale, and how many new scopes share the same old accounting bucket.
Aggregates contain row count, total amount, mean, median, P10, P90, unique
property count, and ZIP count.

These are descriptive proxies. The same historical transaction may appear in
several scope summaries when the old category is broader than the new scope.
Therefore proxy totals must not be summed across scopes and proxy rows cannot
earn direct credibility.

### Scope-aligned synthetic rows

The synthetic product uses the exact new fields: stable `scope_id`, category,
component, operation, work action, labor trade, material class, physical
scope, finish tier, quantity, unit, labor/material totals, and broad geography
profile. It is generated deterministically from the catalog and public static
geography priors without copying private RealBooks rows.

Synthetic rows are research scenarios only. They receive zero dynamic weight,
zero prospective support, and cannot be used as observed production accuracy.

### Static broad-geography initialization

The catalog is anchored to North Port–Sarasota–Bradenton, Florida. Public
state-level renovation indices are rebased to Florida. Tracked Florida metro
profiles apply a damped labor adjustment:

```text
labor_factor = 1 + labor_share_prior * (metro_labor_index - 1)
static_geographic_price = catalog_price
                        * rebased_state_multiplier
                        * labor_factor
```

`labor_share_prior` is a versioned engineering assumption by scope. It is not
presented as an observed RealBooks labor/material split.

ZIP is diagnostic. ZIPs inside one broad profile receive the same initial
price. These factors are benchmark priors, not validated geographic effects.
This catalog policy does not alter the frozen positive-billing pilot, whose
production geography weight remains zero.

### Current property-contract supersession

For new estimates captured under `property-product-contract.v4`, the governed
county-to-Florida-zone crosswalk in ADR 0019 supersedes the metro-profile
lookup above. ZIP is used only to resolve county identity; ZIP is not an
independently learned or priced geographic level. The metro formulation remains
historical architecture and may still be used in research products that name
it explicitly, but it is not the active v4 property-estimator lookup.

Florida county-zone assignments remain pending stakeholder approval and every
Florida zone multiplier is fixed at 1.00 pending local validation. State
multipliers remain provisional benchmark priors. Neither policy demonstrates a
local accuracy advantage.

### Dynamic transition

Only a finalized, operational, correctly normalized outcome with the exact
`scope_id`, stable project/property linkage, and the same broad geography
profile may enter the credibility calculation. The existing anomaly and human
review gates remain binding.

For a request in market `g`:

```text
w = n_eff(scope_id, g) / (n_eff(scope_id, g) + 25)
estimate = (1 - w) * static_geographic_price
         + w * same-market observed unit cost
```

The static broad-geography factor applies only to the static side of the
blend. It is never multiplied onto observed outcomes. As direct same-market
support grows, the static share approaches zero transparently. Outcomes from
another broad market do not silently transfer.

## Consequences

- Every scope has a reproducible descriptive RealBooks aggregate even though
  direct scope-level outcomes do not yet exist.
- Synthetic development data conforms to the future intake contract.
- The system has reproducible location-adjusted benchmark initialization
  without claiming ZIP-level learning or demonstrated local accuracy.
- Future RealBooks outcomes can replace static weight without a schema or
  estimator redesign.
- Historical proxies and synthetic rows cannot inflate support or simulate
  production learning.

## Implementation

- Geography and evidence products: `pricing.scope_evidence`
- Product generation: `scripts/build_scope_evidence_products.py`
- Static and dynamic estimator: `pricing.scope_catalog`
- Interface: `app/demo_streamlit_app.py`
- Tests: `tests/test_faster_freedom_scope_catalog.py` and
  `tests/test_demo_streamlit_app.py`

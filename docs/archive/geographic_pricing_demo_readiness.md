# Geographic Pricing Demo Readiness

## Canonical resolver

`resolve_price_for_location()` is the canonical geographic pricing resolver. It builds support from transaction-level evidence, enriches ZIP-only transactions from the geographic reference table, and returns an auditable `GeographicPricingResolution` payload plus fallback trace diagnostics.

The legacy `resolve_geographic_price()` support-table resolver has been removed because it duplicated fallback logic and could diverge from the transaction-level resolver.

## Fallback hierarchy

For a requested service category and ZIP, the resolver checks:

1. Exact ZIP support.
2. Nearest ZIP with credible same-service support within `max_distance_miles`, using the explicit `nearest_zip` support threshold.
3. Provisional pricing zone from the ZIP reference table.
4. County.
5. CBSA.
6. State.
7. Service-category baseline.

Each geography must meet its configured minimum support and pass the coefficient-of-variation guardrail before it can be selected. ZIPs are normalized before matching, including integer ZIPs, leading-zero ZIPs, and ZIP+4 values.

## Credibility formula

Selected local evidence is blended with the service-category baseline:

`final = credibility_weight * local_estimate + (1 - credibility_weight) * baseline_estimate`

The base weight is:

`credibility_weight = support_count / (support_count + min_support)`

The weight is bounded between 0 and 1. High coefficient of variation reduces or rejects local support, and stale transaction recency reduces the weight. This keeps sparse or aging evidence from fully overriding the baseline.

## Zone validation limitation

Current zones are provisional, credibility-weighted grouping aids. They are not validated pricing zones unless separate validation tests show stable, repeatable cost differences after controlling for service mix and sample-size effects. Demo language should call them provisional zones or credibility-weighted geographic groupings.

## Provider geography boundary

Provider/listing geography is diagnostic only. It can flag data-quality issues such as service-area listings, conflicting addresses, or ZIP-centroid precision, but it must never affect support counts, selected geography, credibility weight, or final estimates. Resolver output includes provider geography summaries only for audit context.

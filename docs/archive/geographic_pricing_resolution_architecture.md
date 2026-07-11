# Geographic Pricing Resolution Architecture

## 1. Project Objective

The objective is not merely to assign a ZIP to a zone. The objective is:

location + service category + available support data -> most credible rehab cost estimate -> confidence/warnings/explanation

Each estimate should make clear which geographic level was selected, how much support exists, whether geography was credible enough to use, and when the service-category baseline remains the safer answer.

## 2. Three-Tier Pricing Intelligence Model

Tier 1 is seed data and baseline pricing. These estimates provide the first auditable fallback when local data is sparse.

Tier 2 is live transaction pricing. RealBooks transactions become increasingly important as support counts grow and holdout error shows that geography improves estimates.

Tier 3 is user personalization. Investor-specific behavior is future-facing unless already implemented and validated. Immediate repo work should focus on Tier 1 and Tier 2.

Credibility weighting is the bridge between seed data and live transactions: sparse local medians are shrunk toward broader baselines, while stronger local support receives more weight.

## 3. Geographic Pricing Hierarchy

The intended fallback hierarchy is:

- exact ZIP + service category, if credible
- nearby ZIP cluster / nearest ZIP inheritance, if credible
- city or local zone, if credible
- county, if credible
- CBSA/metro, if credible
- state/region fallback
- service-category baseline

Local geography must not override the service-category baseline just because a local row exists. Support diagnostics and error validation decide whether local geography is credible.

## 4. Static First, Dynamic Later

Static ZIP/zone mappings are the initial implementation because they are explainable and auditable. Dynamic clustering should not replace static zones until enough transaction data exists. Dynamic clustering must be evaluated by holdout error before becoming part of production pricing.

## 5. Provider/Listing Geolocation Policy

Provider/listing data is a support signal. Angi-style search pages are service-area surfaces, not clean HQ-location data. Search city, provider HQ, registry address, operating address, service area, and job location are distinct concepts.

Provider geo features may inform confidence, coverage, and market-density diagnostics. Provider geo features must not directly set final price, zone, or location factor. Pricing truth comes from approved pricing records and live RealBooks transaction support, not marketplace listing geography.

## 6. Sparse-ZIP Inheritance Policy

ZIPs without direct transaction support may inherit from nearby ZIPs with credible support. This is a seed-collapse or proximity-inheritance mechanism, not direct local data.

Inheritance must be distance-aware, must produce warnings, and must never be presented as direct local support. Any inherited ZIP-level price should be tagged as `nearest_zip_inherited`.

## 7. Auditability Requirements

Every estimate should eventually expose:

- selected geographic level
- support count
- fallback method
- confidence level
- warnings
- baseline estimate
- local estimate, if used
- credibility weight
- final estimate

The current geographic pricing system is provisional until validated against sufficient live transaction data. Static ZIP/zone assignments and provider-location signals should not be treated as final pricing truth.

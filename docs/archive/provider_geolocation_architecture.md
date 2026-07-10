# Provider Geolocation Architecture

Provider/listing geolocation features are diagnostic support signals. They should not directly determine price, zone assignment, or local adjustment factors until validated against out-of-sample pricing error.

## Why Listing Instances And Provider Entities Are Separate

Marketplace listing rows are search-context surfaces. A single provider can appear in Sarasota, Bradenton, Venice, and other searches with the same or different public contact details. `ProviderListingInstance` preserves each observed row exactly enough for audit, while `CanonicalProviderEntity` stores a deduplicated provider identity built from deterministic evidence.

This separation prevents the system from overwriting listing evidence while still allowing repeated listings to contribute to provider-level diagnostics.

## Search City Is Not Provider HQ

Angi search city means the provider surfaced for that search context. It is not proof that the provider has headquarters, staff, or a shop in that city. Search city is represented as `search_surface_city` or service-area context, not as a physical operating location.

## Provider HQ Is Not Job Location

Provider headquarters, registry principal address, public contact address, operating shop, service area, and job location are different roles. A provider HQ can be outside the job market while crews still serve that market. Conversely, a job location is the property being repaired and should be modeled separately.

## ZIP-Centroid Coordinates

ZIP-centroid coordinates are approximate geography. They are useful for sparse fallback, rough distance checks, and support diagnostics, but they are not rooftop geocodes and must not be stored as exact physical addresses. Any ZIP-centroid coordinate should carry `coordinate_precision = "zip_centroid"` plus `zip_centroid_approximation` and `low_geocode_precision` flags.

## Location Role

`location_role` describes what the location represents:

- `job_location`
- `provider_hq`
- `public_contact_address`
- `registry_principal_address`
- `operating_address`
- `service_area`
- `search_surface_city`
- `unknown`

## Location Confidence

`location_confidence` summarizes the most important quality signal, such as `exact_public_match`, `registry_conflict`, `suite_conflict`, `service_area_only`, `outside_search_metro_hq`, `zip_centroid_only`, or `missing_address`.

## Flags

Flags preserve address-quality issues without collapsing them into one supposed truth address. Key flags include address and registry conflicts, suite conflicts, service-area-only rows, out-of-metro headquarters, home-based candidates, industrial or office-suite signals, missing address or ZIP, cross-city listings, search-area inflation, and low geocode precision.

## Entity Resolution

Canonical providers are built with deterministic exact matching only:

1. website domain plus normalized business name
2. phone plus normalized business name
3. normalized address plus normalized business name
4. exact normalized business name only when supported by category and metro context

The system does not use fuzzy name matching in this phase, because false merges are more damaging than duplicate entities for the prototype.

## Support Signals Only

Provider geolocation support features can expose counts, risk flags, confidence scores, and warnings. They must not compute final prices, overwrite price estimates, assign zones, or create local cost factors. Later pricing modules may use these fields only after proving predictive value through holdout validation.

## Known Limitations

- Public marketplace listings may be incomplete or stale.
- Registry and public-contact addresses may differ for valid business reasons.
- ZIP centroids do not identify actual provider or job locations.
- The K5 metro ZIP set is a working reference, not a final market boundary.
- Entity resolution is conservative and may leave duplicate providers separate.

## Next Steps

- Collect approved provider listing data in the listing-instance template.
- Compare provider-level diagnostics against real job-location outcomes.
- Validate whether any provider density or quality signal reduces out-of-sample pricing error.
- Keep geography support features separate from pricing estimates until that validation exists.

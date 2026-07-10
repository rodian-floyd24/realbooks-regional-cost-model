# Multi-Resolution Geolocation Architecture

RealBooks now separates official/reference geography from experimental pricing
geography. The current MVP still prices through the existing ZIP-first resolver,
but the metadata stack can describe richer location evidence when available.

## Resolution Stack

The geography stack supports these layers, with missing layers allowed:

1. address or latitude/longitude, if available
2. ZIP code
3. city/place/municipality
4. county
5. CBSA/metro area
6. candidate experimental pricing zone
7. nearest known transaction ZIP distance
8. fallback trace

Sparse MVP rows can still contain only `zip_code`, `state`, category, and cost.
No external geocoding API is required.

## Module Split

| Module | Purpose |
| --- | --- |
| `geo/official_geography.py` | Resolves official/reference geography from transaction inputs and reference data. |
| `geo/geographic_resolution.py` | Builds the combined metadata payload used by resolver/reporting outputs. |
| `geo/candidate_pricing_zones.py` | Defines experimental Sarasota/Venice/Bradenton candidate zones. |
| `geo/distance_features.py` | Computes centroid distance and nearest transaction ZIP diagnostics. |
| `geo/geography_schema.py` | Dataclasses for official geography, candidate zones, distance features, and combined metadata. |
| `geo/validation_status.py` | Compatibility exports for validation-status taxonomy. |

## MVP Constraint

Defined zones are not validated zones. ZIP/county/CBSA can be official reference
geography, but candidate pricing zones remain experimental until out-of-sample
evaluation shows they improve prediction credibility after controlling for
service mix and support counts.

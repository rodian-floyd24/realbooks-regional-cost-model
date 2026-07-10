# Geographic Pricing Resolution Workflow

## Purpose

Resolve service category + location + available support data into the most credible rehab cost estimate, with confidence, fallback method, warnings, and audit trace.

## Inputs

- Service category.
- ZIP code.
- Approved transaction cost observations.
- ZIP/county/CBSA/zone reference data.
- Optional provider geolocation support diagnostics.

## Reference Data

Reference rows identify ZIP, city, county, CBSA, candidate zone, coordinates, and coordinate precision. ZIP-centroid coordinates must remain marked as approximate.

## Transaction Support Diagnostics

Support diagnostics count observations and summarize median, mean, dispersion, recency, and credibility by service category and geography. Local geography must meet support and variance checks before it is selected.

## Fallback Hierarchy

The resolver tries exact ZIP, nearest credible ZIP, zone, county, CBSA, state, and then service-category baseline. If no baseline exists, it returns unresolved with confidence `none`.

## Credibility Weighting

Local medians are blended with service-category baselines using bounded credibility weights. The resolver must prefer the most credible pricing signal, not the most granular geography. A weak ZIP-level estimate should be shrunk toward or replaced by broader baselines.

## Sparse ZIP Inheritance

Sparse ZIPs may inherit from the nearest credible ZIP only when distance is within the configured limit. Inherited results are always tagged with `nearest_zip_inherited` and warning text.

## Provider Geolocation Support Signals

Provider/listing geolocation features are diagnostic support signals only. They may describe market coverage, address quality, service-area inflation, and provider-density context, but they do not directly determine the final rehab cost estimate.

## Output Schema

Results include input ZIP, normalized ZIP, service category, selected geographic level, selected ID and label, assignment method, baseline estimate, local estimate, final estimate, credibility weight, support count, confidence, warnings, fallback trace, provider support summary, and metadata.

## Warnings And Confidence

Warnings explain invalid ZIPs, missing reference data, weak support, nearest-ZIP inheritance, fallback use, approximate ZIP-centroid coordinates, and unresolved estimates. Confidence reflects support and credibility weight.

## Validation Against Holdout Error

Validation reports compare service-category baseline, ZIP, zone, county, CBSA, nearest-ZIP inheritance, and credibility-weighted hierarchy. If baseline MAE wins, geography remains provisional.

## Current Limitations

Static ZIP/zone mappings are candidate geographies. Dynamic clustering remains future work. Provider geolocation and Angi-style listing signals are support-only. More live transaction data is required before claiming geographic uplift.

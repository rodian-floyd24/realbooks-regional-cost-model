# Geographic Zone Validation

## Purpose

This document defines the RealBooks/K5 geographic validation framework for moving from manually defined MVP zones toward legitimate, auditable regional cost zones.

The current task does not finalize regional pricing zones. It creates the validation framework needed to decide which zones are credible.

## Definitions

### Manually Defined MVP Zone

A manually defined MVP zone is a provisional business-defined grouping used for early fallback logic. These zones are useful for prototypes because they make sparse geography easier to reason about, but they are hypotheses rather than validated market boundaries.

### Authoritative Geography

Authoritative geography is derived from recognized external sources such as Census TIGER/Line, Census ZCTAs, HUD-USPS crosswalks, county boundaries, places, or CBSA relationships.

Relevant source caveats:

- Census TIGER/Line files provide official Census geographic entities and boundaries.
- ZCTAs are approximate Census representations of ZIP service areas.
- ZCTAs are not official USPS ZIP delivery boundaries.
- HUD-USPS crosswalks are useful for connecting USPS ZIPs to counties, tracts, CBSAs, and other Census geographies.
- ZIPs can cross county boundaries, so the validation layer must preserve one-to-many ZIP relationships.

### Validated Cost Zone

A validated cost zone is a geography or group of geographies that has both:

1. defensible geographic consistency, and
2. enough transaction support and error-performance evidence to justify use in cost estimation.

Administrative consistency alone is not sufficient. A zone can be geographically plausible but still too sparse or too noisy for cost estimation.

## Current Workflow

The K5 validation workflow:

1. Loads cleaned K5 transactions.
2. Loads a documented ZIP/county/CBSA crosswalk.
3. Normalizes ZIP, county, state, CBSA, and source metadata.
4. Flags multi-county ZIPs.
5. Selects primary county from allocation ratio or documented primary county.
6. Validates K5 ZIP county/city values against the crosswalk.
7. Summarizes current provisional zone composition.
8. Compares geographic grouping performance against a service-category-only baseline.
9. Generates keep, merge, split, needs-more-data, or manual-review recommendations.

## Current Data Source Scope

The repository currently includes a documented K5 ZIP subset structured like HUD-USPS ZIP-county/CBSA crosswalk data. This is enough to make the K5 validation workflow deterministic and auditable for the observed K5 ZIPs.

For broader use, this subset should be replaced or augmented with official HUD-USPS and Census files. The source metadata fields are retained so future crosswalk vintages can be audited.

## Validation Statuses

ZIP administrative validation statuses:

- `administratively_validated`
- `admin_validated_with_warning`
- `needs_review`
- `inconsistent`
- `insufficient_reference_data`

Legacy output labels `validated_exact` and `validated_with_warning` may appear
in older reports. They mean administrative crosswalk validation only and do not
indicate statistically validated pricing zones.

Zone recommendations:

- `keep_for_mvp`
- `merge_with_neighbor`
- `split_required`
- `needs_more_data`
- `remove_from_estimator`
- `manual_review_required`

## Limitations

This geographic validation is exploratory and does not finalize pricing zones. Census/HUD geography can validate administrative consistency, but cost-zone validity also requires observed transaction support, out-of-sample prediction performance, and human review. ZCTAs are approximate ZIP representations and should not be treated as official USPS delivery boundaries.

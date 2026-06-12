---
name: realbooks-geographic-pricing
description: Use when implementing or reviewing RealBooks geographic pricing resolution, including ZIP, nearest-ZIP, zone, county, CBSA, state, baseline fallback, support counts, and output warnings.
---

# RealBooks Geographic Pricing Skill

## Purpose

Use this skill when modifying, reviewing, or explaining the RealBooks geographic pricing resolver.

The resolver should produce an auditable estimate, not merely a number.

## Canonical Fallback Hierarchy

Use this order:

1. ZIP exact credible support.
2. Nearest credible ZIP within max distance.
3. Validated or provisional zone.
4. County.
5. CBSA.
6. State.
7. Service-category baseline.
8. Unresolved if no baseline exists.

Do not skip levels unless reference data is missing.

## Required Resolver Inputs

The resolver should accept:

- service_category
- input_zip
- transactions or support table
- geo_reference
- baseline estimator or baseline table
- optional provider_geo_support diagnostics
- min_support_config

## Required Resolver Output

Return a structured object or payload with:

- input_zip
- normalized_zip
- service_category
- selected_geo_level
- selected_geo_id
- selected_geo_label
- assignment_method
- support_count
- baseline_estimate
- local_estimate
- final_estimate
- credibility_weight
- confidence
- warnings
- metadata
- fallback_trace

## Geographic Support Rules

Support must be calculated by service category and geography.

Support table should include:

- service_category
- geo_level
- geo_id
- geo_label
- support_count
- median_cost
- mean_cost
- std_cost
- iqr_cost
- min_cost
- max_cost
- most_recent_transaction_date
- oldest_transaction_date
- recency_days
- cost_cv
- is_credible
- credibility_reason

## Reference Enrichment Rule

If transaction data contains only ZIP, the support builder must enrich transactions using `geo_reference`.

Required reference fields may include:

- normalized_zip
- county_fips
- county_name
- cbsa_code
- cbsa_name
- state
- zone_id
- zone_name
- latitude
- longitude

Never discard `geo_reference` silently.

## Threshold Defaults

Suggested MVP defaults:

- ZIP: 10
- nearest ZIP: 10
- zone: 15
- county: 20
- CBSA: 25
- state: 30
- max distance: 25 miles
- max cost CV: 1.0

These are engineering defaults, not learned parameters.

## Warning Requirements

Add warnings when:

- ZIP is invalid.
- ZIP is not found in reference data.
- ZIP support is below threshold.
- Nearest ZIP is inherited.
- Zone fallback is used.
- County fallback is used.
- CBSA fallback is used.
- State fallback is used.
- Geography is not credible.
- Baseline only is used.
- No estimate is available.

## Provider Geography Rule

Provider/listing geography is diagnostic only.

It must not:

- Change support counts.
- Select geography.
- Adjust final estimate.
- Create local cost factors.
- Create zone assignments.
- Create pricing coefficients.

## Implementation Checklist

Before finishing geographic-pricing work, verify:

- Reference ZIPs are normalized.
- Transaction ZIPs are normalized.
- Fallback trace records rejected/skipped/accepted levels.
- Confidence levels match support quality.
- Output is JSON-serializable.
- Tests cover every fallback level.

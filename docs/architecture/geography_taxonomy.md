# Geography Taxonomy for Rehab-Cost Estimation

This document separates geography used to observe jobs, validate reference
relationships, describe providers/listings, test candidate pricing zones, promote
validated pricing zones, and explain resolver fallback. It is additive and does
not make Candidate C canonical.

## 1. Current Geography-Field Inventory

| Field or concept | Current locations | Current use |
| --- | --- | --- |
| `zip_code`, `normalized_zip`, `input_zip` | transaction schemas, reference schemas, `geo/zipcodes.py`, support tables, resolver, demos, tests | Observed job/property input, ZIP normalization, reference joins, resolver support level. Preserve as string. |
| `city`, `city_or_place`, `metro_area` | transaction/reference schemas, crosswalks, provider listing schema, zone fallback helpers | Administrative/reference context or listing/search context depending on table. Not automatically a pricing zone. |
| `county`, `county_name`, `county_fips`, `primary_county` | transaction schemas, ZIP crosswalks, support tables, resolver reference joins | Administrative geography used for fallback and validation. ZIP/county consistency is reference validation, not proof of pricing validity. |
| `cbsa_code`, `cbsa_name`, `metro_area` | ZIP crosswalks, support tables, resolver | Administrative/reference metro geography used as a broad fallback. |
| `state` | transaction/reference/provider schemas, crosswalks, support tables, resolver | Administrative geography and broad fallback. |
| `regional_cost_zone`, `zone_id`, `region_zone_id`, `current_zone_id`, `proposed_zone_id` | transaction schema, `geo/zones.py`, support table, validated-zone assignment | Candidate/provisional pricing-zone identifiers. They are not statistically validated unless explicit evidence gates pass. |
| `STATIC_ZIP_TO_ZONE`, `get_initial_sarasota_zones()` | `geo/zones.py` | Two existing candidate zone vocabularies. They are intentionally distinct and provisional. |
| Candidate C and diagnostic clusters | `geo/zone_design.py`, scripts/tests/docs | Experimental zone design study only. Not canonical, not resolver/demo input. |
| provider public/registry/operating addresses | `geo/provider_schema.py`, reference templates, provider tests | Provider/listing geography. Diagnostic only; must not price jobs. |
| `public_contact_city/state/zip`, `canonical_city/state/zip` | provider schemas/templates | Provider contact/entity geography, not observed job geography. |
| `search_area`, `search_area_state`, `primary_service_area_raw`, `observed_search_areas` | provider schemas/templates/support features | Listing/search/service-area geography. Diagnostic-only market coverage signal. |
| `latitude`, `longitude`, `coordinate_precision` | provider schema, ZIP reference/resolver metadata | Coordinate metadata. ZIP centroid precision is approximate and should emit warnings. |
| `selected_geo_level`, `selected_geo_id`, `selected_geo_label`, `assignment_method`, `fallback_trace` | `pricing/resolution.py`, `pricing/geographic_pricing_resolution.py` | Resolver/fallback geography explaining which support cell was used. |

## 2. Proposed Taxonomy

Controlled enums live in `realbooks_cost_model.geo.taxonomy`:

| Enum | Purpose | Key values |
| --- | --- | --- |
| `GeoEntityType` | What kind of geography the value represents | `observed_job_location`, `administrative_reference`, `provider_listing_location`, `candidate_pricing_zone`, `validated_pricing_zone`, `resolver_fallback`, `diagnostic_cluster`, `service_category_baseline` |
| `GeoPrecision` | Spatial precision | `address`, `parcel`, `rooftop`, `street`, `zip`, `zip_centroid`, `city`, `county`, `cbsa`, `state`, `zone`, `regional`, `service_category`, `unknown` |
| `GeoEvidenceSource` | Source of the geography evidence | `transaction_record`, `live_transaction`, `historical_transaction`, `external_benchmark`, `seed_assumption`, `admin_crosswalk`, `provider_listing`, `provider_registry`, `search_surface`, `human_zone_design`, `statistical_validation`, `resolver_trace` |
| `GeoPricingRole` | Whether/how the field can affect pricing | `observed_job_input`, `reference_validation_only`, `market_supply_context`, `provider_diagnostic_only`, `candidate_zone_experimental`, `validated_pricing_input`, `resolver_fallback_input`, `baseline_only`, `not_for_pricing` |
| `GeoValidationStatus` | Validation state | `observed`, `administratively_validated`, `admin_validated_with_warning`, `provisional`, `experimental`, `insufficient_support`, `statistically_promising_pending_review`, `statistically_validated`, `stakeholder_approved`, `rejected`, `deprecated`, `diagnostic_only`, `unresolved` |

Promotion rule: only `GeoValidationStatus.STATISTICALLY_VALIDATED` may be used
to label a pricing zone as validated. ZIP/county/CBSA crosswalk checks can reach
administrative validation only.

`validated_pricing_zone` is a reserved future entity type. The current MVP does
not populate it. Legacy administrative labels such as `validated_exact` and
`validated_with_warning` are compatibility aliases only; they normalize to
administrative validation statuses and do not imply pricing-zone validation.

## 3. Mapping Existing Fields to Taxonomy

| Existing field(s) | Entity type | Precision | Evidence source | Pricing role | Validation status |
| --- | --- | --- | --- | --- | --- |
| transaction `zip_code`, resolver `input_zip` | `observed_job_location` | `zip` | `transaction_record`, `live_transaction`, or `historical_transaction` | `observed_job_input` | `observed` |
| transaction `county`, `state`, `metro_area` | `observed_job_location` when attached to a job; otherwise reference context | `county`, `state`, `cbsa`/`regional` | transaction export | `observed_job_input` for fallback lookup | `observed` until crosswalk checked |
| ZIP crosswalk `zip_code`, `county_fips`, `cbsa_code`, `city_or_place`, `primary_county` | `administrative_reference` | ZIP/county/CBSA/city | `admin_crosswalk` | `reference_validation_only` | `administratively_validated` or warning |
| provider `public_contact_*`, `canonical_*`, address fields | `provider_listing_location` | address/city/state/ZIP | `provider_listing` or `provider_registry` | `market_supply_context` / `provider_diagnostic_only` | `diagnostic_only` |
| provider `search_area`, `primary_service_area_raw`, `observed_search_areas` | `provider_listing_location` | city/regional/service area | `search_surface` | `market_supply_context` / `provider_diagnostic_only` | `diagnostic_only` |
| `STATIC_ZIP_TO_ZONE`, `get_initial_sarasota_zones()`, `regional_cost_zone`, `zone_id` | `candidate_pricing_zone` | `zone` | `seed_assumption` or `human_zone_design` | currently `resolver_fallback_input` only when existing resolver selects `zone`; otherwise `candidate_zone_experimental` | `provisional` |
| Candidate C `REVISED_MARKET_ZONE_CANDIDATE` | `candidate_pricing_zone` | `zone` | `human_zone_design` | `candidate_zone_experimental` | `experimental` |
| Candidate D diagnostic clusters | `diagnostic_cluster` | `zone`/cluster | `statistical_validation` diagnostic | `not_for_pricing` | `diagnostic_only` |
| resolver `selected_geo_level/id/label`, `fallback_trace` | `resolver_fallback` | selected level | `resolver_trace` plus support table source | `resolver_fallback_input` or `baseline_only` | level-specific; never implies zone validation |

## 4. Recommended Schema Changes

Additive fields for transaction/job-scope rows:

| Field | Type | Notes |
| --- | --- | --- |
| `geo_entity_type` | enum string | Default `observed_job_location` for transaction/job location records. |
| `geo_precision` | enum string | Usually `zip` for current MVP transaction data. |
| `geo_evidence_source` | enum string | `transaction_record`, `historical_transaction`, `live_transaction`, `external_benchmark`, or `seed_assumption`. |
| `geo_pricing_role` | enum string | `observed_job_input` for job geography. |
| `geo_validation_status` | enum string | `observed`, plus administrative warning metadata when crosswalks flag issues. |
| `scope_unit` | string enum candidate | e.g. `job`, `hour`, `sqft`, `linear_ft`, `room`, `door`, `window`, `fixture`, `unit`, `visit`, `month`. |
| `scope_quantity` | number | Quantity measured in `scope_unit`. |
| `job_complexity` | string enum candidate | `minor`, `standard`, `complex`, `major`, `unknown`. |
| `property_type` | string enum candidate | `single_family`, `condo`, `townhome`, `duplex`, `multifamily`, `mobile_home`, `commercial`, `unknown`. |
| `finish_level` | string enum candidate | `economy`, `standard`, `midgrade`, `premium`, `luxury`, `unknown`. |
| `urgency` | string enum candidate | `standard`, `expedited`, `emergency`, `after_hours`, `unknown`. |

Additive fields for resolver outputs already added:

| Field | Meaning |
| --- | --- |
| `geographic_level_used` | Same as `selected_geo_level`, exposed for stakeholder/reporting clarity. |
| `geographic_source` | Taxonomy source for selected geography. |
| `geo_pricing_role` | Whether selected geography is fallback input, baseline-only, or not for pricing. |
| `geo_validation_status` | Observed/admin/provisional/unresolved status for selected geography. |
| `credibility_label` | Same confidence label already emitted by resolver. |
| `warning_or_limitation` | First warning/limitation for quick display; full `warnings` remains canonical. |

## 5. Service-Category Taxonomy

Broad categories hide scope differences that can be larger than geographic cost
effects. Recommended subcategories:

| Broad category | Proposed subcategories |
| --- | --- |
| `repairs_maintenance` | `repairs_general_labor`, `repairs_general_materials`, `repairs_flooring_materials`, `repairs_kitchen_bath_materials`, `repairs_drywall_paint_prep`, `repairs_punch_list`, `repairs_exterior`, `repairs_turnover` |
| `contractor_labor` | `labor_general_contractor`, `labor_handyman`, `labor_plumbing`, `labor_electrical`, `labor_hvac`, `labor_roofing`, `labor_painting`, `labor_flooring`, `labor_landscaping`, `labor_demo_hauloff` |
| `utilities` | `utilities_electric`, `utilities_water`, `utilities_gas`, `utilities_municipal`, `utilities_connection`, `utilities_deposit`, `utilities_usage` |
| `materials` if separated later | `materials_flooring`, `materials_kitchen_bath`, `materials_lumber`, `materials_paint`, `materials_fixture`, `materials_appliance` |

Better service taxonomy improves geography detection because it reduces within-cell
variance before testing geography. A ZIP premium for emergency HVAC labor can be
washed out if the same category also contains minor handyman work and materials.
Cleaner category/scope labels make ZIP/county/zone residuals more interpretable
and make support-count gates meaningful by comparing like jobs to like jobs.

## 6. Recommended Tests

| Test | Guardrail |
| --- | --- |
| Taxonomy enum values are stable | Downstream CSV/report contracts can rely on controlled values. |
| Provider/listing schemas classify as `provider_diagnostic_only` | Provider address/search/service-area geography cannot be used as observed job geography. |
| Resolver output includes `geographic_level_used`, `geographic_source`, `support_count`, `credibility_label`, and `warning_or_limitation` | Every fallback estimate is explainable. |
| Candidate C and Candidate D statuses never equal `statistically_validated` | Experimental zones cannot become canonical accidentally. |
| ZIP/county/CBSA crosswalk validation maps to `administratively_validated`, not `statistically_validated` | Reference validation cannot be confused with pricing validation. |
| Resolver accepted levels exclude Candidate C and diagnostic clusters | Existing resolver/demo path remains unchanged. |
| Zone-promotion helper returns true only for `statistically_validated` | Prevents “promising” or “provisional” zones from being treated as canonical. |
| ZIP fields remain strings after normalization/loading | Preserve leading zeros. |

## 7. Prioritized Implementation Plan

1. Keep current resolver behavior unchanged and expose taxonomy metadata in the
   payload.
2. Add taxonomy enums and tests for provider/listing, crosswalk, candidate-zone,
   and resolver misuse guardrails.
3. Add optional metadata columns to templates and schemas for geography role,
   precision, source, pricing role, and validation status.
4. Add job-scope fields to transaction ingestion templates, initially optional.
5. Expand category refinement around broad groups using only pre-cost fields.
6. Define explicit statistical evidence gates for promoting zones:
   minimum support by service category, holdout improvement over service-category
   baseline, stability across splits, positive uncertainty interval, and review
   of multi-county/reference warnings.
7. Only after gates pass, create a separate validated-zone reference table. Do
   not mutate Candidate C or diagnostic clusters into canonical inputs.

## 8. Demo-Safe Stakeholder Explanation

The model now separates six geography concepts that used to be easy to confuse:
where the job happened, official ZIP/county/CBSA reference geography, where a
provider is listed, provisional candidate zones, statistically validated pricing
zones, and the fallback geography used by the resolver.

The demo remains conservative. It can say which geographic level was used, where
that geography came from, how much support it had, the credibility label, and the
main limitation. Provider geography remains diagnostic-only. Candidate C and
diagnostic clusters remain research tools, not canonical resolver inputs. A ZIP
crosswalk can validate that a ZIP belongs to a county or CBSA, but it does not
prove that the county or CBSA is a valid pricing zone.

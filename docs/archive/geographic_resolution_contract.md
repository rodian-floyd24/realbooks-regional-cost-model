# Geographic Resolution Contract

The pricing resolver keeps the existing MVP price-selection behavior when no
zone-validation results are supplied, while returning richer geography metadata.
When category-specific zone-validation results are supplied, zone fallback is
gated by validation status.

## Existing Compatibility Fields

Existing resolver fields remain present, including:

- `input_zip`
- `normalized_zip`
- `service_category`
- `selected_geo_level`
- `selected_geo_id`
- `assignment_method`
- `support_count`
- `baseline_estimate`
- `local_estimate`
- `final_estimate`
- `credibility_weight`
- `confidence`
- `warnings`
- `fallback_trace`

## Added Geography Metadata

The resolver also returns:

- `latitude`
- `longitude`
- `city`
- `county`
- `state`
- `cbsa_code`
- `cbsa_name`
- `candidate_pricing_zone`
- `geographic_level_used`
- `geographic_source`
- `geo_entity_type`
- `geo_precision`
- `geo_evidence_source`
- `geo_pricing_role`
- `geo_validation_status`
- `nearest_known_zip`
- `nearest_known_transaction_distance_miles`
- `credibility_score`
- `credibility_label`
- `warning_or_limitation`
- `geography_metadata`
- `zone_validation_status`
- `zone_pricing_role`
- `zone_support_count`
- `zone_service_support_count`
- `zone_promotion_eligible`
- `zone_promotion_blockers`
- `zone_warning_or_limitation`

## Fallback Order

The current resolver behavior remains when no zone-validation table is supplied:

1. ZIP
2. nearest credible ZIP
3. candidate zone if present in reference data
4. county
5. CBSA
6. state
7. service-category baseline

With supplied validation results, zone fallback is allowed only for:

- `canonical_validated`
- `provisionally_validated`, when explicitly enabled

`experimental`, `under_review`, `insufficient_support`, `rejected`, and `retired`
zones are diagnostic-only and skipped as pricing fallback. This preserves MVP
compatibility while enabling future promoted-zone behavior.

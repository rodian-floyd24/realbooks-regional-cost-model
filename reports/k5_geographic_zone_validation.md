# K5 Geographic Zone Validation

## Executive Summary

This report validates current provisional RealBooks/K5 regional zones against documented ZIP/county/CBSA geography and observed K5 transaction support. It does not finalize pricing zones.

## Data Sources Used

The workflow uses a documented K5 ZIP subset structured like HUD-USPS ZIP-county/CBSA crosswalk data. Full HUD-USPS and Census TIGER/Line files should replace or augment this subset for broader coverage. ZCTAs are approximate ZIP representations and should not be treated as official USPS delivery boundaries.

## K5 ZIP Validation Summary

|   zip_code |   transaction_count | current_region_zone_id         | current_region_zone_name                          | current_geo_assignment_method   | observed_county_values   | observed_city_values   | authoritative_county_values   | authoritative_cbsa_values   | county_match_status   | city_match_status     | is_multi_county_zip   | support_class   | validation_status      | validation_notes                                                     |
|-----------:|--------------------:|:-------------------------------|:--------------------------------------------------|:--------------------------------|:-------------------------|:-----------------------|:------------------------------|:----------------------------|:----------------------|:----------------------|:----------------------|:----------------|:-----------------------|:---------------------------------------------------------------------|
|      33952 |                   3 | FL_GENERAL                     | Florida General                                   | state_fallback                  | Charlotte                | Port Charlotte         | Charlotte                     | 39460                       | matches_authoritative | matches_authoritative | False                 | low support     | validated_exact        | Observed county aligns with documented crosswalk.                    |
|      34223 |                  37 | SRQ_NORTH_PORT_ENGLEWOOD_SOUTH | North Port / Englewood / Southern Sarasota County | zip_exact                       | Sarasota                 | Englewood              | Sarasota                      | 35840                       | matches_authoritative | matches_authoritative | False                 | high support    | validated_exact        | Observed county aligns with documented crosswalk.                    |
|      34224 |                  32 | SRQ_NORTH_PORT_ENGLEWOOD_SOUTH | North Port / Englewood / Southern Sarasota County | zip_exact                       | Sarasota                 | Englewood              | Charlotte;Sarasota            | 35840;39460                 | matches_authoritative | matches_authoritative | True                  | high support    | validated_with_warning | ZIP has multiple county mappings; primary county should be reviewed. |
|      34232 |                  66 | SRQ_CENTRAL_LWR_ADJACENT       | Central Sarasota / Lakewood Ranch-adjacent        | zip_exact                       | Sarasota                 | Sarasota               | Sarasota                      | 35840                       | matches_authoritative | matches_authoritative | False                 | high support    | validated_exact        | Observed county aligns with documented crosswalk.                    |
|      34243 |                 218 | SRQ_CENTRAL_LWR_ADJACENT       | Central Sarasota / Lakewood Ranch-adjacent        | zip_exact                       | Sarasota                 | Sarasota               | Manatee;Sarasota              | 35840                       | matches_authoritative | matches_authoritative | True                  | high support    | validated_with_warning | ZIP has multiple county mappings; primary county should be reviewed. |
|      34275 |                 185 | SRQ_VENICE_OSPREY_NOKOMIS      | Venice / Osprey / Nokomis                         | zip_exact                       | Sarasota                 | Nokomis                | Sarasota                      | 35840                       | matches_authoritative | matches_authoritative | False                 | high support    | validated_exact        | Observed county aligns with documented crosswalk.                    |
|      34293 |                 628 | SRQ_VENICE_OSPREY_NOKOMIS      | Venice / Osprey / Nokomis                         | zip_exact                       | Sarasota                 | Venice                 | Sarasota                      | 35840                       | matches_authoritative | matches_authoritative | False                 | high support    | validated_exact        | Observed county aligns with documented crosswalk.                    |

## Current Provisional Zone Validation

| region_zone_id                 |   transaction_count | counties_represented   | cbsas_represented   | support_class   | issue_flags                                                                                   | geographic_validation_status   |
|:-------------------------------|--------------------:|:-----------------------|:--------------------|:----------------|:----------------------------------------------------------------------------------------------|:-------------------------------|
| FL_GENERAL                     |                   3 | Charlotte              | 39460               | low support     | zone_has_fewer_than_25_observations;contains_state_fallback_assignment;category_mix_imbalance | needs_review                   |
| SRQ_CENTRAL_LWR_ADJACENT       |                 284 | Sarasota               | 35840               | high support    | high_internal_cost_dispersion                                                                 | needs_review                   |
| SRQ_NORTH_PORT_ENGLEWOOD_SOUTH |                  69 | Sarasota               | 35840;39460         | high support    | zone_spans_multiple_cbsas;high_internal_cost_dispersion                                       | needs_review                   |
| SRQ_VENICE_OSPREY_NOKOMIS      |                 813 | Sarasota               | 35840               | high support    | high_internal_cost_dispersion                                                                 | needs_review                   |

## Geographic Grouping Performance Comparison

| model                      |     mae |
|:---------------------------|--------:|
| service_category_median    | 440.827 |
| service_cbsa_median        | 440.836 |
| service_county_median      | 440.836 |
| service_region_zone_median | 454.364 |
| service_zip_median         | 458.622 |

If geography does not improve grouped validation compared with service category alone, geography should remain an auditable fallback feature rather than a claimed accuracy improvement.

## Zone-Level Recommendations

| region_zone_id                 |   transaction_count | support_class   | geographic_validation_status   | statistical_validation_status   | recommendation         | rationale                                                                            |
|:-------------------------------|--------------------:|:----------------|:-------------------------------|:--------------------------------|:-----------------------|:-------------------------------------------------------------------------------------|
| FL_GENERAL                     |                   3 | low support     | needs_review                   | does_not_improve_grouped_mae    | manual_review_required | Zone includes state-fallback assignments and should not be treated as validated.     |
| SRQ_CENTRAL_LWR_ADJACENT       |                 284 | high support    | needs_review                   | does_not_improve_grouped_mae    | merge_with_neighbor    | Region geography has not improved grouped validation versus service-category median. |
| SRQ_NORTH_PORT_ENGLEWOOD_SOUTH |                  69 | high support    | needs_review                   | does_not_improve_grouped_mae    | split_required         | Zone spans multiple administrative geographies without enough validation.            |
| SRQ_VENICE_OSPREY_NOKOMIS      |                 813 | high support    | needs_review                   | does_not_improve_grouped_mae    | merge_with_neighbor    | Region geography has not improved grouped validation versus service-category median. |

## Limitations

This geographic validation is exploratory and does not finalize pricing zones. Census/HUD geography can validate administrative consistency, but cost-zone validity also requires observed transaction support, out-of-sample prediction performance, and human review. ZCTAs are approximate ZIP representations and should not be treated as official USPS delivery boundaries.

## Next Data Needed

- Full HUD-USPS ZIP-county/CBSA crosswalk files with vintage metadata.
- Census TIGER/Line county, place, CBSA, and ZCTA references for spatial review.
- Property coordinates or validated addresses for parcel-level checks.
- More K5/RealBooks transactions across zones and categories.
- Continued grouped validation before claiming final cost zones.

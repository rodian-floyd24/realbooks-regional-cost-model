# Resampling unit audit

Status: `DIAGNOSTIC_APPROVED`

The governed population has **1,202 billing rows but only
28 complete property clusters**. Repeated
events within a property share acquisition, renovation, vendor, and time
context; 1,202 rows are therefore not 1,202 independent draws. Complete
property is the primary inference unit.

| unit                   | role                |   available_rows |   coverage |   unique_groups |   largest_group_row_share | interpretation                   |
|:-----------------------|:--------------------|-----------------:|-----------:|----------------:|--------------------------:|:---------------------------------|
| property_id            | primary             |             1202 |     1      |              28 |                    0.183  | complete_property_cluster        |
| property_source_cohort | secondary           |             1202 |     1      |              34 |                    0.1814 | property_plus_source_sensitivity |
| property_time_block    | secondary           |             1202 |     1      |              96 |                    0.1364 | property_plus_time_sensitivity   |
| vendor_id              | diagnostic_only     |             1202 |     1      |             105 |                    0.208  | cross_property_vendor_dependence |
| project_id             | blocked             |                0 |     0      |               0 |                  nan      | identity_missing                 |
| source_type            | diagnostic_only     |             1202 |     1      |               2 |                    0.9725 | source_cohort                    |
| canonical_event_date   | diagnostic_only     |             1202 |     1      |             272 |                    0.0183 | time                             |
| service_category       | stratification_only |             1202 |     1      |              17 |                    0.4434 | controlled_scope                 |
| sub_category           | stratification_only |             1138 |     0.9468 |              30 |                    0.3977 | controlled_scope                 |
| zip_code               | diagnostic_only     |             1202 |     1      |               7 |                    0.5266 | seven_observed_zips              |
| metro_area             | diagnostic_only     |             1202 |     1      |               4 |                    0.97   | labels_need_normalization        |
| individual_row         | rejected            |             1202 |     1      |            1202 |                    0.0008 | REJECTED_INVALID_RESAMPLING_UNIT |

Hierarchy:

1. Complete property — primary jackknife/bootstrap/CV grouping.
2. Property-source and property-time blocks — secondary sensitivities.
3. Vendor — dependence diagnostic only, because vendors cross properties.
4. Project episode — blocked because project identity is entirely missing.
5. ZIP/source/time/category — holdout or stratification diagnostics, not
   substitutes for independent properties.

Ordinary row jackknife/bootstrap is
`REJECTED_INVALID_RESAMPLING_UNIT`.

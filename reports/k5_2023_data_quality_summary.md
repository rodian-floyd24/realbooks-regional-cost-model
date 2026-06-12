# K5 2023 Historical Transactions Data Quality Summary

This report summarizes cleaned internal labeled transaction data for the RealBooks MVP.

## Source Lineage and Row Count Reconciliation

The older `reports/data_audit.md` audit describes `aaron_transactions_original.csv`, a broader raw/pre-curation file with 1,400 rows. That audit found 25 missing amounts, 266 missing ZIPs, and 306 missing cities. The K5 historical transaction workbook prepared by this command is a curated workbook with 1,169 records on the `historical_transactions` sheet.

This ingestion command does not transform the 1,400-row Aaron CSV into the 1,169-row K5 workbook, and it does not silently drop rows from the workbook it receives. The row-count difference reflects upstream workbook curation and schema normalization before this ingestion layer. This report's row count should therefore be interpreted as the number of records present in the final K5 workbook input, not as a filtered count from the original Aaron CSV audit.

## Dataset Overview

- Total rows: 1169
- Total amount: 700806.17
- Amount min / median / mean / max: 0.85 / 138.06 / 599.4920188195038 / 15000.0
- Date range: 2023-01-03 to 2023-12-31
- Duplicate observation ID rows: 0
- Invalid or unmapped ZIP rows: 0
- Sparse threshold k: 25

## Geographic Assignment Methods

- zip_exact: 1166
- state_fallback: 3

## Highest-Volume Categories

- repairs_maintenance: 533
- landscaping: 182
- utilities: 172
- contractor_labor: 165
- pest_control: 27
- furnishings: 22
- hvac: 13
- plumbing: 12
- pool_service: 9
- debris_removal: 9

## Missing Values

- observation_id: 0
- amount: 0
- service_category: 0
- sub_category: 31
- state: 0
- county: 0
- zip_code: 0
- transaction_date: 0
- project_id: 1169
- property_id: 0
- vendor_id: 0
- source_type: 0
- cost_unit: 0
- property_type: 0
- metro_area: 0
- city: 0
- notes: 0
- notes_present: 0
- region_zone_id: 0
- region_zone_name: 0
- geo_assignment_method: 0
- service_category_zip_count: 0
- is_sparse_service_category_zip: 0

## Sparse Service Category / ZIP Combinations

- electrical / 34243: 1
- hvac / 34224: 1
- inspections / 34232: 1
- pest_control / 33952: 1
- pest_control / 34224: 1
- pest_control / 34275: 1
- plumbing / 34224: 1
- contractor_labor / 34223: 2
- fees_permits / 34232: 2
- fees_permits / 34293: 2
- fencing / 34243: 2
- hvac / 33952: 2
- pest_control / 34223: 2
- pest_control / 34232: 2
- plumbing / 34275: 2
- utilities / 34232: 2
- debris_removal / 34293: 3
- inspections / 34224: 3
- inspections / 34293: 3
- landscaping / 34243: 3
- sealing / 34293: 3
- contractor_labor / 34224: 4
- electrical / 34293: 4
- septic / 34293: 4
- debris_removal / 34243: 6
- contractor_labor / 34232: 7
- utilities / 34223: 7
- plumbing / 34293: 9
- pool_service / 34275: 9
- hvac / 34293: 10
- utilities / 34224: 10
- landscaping / 34223: 12
- landscaping / 34224: 12
- landscaping / 34275: 12
- utilities / 34243: 12
- repairs_maintenance / 34223: 14
- pest_control / 34293: 20
- furnishings / 34275: 22

## MVP Limitations

- Does not train a production machine-learning model.
- Does not infer causal cost drivers.
- Uses heuristic ZIP and zone inheritance.
- Treats external benchmarks as priors, not truth.
- Uses k = 25 as an engineering prior, not a learned actuarial credibility parameter.
- Does not yet provide confidence intervals or prediction bands.
- Does not claim provisional Sarasota or other regional zones are final.
- Should not be treated as a customer-facing pricing engine without validation and human review.

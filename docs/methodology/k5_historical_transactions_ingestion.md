# K5 Historical Transactions Ingestion

## Purpose

`K5_Investments_2023_historical_transactions.xlsx` is the first labeled internal transaction dataset for the RealBooks regional rehab-cost MVP. The ingestion step prepares the workbook for prototype regional cost estimation by loading, validating, normalizing, assigning provisional geographic zones, and writing reviewable cleaned outputs.

This step does not train a production machine-learning model.

## Source Lineage and Row Count Reconciliation

The repository also contains an older audit report, `reports/data_audit.md`, for `data/raw/aaron_transactions_original.csv`. That audit describes a broader raw/pre-curation file with 1,400 rows, including 25 missing amounts, 266 missing ZIPs, and 306 missing cities.

The K5 ingestion pipeline documented here starts from `K5_Investments_2023_historical_transactions.xlsx`, not directly from `aaron_transactions_original.csv`. The workbook's `historical_transactions` sheet contains 1,169 curated records that have already been moved into the MVP workbook schema.

The difference between 1,400 raw audited rows and 1,169 cleaned K5 rows should not be read as silent row dropping by this ingestion pipeline. The row-count change happened upstream during workbook curation and schema preparation. This pipeline validates and prepares every row it receives from the K5 workbook. If future work needs full reproducibility from the 1,400-row CSV to the 1,169-row workbook, that upstream curation should be captured as a separate, explicit lineage script or manual curation log.

## Expected Workbook Structure

The workbook is expected to contain:

- `historical_transactions`
- `data_dictionary`
- `instructions`

The ingestion command reads `historical_transactions` by default.

Required columns:

- `observation_id`
- `amount`
- `service_category`
- `state`
- `county`
- `zip_code`
- `transaction_date`

Nullable but preferred columns:

- `sub_category`
- `project_id`
- `property_id`
- `vendor_id`
- `source_type`
- `cost_unit`
- `property_type`
- `metro_area`
- `city`
- `notes`

## Validation Rules

- `observation_id` is required and must be unique.
- `amount` must be numeric, finite, and greater than or equal to zero.
- `service_category` is required.
- `state` must be a valid two-letter uppercase U.S. state abbreviation after normalization.
- `county` is required for the current MVP geographic fallback logic.
- `zip_code` must normalize to five digits.
- ZIP+4 values are reduced to the first five digits.
- Numeric ZIP values are converted to five-character strings.
- `transaction_date` must be parseable.
- `source_type`, when present, must be one of `seed`, `external_benchmark`, `live_transaction`, `receipt_ocr`, or `manual`.
- `cost_unit`, when present, must be one of `total_project`, `per_sqft`, `per_linear_ft`, `per_item`, or `hourly`.

Invalid rows are reported through validation errors. The pipeline does not silently drop rows.

## Cleaning Rules

- String fields are trimmed.
- `state` is uppercased.
- `service_category`, `sub_category`, `source_type`, `cost_unit`, and `property_type` are normalized to lowercase snake case.
- ZIP codes are normalized to five-character strings.
- Dates are normalized to Python date values and exported as ISO-style CSV dates.
- `amount` is exported as numeric.
- `notes` is reduced to a privacy redaction marker in cleaned outputs, with `notes_present` indicating whether source notes existed. Raw notes remain only in the raw workbook for audit review and are not used as modeling features.

## Geographic Inheritance Logic

The pipeline adds:

- `region_zone_id`
- `region_zone_name`
- `geo_assignment_method`

Fallback order:

1. Exact ZIP mapping using existing provisional Sarasota ZIP zones and static ZIP mappings.
2. City/county fallback when a trusted local mapping exists in the repository.
3. County fallback.
4. State fallback only where a repository mapping exists.
5. `UNKNOWN` when no safe fallback exists.

Current `geo_assignment_method` values include `zip_exact`, `city_county_fallback`, `county_fallback`, `state_fallback`, and `unknown`.

These zones are provisional MVP zones. They are reviewable geographic hypotheses, not final validated market boundaries.

## Quality Report

The Markdown report includes:

- Row count and total amount.
- Min, median, mean, and max amount.
- Date range.
- Duplicate observation ID count.
- Invalid or unmapped ZIP count.
- Counts by key categorical and geographic fields.
- Missing values by column.
- Geographic assignment method counts.
- Highest-volume categories.
- Sparse `service_category` and ZIP combinations.

Sparse combinations use `k = 25` as an engineering prior for MVP review. This is not a learned actuarial credibility parameter.

## Run Command

From the repository root:

```bash
python scripts/prepare_k5_historical_transactions.py \
  --input K5_Investments_2023_historical_transactions.xlsx \
  --output data/processed/k5_2023_historical_transactions_cleaned.csv \
  --report reports/k5_2023_data_quality_summary.md
```

If the package is installed in editable mode, the same command is also available as `python -m realbooks_cost_model.pipelines.prepare_k5_historical_transactions`. If the workbook is stored under `data/raw/`, pass that path instead.

## Outputs

Suggested outputs:

- `data/processed/k5_2023_historical_transactions_cleaned.csv`
- `reports/k5_2023_data_quality_summary.md`

Raw workbook files are not modified.

## MVP Limitations

- Does not train a production machine-learning model.
- Does not infer causal cost drivers.
- Uses heuristic ZIP and zone inheritance.
- Treats external benchmarks as priors, not truth.
- Uses `k = 25` as an engineering prior, not a learned actuarial credibility parameter.
- Does not yet provide confidence intervals or prediction bands.
- Does not claim provisional Sarasota or other regional zones are final.
- Should not be treated as a customer-facing pricing engine without validation and human review.

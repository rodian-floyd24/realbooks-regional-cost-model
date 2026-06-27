# Data Dictionary

This dictionary describes the transaction schema and how historical sources map
into it. The estimate-side contract (request/response) is in
[estimate_contract.md](estimate_contract.md).

## Unified schema (`CanonicalTransaction`)

`realbooks_cost_model.data.schema.CanonicalTransaction` is the single shape all
historical sources are normalized into via `normalize_transactions(df, source)`.
Required: `transaction_id`, `amount` (≥ 0), `category`. Optional: `subcategory`,
`state`, `county`, `zip_code`, `metro_area`, `property_id`, `project_id`,
`investor_id`, `vendor`, `transaction_date`, `quantity`, `unit`, `unit_cost`,
`property_type`, `source_type`, `source_name`, `credibility_score`,
`validation_status`.

### Source crosswalk (selected fields)

| canonical | k5_cleaned | modeling_dataset | expense_reports | canonical_dataset |
|---|---|---|---|---|
| `transaction_id` | `observation_id` | `record_id` | `transaction_id` | `canonical_transaction_id` |
| `amount` | `amount` | `observed_cost` | `amount` | `amount` |
| `category` | `service_category` | `item_category` | `category` | `service_category` |
| `subcategory` | `sub_category` | `item_subcategory` | `subcategory` | `sub_category` |
| `vendor` | `vendor_id` | — | `vendor` | `vendor_id` |
| `transaction_date` | `transaction_date` | `project_date` | `transaction_date` | `transaction_date` |
| `unit` | `cost_unit` | `unit_type` | — | — |

The full mapping is `COLUMN_CROSSWALK` in `data/schema.py`.

## Legacy training fields (`RehabTransaction`)

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `transaction_id` | Yes | string | Unique source transaction identifier. |
| `amount` | Yes | number | Initial modeling target. Must be non-negative for the first prototype. |
| `category` | Yes | string | Primary expense category, normalized to lowercase during cleaning. |
| `state` | Yes | string | Two-letter state code when available. Used in `region_id`. |
| `property_id` | No | string | RealBooks property identifier. |
| `investor_id` | No | string | Investor or account identifier. Reserved for future personalization. |
| `project_id` | No | string | Rehab or project identifier when available. |
| `county` | No | string | County name used for fallback region assignment. |
| `zip_code` | No | string | Preferred static region level when available. Keep as string to preserve leading zeroes. |
| `metro_area` | No | string | Metro or market name used when ZIP and county are missing. |
| `subcategory` | No | string | More specific expense category, normalized to lowercase during cleaning. |
| `vendor` | No | string | Vendor or contractor name. Useful later only if clean enough. |
| `transaction_date` | No | string/date | Transaction date. Keep parsing rules explicit once real data is available. |
| `property_type` | No | string | Property class such as single family, condo, multifamily, etc. |

## Derived Fields

| Field | Source | Notes |
| --- | --- | --- |
| `region_id` | `state`, `zip_code`, `county`, `metro_area` | Static identifier such as `FL_ZIP_34205`, `FL_COUNTY_manatee`, `FL_MSA_tampa_st_petersburg_clearwater`, or `FL_STATE`. |

## Cleaning Rules

- Drop rows with missing `amount`.
- Drop rows where `amount < 0`.
- Trim whitespace from category-like and location text fields.
- Lowercase `category` and `subcategory`.
- Preserve ZIP codes as strings.

## Known Gaps

- No real schema sample has been inspected yet.
- No category taxonomy has been approved.
- Date parsing and currency normalization are not yet defined.
- Outlier handling is intentionally deferred until real distributions are available.

# Data Dictionary

This dictionary describes the provisional schema for the prototype. It should be revised after inspecting real RealBooks transaction exports.

## Canonical Transaction Fields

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

## Optional Job-Scope Fields (additive, 2026-06)

Optional fields for future accuracy; never required for existing rows and never
read by the canonical resolver or demo. Controlled vocabularies are enforced by
`CanonicalTransaction` when the field is present. See `docs/methodology/job_scope_fields.md`
and `docs/methodology/service_taxonomy.md`.

| Field | Controlled values |
| --- | --- |
| `service_subcategory` | controlled taxonomy labels (see `docs/methodology/service_taxonomy.md`) |
| `scope_unit` | each, sqft, linear_ft, hour, room, unit, job, day |
| `scope_quantity` | numeric, >= 0 |
| `job_complexity` | low, medium, high, unknown |
| `finish_level` | basic, standard, premium, unknown |
| `urgency` | routine, urgent, emergency, unknown |
| `repair_or_replace` | repair, replace, install, unknown |
| `interior_or_exterior` | interior, exterior, both, unknown |
| `occupied_status` | occupied, vacant, unknown |
| `labor_hours`, `material_cost`, `labor_cost` | numeric, >= 0 |
| `property_type`, `room_or_system` | free label, normalized lowercase |

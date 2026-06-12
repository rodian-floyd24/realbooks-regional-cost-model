# Job-Scope Feature Dictionary

_Auditable MVP · directional estimates · derived controlled labels only. No raw
transaction text, vendor/customer/property identifiers, or addresses are used or
exported._

This dictionary defines candidate job-scope features for future, more granular
validation. **Key finding for K5 2023:** the only usable structuring signal is
`sub_category`; `cost_unit`, `property_type`, and `source_type` are constant,
`project_id` is entirely null, and `notes` is fully redacted — so genuine
job-scope variables are a **data-collection priority**, not yet available.

| feature | source | allowed_values | missingness_or_unknown | privacy_risk | modeling_status |
| --- | --- | --- | --- | --- | --- |
| refined_service_category | service_category + sub_category | controlled labels | n/a | low | candidate baseline (predictive) |
| labor_vs_materials | sub_category | labor / materials / unknown | 24.7% | low | candidate feature (predictive) |
| trade_type | sub_category | roofing/electrical/hvac/plumbing/painting/landscaping/flooring/kitchen_bath/general/materials/unknown | 27.8% | low | candidate feature (predictive) |
| interior_or_exterior | sub_category | interior / exterior / unknown | 82.0% | low | diagnostic only (mostly unknown) |
| recurring_or_one_time | service_category/sub_category | recurring / unknown | 69.7% | low | diagnostic only |
| emergency_or_standard | (none available) | unknown | 100.0% | low | not modeled (no signal in K5 2023) |
| amount_severity_bucket | amount (target-derived) | minor/standard/major/severe/unknown | 0.0% | low | DIAGNOSTIC ONLY — leakage risk, never predictive |
| job_scope_bucket | amount (target-derived) | minor/standard/major/severe/unknown | 0.0% | low | DIAGNOSTIC ONLY — leakage risk, never predictive |
| has_subcategory | sub_category | true / false | 0.0% | low | candidate feature |
| property_type | property_type | single_family (constant in K5 2023) | 0.0% | low | excluded — zero variance |
| cost_unit | cost_unit | total_project (constant in K5 2023) | 0.0% | low | excluded — zero variance |
| project_id | project_id | (all null in K5 2023) | 100.0% | medium (identifier) | excluded — unavailable + identifier |
| notes | notes | [REDACTED_FOR_PRIVACY] (constant) | n/a | high (raw text) | excluded — redacted, never analyzed/exported |

## Categories of fields

- **Safe structured fields (predictive):** `refined_service_category`, `labor_vs_materials`, `trade_type`, `has_subcategory`.
- **Diagnostic-only (never predictive — target leakage):** `amount_severity_bucket`, `job_scope_bucket`.
- **Not safe to export:** `notes` (redacted raw text), `vendor_id`, `property_id`, `observation_id` — excluded from all reports.
- **Excluded from modeling:** constant fields (`cost_unit`, `property_type`, `source_type`) and unavailable fields (`project_id`).

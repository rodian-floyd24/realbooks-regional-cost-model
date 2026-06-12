# Service Taxonomy Inventory

_Auditable MVP · aggregate counts only · existing categories are never deleted; refinement is an additive layer._

## Current service categories

| service_category | n | median_cost | iqr | cv | high_dispersion | split_first |
| --- | --- | --- | --- | --- | --- | --- |
| repairs_maintenance | 533 | 102.44 | 319.83 | 2.27 | True | True |
| landscaping | 182 | 120.00 | 30.00 | 2.93 | True | True |
| utilities | 172 | 114.23 | 108.00 | 0.73 | False | False |
| contractor_labor | 165 | 1,425.00 | 1,623.60 | 1.17 | True | True |
| pest_control | 27 | 315.65 | 0.00 | 0.37 | False | False |
| furnishings | 22 | 1,026.65 | 1,190.58 | 0.95 | False | False |
| hvac | 13 | 290.00 | 75.00 | 2.10 | True | False |
| plumbing | 12 | 544.50 | 666.16 | 0.81 | False | False |
| debris_removal | 9 | 293.25 | 324.00 | 0.66 | False | False |
| pool_service | 9 | 110.00 | 0.00 | 0.00 | False | False |
| inspections | 7 | 395.00 | 172.75 | 0.42 | False | False |
| electrical | 5 | 847.85 | 577.90 | 0.98 | False | False |
| septic | 4 | 3,150.00 | 2,237.50 | 0.70 | False | False |
| fees_permits | 4 | 27.75 | 95.25 | 1.57 | True | False |
| sealing | 3 | 2,700.00 | 500.00 | 0.18 | False | False |
| fencing | 2 | 310.68 | 214.32 | 0.98 | False | False |

- High-dispersion categories (CV >= 1.0): repairs_maintenance, landscaping, contractor_labor, hvac, fees_permits.
- **Split first** (high dispersion AND n >= 100): repairs_maintenance, landscaping, contractor_labor.

## Controlled subcategory vocabulary (additive layer)

- **repairs_maintenance**: plumbing_repair, electrical_repair, drywall_repair, hvac_repair, roof_repair, flooring_repair, appliance_repair, general_handyman, turnover_repair, other_repair
- **contractor_labor**: painting_labor, flooring_labor, tile_labor, carpentry_labor, demolition_labor, concrete_labor, landscaping_labor, cleanout_labor, general_labor, other_contractor_labor

## Keyword-proposal coverage (supported parents only)

Proposals are deterministic keyword suggestions for **manual review**, not a
trained classifier. `unassigned` is the honest default when no rule matches.

| parent_category | confidence | n | share_pct |
| --- | --- | --- | --- |
| contractor_labor | unassigned | 126 | 76.40 |
| contractor_labor | manual_rule_medium | 36 | 21.80 |
| contractor_labor | manual_rule_low | 3 | 1.80 |
| repairs_maintenance | unassigned | 515 | 96.60 |
| repairs_maintenance | manual_rule_medium | 18 | 3.40 |

## Proposed labels (where a rule matched)

| parent_category | proposed_subcategory | confidence | n |
| --- | --- | --- | --- |
| contractor_labor | general_labor | manual_rule_medium | 30 |
| contractor_labor | painting_labor | manual_rule_low | 3 |
| contractor_labor | carpentry_labor | manual_rule_medium | 2 |
| contractor_labor | landscaping_labor | manual_rule_medium | 2 |
| contractor_labor | painting_labor | manual_rule_medium | 2 |
| repairs_maintenance | flooring_repair | manual_rule_medium | 18 |

## Notes

- The dominant `repairs_maintenance` sub-bucket in K5 2023 is `general_materials`
  (big-box store purchases) which carries no job-scope text, so most of those rows
  stay `unassigned` until job-scope fields are collected at entry time.
- `contractor_labor/general_contractor` invoices are genuinely multi-trade; they
  should be split by collected scope fields, not guessed from vendor names.

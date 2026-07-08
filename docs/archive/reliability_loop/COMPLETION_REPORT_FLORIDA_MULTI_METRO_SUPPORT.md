# Completion Report: Florida Multi-Metro Support Scaffold

Branch: `feat/florida-multi-metro-support`

Date: 2026-07-01

## Completed

- Added governed schemas for Florida multi-metro external sources.
- Added a six-source registry covering Orlando permits, Census BPS, FDOR
  parcels, BLS OEWS, BLS PPI, and FHFA HPI.
- Marked every source as not training-observation eligible.
- Added fixture-first adapters for all six source families.
- Added a guarded optional live sample helper for Orlando open-data permits.
- Added a support-report builder with an explicit minimum-support gate.
- Added documentation and a committed Markdown support report.
- Added deterministic tests for schemas, registry guardrails, adapters, and the
  support gate.

## Current State

The branch is infrastructure and governance complete, not data-support complete.
No source currently meets the minimum Florida multi-metro support gate from
committed fixtures. This is expected because raw/live data and derived private
data are not committed.

Permit valuations remain benchmark observations only. Census, parcel, labor,
material, and HPI records remain context/index records only.

## Deferred

- No full live source downloads were committed.
- Census BPS, FDOR parcels, BLS OEWS, BLS PPI, and FHFA HPI remain fixture-only
  fetch targets pending source-specific collection review.
- Orlando permits have only a guarded optional live sample helper.
- Additional municipal permit source adapters are needed before real
  multi-metro permit support can be claimed.
- Rehab taxonomy controls must be enforced during the next collection branch so
  external permit scopes, receipts, and benchmark rows do not explode into an
  unbounded item vocabulary. Raw labels should be preserved as audit fields, but
  model/report targets must roll up to the controlled category hierarchy unless
  a subcategory or item label clears explicit support and whitelist gates.

## Taxonomy Controls To Iron Out

The next branch should keep a finite rollup surface:

- Preserve source/vendor text as `item_label` or raw description.
- Map every row to `system_group -> controlled_category -> controlled_subcategory`.
- Use `controlled_category` as the default model-safe target.
- Use `controlled_subcategory` only when support is sufficient and the parent is
  unambiguous.
- Do not use raw item labels as model targets unless they are explicitly
  whitelisted and have enough repeated support.
- Route unknown, bundled, one-off, or ambiguous labels to `other_review` or
  manual review rather than creating a new category.

Current controlled rollup categories:

| System group | Controlled categories |
| --- | --- |
| Structure / exterior envelope | `roofing`, `siding_exterior`, `windows_doors`, `foundation_structural`, `framing_carpentry`, `gutters_drainage` |
| Interior finishes | `drywall_plaster`, `painting`, `flooring`, `trim_doors_finish_carpentry`, `cabinets_countertops`, `stairs_railings` |
| Kitchen / bath / rooms | `kitchen`, `bathroom`, `bedroom_living_area`, `laundry_utility_room`, `basement_attic_conversion` |
| Mechanical, electrical, plumbing | `plumbing`, `electrical`, `hvac`, `water_heater`, `septic_sewer`, `appliances_fixtures` |
| Site / exterior improvements | `landscaping_grading`, `driveway_concrete_pavers`, `fencing_deck_patio`, `pool_spa`, `outdoor_living`, `garage_carport` |
| Labor / services / equipment | `general_contractor_labor`, `trade_labor`, `handyman_repairs`, `demolition_disposal`, `equipment_rental`, `permits_inspection` |
| Materials / supplies | `building_materials`, `finish_materials`, `hardware_fasteners`, `tools_consumables` |
| Cleaning / turnover / maintenance | `cleaning_turnover`, `pest_control`, `maintenance_repair`, `safety_security`, `smart_home_low_voltage` |
| Soft costs / excluded review | `design_engineering`, `insurance_warranty`, `office_admin_non_rehab`, `meals_travel_non_rehab`, `other_review` |

## Validation

Validation completed before branch completion:

```bash
pytest -q tests/test_florida_multi_metro_*.py
# 21 passed

pytest -q
# 1043 passed, 8 skipped, 68 warnings

python -m compileall src tests scripts
# passed

python scripts/check_artifact_governance.py
# Artifact governance check passed.
```

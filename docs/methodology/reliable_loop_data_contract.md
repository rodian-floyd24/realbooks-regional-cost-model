# Reliable Loop Data Contract

Audience: Olga / reviewer sign-off for the reliability loop.

## Boundary Split

- Pydantic owns record-level schemas and provenance enums.
- Pandera owns the canonical modeling-frame contract in
  `realbooks_cost_model.data.modeling_contract.modeling_frame_schema`.
- Pytest owns cross-frame and split-level invariants such as group disjointness,
  per-cell mass, and informativeness regression checks.

## Canonical Modeling Frame

The canonical observed-cost frame is
`data/processed/k5_canonical_transactions.csv`, materialized for the v2 loop as
`outputs/canonical_expenses/transactions.csv`.

Required modeling fields:

- `amount`: positive realized cost target.
- `service_category`: scope tier.
- `property_id`: asset/project proxy.
- `vendor_id`: vendor grouping key.
- `canonical_event_date`: economic date.
- `source_type`: RealBooks/internal only.
- `zip_code`, `county`, `geo_assignment_method`: asset-derived geography checks.

Derived contract fields:

- `job_size`: non-cost line-count proxy by asset.
- `date_quality_flag`: `ok`, `batch_sentinel`, or `missing`.
- `unresolved_provenance`: true when no asset link exists.
- `unresolved_geography`: true when geography is missing or state-fallback only.

## REVIEW Flags

- `project_id` is empty in the current K5 export; `property_id` is the held-out
  asset/project proxy until real project IDs exist.
- `job_size` uses line-count tertiles because square footage/GFA is absent.
- `material_cost_index` is sourced but not load-bearing on this book. It is a
  national temporal seed with only one informative scope cell.

## Informativeness Rule

Sourced and wired does not mean informative. Built index features are classified
as:

- `LOAD_BEARING`: clears the within-scope variance floor in at least three scope
  cells.
- `NON_LOAD_BEARING`: fails that bar and may not support a mechanism claim.

The current measured statuses are:

- `labor_cost_index`: `LOAD_BEARING`, but thin.
- `demand_pressure_index`: `LOAD_BEARING`.
- `material_cost_index`: `NON_LOAD_BEARING`.


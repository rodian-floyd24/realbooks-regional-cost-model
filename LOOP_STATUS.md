# Reliable Cost-Estimation Loop Status

Date: 2026-07-01
Branch: reliability-loop/2026-07-01-v2
Base HEAD: d5b670c

| Stage | Status | Deciding Evidence | Open Flags |
|---|---|---|---|
| 0 - Grounding + data-trust contract | GREEN | Prompt inventory materialized from existing local ignored data. Canonical inventory: 1,202 transactions, 88 receipt rows, 88 reconciliation rows, 714 benchmark rows, 239 national priors, 50 state multiplier priors. Stage-0 mass: 1,202 validated rows; 3 unresolved geography rows; 0 sentinel dates. Contract/provenance tests: 59 passed. | Generated inventory CSVs are local ignored artifacts. Cost To Renovate ZIP Cartesian expansion is explicitly forbidden as evidence in `data/reference/README.md`. |
| 1 - Canonical leakage-safe modeling frame | GREEN | Prompt transactions frame validates: 1,202 positive-cost rows, 0 exclusions, 3 unresolved geography flags, 0 sentinel dates. `log_realized_cost`, `scope_tier`, `economic_date`, and `time_block` are present for all rows. Property/vendor/time grouping keys are populated; `project_id` is empty and held out as a data limitation. Stage-1 tests: 27 passed. Baseline report: property MAE 431.8752, vendor MAE 469.2791, time MAE 498.3175; MASE reported; MAPE removed. | Project-held-out remains unavailable until project IDs exist. Receipt rows are expense line/category grain; 77 are candidate ground truth after reconciliation and 11 are withheld. |

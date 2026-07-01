# Reliable Cost-Estimation Loop Stage 1 Report

## STAGE 1 - Canonical leakage-safe modeling frame - GREEN

Plan: Use the generated prompt inventory as the Stage 1 source surface, but avoid double-counting raw expense report rows. The canonical modeling frame is `outputs/canonical_expenses/transactions.csv`, which already incorporates promoted expense-derived rows; `receipt_lines.csv` and `reconciliation_report.csv` are used to audit which expense rows are candidate truth versus withheld.

What changed:

- Updated `scripts/build_reliable_loop_inventory.py` to add `log_realized_cost` to the canonical transaction frame.
- Updated `scripts/build_reliable_loop_inventory.py` so receipt-line `training_role` is resolved from `reconciliation_report.csv`, not the raw expense export's broad eligibility flag.
- Updated `src/realbooks_cost_model/evaluation/stage1_baseline.py` to report `mase_cost` and remove the older deprecated MAPE secondary metric.
- Updated `tests/test_stage1_baseline.py` to require MASE and assert MAPE is absent from metrics, warnings, and generated report output.

Acceptance results:

- Modeling frame passes the Pandera contract - PASS. `outputs/canonical_expenses/transactions.csv` validates through `realbooks_cost_model.data.modeling_contract.validate_modeling_frame`: 1,202 kept rows, 0 cost exclusions, 3 unresolved geography flags, 0 batch-sentinel dates.
- Positive cost, non-null canonical fields, taxonomy membership, uniqueness - PASS. All 1,202 rows have positive `realized_cost`, unique `canonical_transaction_id`, non-null `scope_tier`, non-null `economic_date`, and non-null `log_realized_cost`.
- Estimate-time audit - PASS. Load-bearing features are service/scope category, property/vendor IDs, ZIP/county/metro, canonical economic date/time block, and non-cost `job_size`; all are present before prediction. Actual cost fields (`amount`, `realized_cost`, `log_realized_cost`) are target fields, not features.
- Timestamp-spike detector - PASS. 0 rows flagged as batch-sentinel dates.
- ZIP-Cartesian test - PASS. The modeling frame has 1,202 genuine canonical transaction rows and never reconstructs the 119,500-row Cost To Renovate ZIP expansion. External benchmark rows are separate and 714/714 are `eligible_for_training_truth=False`.
- Group keys present and non-null - PASS with recorded data limitation. `property_id` is populated for 1,202/1,202 rows, `vendor_id` for 1,202/1,202, `metro_area` for 1,202/1,202, and `time_block` for 1,202/1,202. `project_id` is empty in this export, so project-held-out is not run; property-held-out is the asset/project proxy, as already frozen in Stage 0.
- Row count reconciles against reconciliation report - PASS. `receipt_lines.csv` has 88 rows and `reconciliation_report.csv` has 88 one-to-one `source_expense_row_id` rows. Reconciliation resolves 77 rows as `candidate_ground_truth_label` and withholds 11 rows (`aggregate_only`, `exact_existing`, `probable_existing`, or `unresolved`). Canonical transactions include 33 `new_from_expense` rows and 1 `enriched_by_expense` row without admitting duplicates as training targets.
- Baseline/evaluation smoke - PASS. `PYTHONPATH=src python scripts/run_stage1_baseline.py --input-csv outputs/canonical_expenses/transactions.csv --output-dir outputs/reports` completed on 1,202 rows.
- Acceptance tests - PASS. `PYTHONPATH=src pytest -q tests/test_stage1_baseline.py tests/test_modeling_contract.py` returned 27 passed.

Baseline evidence:

- Property-held-out: MAE 431.8752, MASE 0.8313, log-MAE 0.9168.
- Vendor-held-out: MAE 469.2791, MASE 0.9033, log-MAE 1.0372.
- Time-held-out: MAE 498.3175, MASE 0.9066, log-MAE 0.9650.
- Random-vs-hard-split optimism gaps: property +8.1685, vendor +45.5723, time +74.6107. Time is hardest, so random evaluation is optimistic.

Self-corrections:

1. Root cause: the generated receipt inventory initially inherited `eligible_for_training_truth=True` from the raw expense export and ignored reconciliation-level duplicate/unresolved withholding. Fix: merged reconciliation status into `receipt_lines.csv` and derived `training_role` from `line_item_truth_eligible`.
2. Root cause: the older Stage 1 metric stack still emitted MAPE as a deprecated secondary, conflicting with the v2 prompt's MAPE ban and MASE requirement. Fix: removed MAPE plumbing/report output and added `mase_cost`.

REVIEW flags raised:

- `project_id` is empty for all 1,202 rows. Stage 1 uses `property_id` as the asset/project grouping key; project-held-out remains unavailable until upstream project IDs exist.
- `receipt_lines.csv` is expense report line/category grain, not guaranteed literal receipt-line itemization. Reconciliation status is required before any row can be considered candidate truth.
- `mase_cost` uses mean absolute deviation from the evaluation pool median as the scale denominator. This is a transparent cross-sectional scale metric, not a time-series seasonal MASE.

DECISIONS made:

- Original criterion: group keys include `project_id`, `property_id`, `vendor_id`, metro, and time block, all non-null.
- Finding: K5 exports have no populated `project_id` (`0/1,202` non-null), while `property_id`, `vendor_id`, `metro_area`, and `time_block` are fully populated.
- Decision: keep `project_id` absence as a data limitation, do not synthesize project IDs, and use property-held-out as the project/asset split proxy. This preserves leakage safety without inventing identifiers.

Re-evaluation triggers recorded:

- Re-enable project-held-out validation when upstream data supplies non-null project IDs for materially all rows.

Checkpoint commit: `Stage 1: validate modeling frame and ban MAPE`.


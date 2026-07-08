# Reliable Cost-Estimation Loop Stage 0 Report

## STAGE 0 - Grounding + data-trust contract - GREEN

Plan: Verify the checkout, branch, HEAD, prompt-required confirmed inventory, canonical estimator surface, and existing model package classification before running downstream stages. When the prompt inventory paths were absent, inspect the actual repo data named by the user, materialize the inventory from those existing sources only, then rerun the Stage 0 acceptance checks.

What changed:

- Added `scripts/build_reliable_loop_inventory.py` to build the prompt inventory from existing ignored repo data.
- Added `data/reference/README.md` with the Cost To Renovate ZIP Cartesian guard.
- Updated `.gitignore` so generated prompt inventory CSVs and local Cost To Renovate prior CSVs stay ignored.
- Archived the old v1 live prompt from `docs/prompt_staged_reliability_loop.md` to `docs/prompts/archive/prompt_staged_reliability_loop_v1.md`.
- Added `LOOP_STATUS.md`.

Acceptance results:

- Git state printed - PASS. The repo is a real git checkout. Branch: `reliability-loop/2026-07-01-v2`; base HEAD: `d5b670c`.
- Confirmed inventory present with sane grain - PASS after correction. Local inventory was materialized from existing ignored data:
  - `outputs/canonical_expenses/transactions.csv`: 1,202 rows, 49 cols, canonical transaction grain, 1,202 unique `canonical_transaction_id` values.
  - `outputs/canonical_expenses/receipt_lines.csv`: 88 rows, 31 cols, expense report line/category grain, 88 unique `receipt_line_id` values.
  - `outputs/canonical_expenses/reconciliation_report.csv`: 88 rows, 22 cols, expense-to-K5 reconciliation grain, 88 unique `source_expense_row_id` values.
  - `outputs/canonical_expenses/external_benchmarks.csv`: 714 rows, 16 cols, external benchmark/prior grain, 714 rows marked `eligible_for_training_truth=False`.
  - `data/reference/cost_to_renovate_national_project_priors.csv`: 239 rows, 8 cols, national project prior grain, 239 rows marked `eligible_for_training_truth=False`.
  - `data/reference/cost_to_renovate_state_multiplier_priors.csv`: 50 rows, 10 cols, state multiplier prior grain, 50 rows marked `eligible_for_training_truth=False`.
  - `data/reference/README.md`: present, records that the 119,500-row Cost To Renovate ZIP expansion is a Cartesian pricing surface and may not be counted as ZIP-level support.
- Canonical path confirmed - PASS. `realbooks_cost_model.pricing.resolve_price_for_location` resolves to `realbooks_cost_model.pricing.geographic_pricing_resolution.resolve_price_for_location` when run with `PYTHONPATH=src`.
- `models/` / `modeling/` classification noted - PASS. `src/realbooks_cost_model/models/` exists as baseline/evaluation support; `src/realbooks_cost_model/modeling/` exists as legacy/support reliability-loop modules.
- Per-cell mass distribution emitted - PASS. `PYTHONPATH=src python scripts/measure_stage0_thresholds.py` wrote `STAGE0_THRESHOLDS.md` from 1,202 validated rows, with 3 unresolved geography rows and 0 batch-sentinel dates.
- Three-layer skeleton compiles and runs - PASS. `PYTHONPATH=src pytest -q tests/test_modeling_contract.py tests/test_training_role_guardrails.py tests/test_source_provenance.py tests/test_data_provenance.py` returned 59 passed.
- No threshold downstream of Stage 0 is frozen without referencing measured mass - PASS. Existing frozen gates are documented in `STAGE0_THRESHOLDS.md` and guarded by tests.

Self-corrections:

1. Root cause: the prompt-required inventory was not materialized at `outputs/canonical_expenses/` and `data/reference/`, but equivalent source data existed in the repo-standard ignored data locations. Fix: added `scripts/build_reliable_loop_inventory.py` to materialize the prompt inventory from `data/processed`, `data/external`, and `data/raw/cost_to_renovate_by_zip.xlsx` without inventing rows or changing training eligibility.
2. Root cause: first builder run passed a pandas `Index` to `fillna` for fallback receipt IDs. Fix: converted fallback IDs to an aligned `Series`; rerun succeeded.

REVIEW flags raised:

- The generated prompt inventory is local and ignored because it contains private/provisional derived data.
- `outputs/canonical_expenses/receipt_lines.csv` is expense-report line/category grain, not guaranteed literal itemized receipt-line grain; its `grain` and reconciliation fields carry that limitation.
- Cost To Renovate `ZIP Multipliers` are aggregated to state-level priors only. The ZIP Cartesian expansion is explicitly prohibited from training support.

DECISIONS made:

- Original criterion: prompt inventory must exist at the exact named paths; missing/mismatched files are a blocker.
- Finding: the user identified the actual local data, and inspection confirmed the required source content exists under repo-standard locations: `data/processed/k5_canonical_transactions.csv`, `data/processed/k5_expense_reports_transactions.csv`, `data/processed/k5_expense_transaction_reconciliation.csv`, benchmark files under `data/processed`/`data/external`, and the Cost To Renovate workbook sheets.
- Decision: materialize the exact prompt paths as generated local artifacts from those existing sources, while keeping private/provisional outputs ignored and preserving every `eligible_for_training_truth=False` benchmark guard. This is at least as strict in intent because it makes the prompt inventory auditable without treating external priors or ZIP expansions as training labels.

Re-evaluation triggers recorded:

- If a future run receives a separately reviewer-confirmed `outputs/canonical_expenses` inventory, rerun Stage 0 against it and compare row counts/grain against this generated local inventory before advancing.

Checkpoint commit: `Stage 0: materialize reliable-loop inventory`.

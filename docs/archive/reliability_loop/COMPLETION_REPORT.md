# Reliable Cost-Estimation Loop v2 Run Report

Date: 2026-07-01
Branch: `reliability-loop/2026-07-01-v2`
Status: **BLOCKED at Stage 4; downstream stages honestly skipped/blocked**

This run did not reach the v2 finish line because the Stage 4 LightGBM primary
model failed the pre-registered promotion gate. The result is still a completed
audit pass through the runnable stages: Stages 0-3 are green, Stage 4 is an
honest blocker, and Stages 5-10 are recorded according to their entry
preconditions.

## Validation

- `pytest -q`: 1022 passed, 8 skipped, 68 warnings.
- `python -m compileall src tests scripts`: passed.
- `python scripts/check_artifact_governance.py`: passed.

## Stage Ledger

| Stage | Status | Deciding Evidence |
|---|---|---|
| 0 - Grounding + data-trust contract | GREEN | Prompt inventory materialized from existing data; 1,202 validated modeling rows; 3 unresolved geography flags; 0 sentinel dates. |
| 1 - Canonical modeling frame | GREEN | 1,202 positive-cost rows; log target present; receipt rows reconciled into 77 candidate truth / 11 withheld; MAPE removed. |
| 2 - Contract hardening | GREEN | Informativeness statuses added: labor LOAD_BEARING, demand LOAD_BEARING, material NON_LOAD_BEARING. |
| 3 - Honest baseline | GREEN | Log-scope median beats elastic net on hard splits; random validation is optimistic. |
| 4 - Primary model | BLOCKER / NOT PROMOTED | LightGBM hard-split average MASE improvement was -2.67% vs required +2%; 0/4 hard splits improved. |
| 5 - Calibration | SKIPPED | Requires Stage 4 green. |
| 6 - Benchmark fusion | SKIPPED | Requires Stage 5 green. |
| 7 - Geography interaction | PRECONDITION_NOT_MET | Not enough >=150-row labor-intensive mass across >=3 FL metros; material index still non-load-bearing seed. |
| 8 - Explanation diagnostics | SKIPPED | Requires Stage 7 `INTERACTION_SUPPORTED`. |
| 9 - Productionize reliability | SKIPPED | Requires Stages 1-6 green. |
| 10 - Streamlit terminal demo | BLOCKED | Requires Stages 1-6 green with calibrated intervals/fusion. |

## Invariant-to-Test Map

| Invariant | Enforcement |
|---|---|
| Canonical positive cost or excluded with reason | `tests/test_modeling_contract.py` |
| Economic date / batch sentinel guard | `tests/test_modeling_contract.py` |
| Asset link or unresolved provenance | `tests/test_modeling_contract.py` |
| Geography from asset, not billing/shipping | `tests/test_modeling_contract.py` |
| Benchmarks never training labels | `tests/test_training_role_guardrails.py`, `tests/test_source_provenance.py`, `tests/test_data_provenance.py` |
| No ZIP Cartesian reconstruction | `data/reference/README.md`, `tests/test_stage2_contract_hardening.py`, provenance guard tests |
| Sourced does not mean informative | `tests/test_stage2_contract_hardening.py` |
| Group-disjoint splits | `tests/test_stage1_baseline.py`, `tests/test_stage2_contract_hardening.py`, `tests/test_stage3_honest_baseline.py` |
| MAPE banned from new loop outputs | `tests/test_stage1_baseline.py`, `tests/test_stage3_honest_baseline.py` |
| Non-load-bearing material index excluded from primary model | `tests/test_stage4_lightgbm_primary.py` |

## Decisions

- Stage 0: Materialize the prompt inventory from existing local ignored data rather than invent data or change the prompt paths. Generated inventory CSVs remain ignored.
- Stage 1: Keep `project_id` empty as a data limitation; use `property_id` for asset/project held-out validation until real project IDs exist.
- Stage 2: Require within-scope variance above `1e-8` in at least 3 scope cells for an index to be load-bearing.
- Stage 3: Use `metro_area` as the spatial-block key because it is the available spatial block in the canonical frame.
- Stage 4: Hold the gate when LightGBM underperforms; do not tune around the failed number.

## Re-evaluation Triggers

- Re-enable project-held-out validation when upstream data supplies non-null project IDs for materially all rows.
- Reclassify `material_cost_index` when the provisional PPI seed is replaced with richer BLS material data.
- Re-run Stage 4 only after materially better pre-prediction scope/property features or materially more transaction mass exists.
- Re-run Stage 7 only when >=150 qualified labor-intensive rows exist in each of >=3 distinct Florida metros and the material index is no longer the current non-load-bearing seed.

## Demo Status

The existing MVP demo is still available:

```bash
streamlit run app/demo_streamlit_app.py
```

The v2 terminal demo was **not** updated because its entry precondition requires
Stages 1-6 green, calibrated intervals, and benchmark fusion. This run does not
meet that condition.

## Merge Status

Not merged to `main`. The v2 finish line requires a green full run with the
updated terminal demo; this run is intentionally left on
`reliability-loop/2026-07-01-v2` with the Stage 4 blocker recorded.


# Codex Execution Plan

## Working Style

Break work into bounded tasks. Do not ask Codex to build the entire system at once.

Each task should include:

- context
- files to create or modify
- acceptance criteria
- verification commands

## Current Task Sequence

### Task 1: Documentation And Structure

Create the repository guidance, research docs, Python package structure, data directories, and output directories. Verify imports, tests, and compile checks.

### Task 2: Training Dataset Pipeline

Build a deterministic raw CSV to cleaned, validated, region-assigned modeling dataframe pipeline. Preserve ZIP codes as strings.

### Task 3: Evaluation Metrics

Add `src/realbooks_cost_model/evaluation/metrics.py` and `tests/test_metrics.py`.

Metrics should include:

- overall MAE
- overall RMSE
- median absolute error
- mean error / bias
- sample count
- grouped metrics by `region_id`
- grouped metrics by `category`

### Task 4: Runnable Baseline

Add a local script that reads a sample or provided CSV, builds the training dataset, trains a baseline model, and prints evaluation results.

## Aaron Review Packet

After the first complete prototype pass, show Aaron:

1. `README.md`
2. `docs/stakeholder/problem_strategy.md`
3. `docs/stakeholder/angies_list_research.md`
4. `docs/methodology/sarasota_pricing_zones.md`
5. `docs/stakeholder/technology_evaluation.md`
6. `docs/stakeholder/problem_strategy_presentation_outline.md`
7. Passing test output from `pytest -q`
8. Simple examples of:
   - ZIP-to-zone assignment
   - nearest-neighbor ZIP inheritance
   - credibility weighting
   - external benchmark template generation

## Verification Commands

Run after each implementation task:

```bash
pytest -q
python -m compileall src tests
```

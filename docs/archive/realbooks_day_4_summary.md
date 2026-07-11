---
title: "Day 4 Work Summary"
subtitle: "RealBooks Regional Rehab-Cost Model"
author: "Raymond Odian-Floyd"
date: "June 4, 2026"
geometry: margin=0.85in
fontsize: 10.5pt
mainfont: Helvetica
colorlinks: true
toc: true
toc-depth: 2
---

# Executive Summary

Day 4 moved the RealBooks regional rehab-cost prototype from K5 workbook ingestion through statistical exploratory analysis and into the first auditable internal MVP estimator.

The work established a traceable workflow from curated K5 transaction data to cleaned data, data-quality reporting, statistical EDA, leakage review, model-suitability analysis, estimator implementation, grouped validation, CLI usage, documentation, and tests.

The project stayed inside the MVP guardrails. No scraping was added. No raw workbook data was modified. No production machine-learning model was trained or saved. No causal claims were made. No contractor quote engine or customer-facing pricing endpoint was created.

By the end of the day, the repository had a defensible baseline estimator that can produce structured, reviewable estimates with support counts, fallback logic, geographic metadata, empirical ranges, warnings, and limitations. The current evidence supports using simple category-based benchmarks as the statistical baseline while using the credibility-weighted fallback estimator as the more operationally useful MVP estimator because it is more explainable and auditable.

# K5 Workbook Ingestion

The first major workstream implemented a dedicated ingestion and preparation pipeline for `K5_Investments_2023_historical_transactions.xlsx`.

The ingestion layer now:

- Loads the `historical_transactions` sheet.
- Preserves ZIP codes and identifier fields as strings.
- Parses transaction amounts and dates.
- Validates required fields.
- Normalizes categorical, geographic, and transaction fields.
- Adds provisional region-zone assignment.
- Adds sparse support flags.
- Exports a cleaned CSV.
- Generates a Markdown data-quality report.
- Provides a repo-root script runner.

Generated outputs:

- `data/processed/k5_2023_historical_transactions_cleaned.csv`
- `reports/k5_2023_data_quality_summary.md`

Important ingestion results:

- The cleaned K5 workbook output contains 1,169 records.
- Raw notes are privacy-redacted in derived outputs.
- `notes_present` is retained as a privacy-safe audit flag.
- Raw input files are not modified.

# Row-Count Reconciliation

The documentation was updated to clarify the relationship between the older raw audit file and the curated K5 MVP input.

The repository now distinguishes between:

- `aaron_transactions_original.csv`, the broader pre-curation audit file with 1,400 rows.
- `K5_Investments_2023_historical_transactions.xlsx`, the curated MVP input with 1,169 records.

Updated files included:

- `docs/methodology/k5_historical_transactions_ingestion.md`
- `reports/k5_2023_data_quality_summary.md`
- report generator tests

The updated documentation explicitly states that the ingestion pipeline did not silently drop rows from the 1,400-row audit file. The 1,169-row workbook is already the curated MVP input. If future work requires full reproducibility from the 1,400-row CSV to the curated workbook, that upstream curation should be captured as a separate lineage script or manual curation log.

# Statistical EDA And Model-Suitability Analysis

A reproducible statistical EDA pipeline was added to analyze the cleaned K5 historical transactions and determine defensible future modeling families.

Added:

- `src/realbooks_cost_model/analysis/k5_eda.py`
- `scripts/run_k5_eda.py`

Generated:

- `reports/k5_historical_transactions_eda_report.md`
- `reports/k5_model_suitability_recommendations.md`
- `reports/k5_feature_leakage_review.md`
- `reports/k5_baseline_model_diagnostics.md`
- `reports/k5_eda_profile.json`
- figures under `reports/figures/`
- tables under `reports/tables/`

Key EDA findings:

- Transaction `amount` is highly right-skewed.
- `log1p(amount)` is more appropriate for regression diagnostics than raw-dollar OLS.
- ZIP/category combinations are sparse.
- Property and vendor clustering are material.
- Grouped validation is more trustworthy than random row-level validation.
- Flexible and tree-based models should remain experimental until grouped validation proves generalization.

The EDA explicitly framed the problem as supervised regression for prediction and pricing support, not causal inference.

# Feature-Leakage Review

A feature-leakage review was created to classify fields by deployability.

The review identifies:

- safe prediction-time fields
- potentially available fields
- audit-only fields
- leakage-prone fields

Important leakage risks include:

- `vendor_id`
- `project_id`
- `property_id`
- `notes`
- `source_type`

The documentation now makes clear that these fields should not be used in deployable predictive models unless the business workflow proves they are known before prediction and are not proxies for post-outcome information.

# First Auditable MVP Cost Estimator

The first internal MVP estimator was implemented using hierarchical median fallback and credibility weighting.

Added:

- `src/realbooks_cost_model/models/prediction_result.py`
- `src/realbooks_cost_model/models/credibility.py`
- `src/realbooks_cost_model/models/baseline_estimators.py`
- `scripts/estimate_k5_cost.py`
- `docs/methodology/k5_mvp_cost_estimator.md`

The estimator supports:

- structured `PredictionResult` output
- credibility weighting with `k = 25`
- support classification
- empirical low/high ranges
- fallback-path diagnostics
- geographic assignment metadata
- warnings
- limitation language
- text and JSON CLI output

Fallback hierarchy:

1. service category x subcategory x ZIP
2. service category x subcategory x region zone
3. service category x ZIP
4. service category x region zone
5. service category x county
6. service category
7. global median

The estimator is intentionally not a production machine-learning model. It stores in-memory historical summary statistics and returns auditable diagnostic output.

# Estimator Evaluation

Estimator evaluation was added to compare:

- global median
- service-category median
- region/category median
- hierarchical fallback
- credibility-weighted fallback

Generated:

- `reports/k5_estimator_evaluation.md`
- `reports/tables/k5_estimator_evaluation.csv`

Important evaluation conclusion:

- Grouped property validation is the primary benchmark.
- `service_category_median` currently has the best grouped-validation MAE.
- The credibility-weighted fallback estimator does not yet prove better predictive accuracy.
- The credibility-weighted fallback estimator remains useful because it provides auditability, fallback diagnostics, support warnings, geographic metadata, and empirical ranges.

The evaluation report was hardened so it does not imply that random row-level validation is the governing metric. It now presents grouped property validation first and explicitly states that more transaction data is needed before claiming that geographic hierarchy or credibility weighting improves accuracy.

# CLI Hardening

The estimator CLI was improved at `scripts/estimate_k5_cost.py`.

The CLI now:

- loads the cleaned K5 dataset by default
- accepts custom `--input`
- requires `--service-category`
- requires `--zip-code`
- accepts optional category and geography fields
- supports `--json`
- prints a human-readable prediction card
- returns concise nonzero errors for common invalid inputs without raw tracebacks

The prediction card includes:

- estimate
- empirical range
- evidence
- fallback path
- warnings
- limitations

Example usage:

```bash
python scripts/estimate_k5_cost.py \
  --service-category plumbing \
  --zip-code 34293 \
  --sub-category general_repair \
  --property-type single_family \
  --cost-unit total_project
```

# Credibility And Legacy Module Cleanup

The current and legacy estimator paths were clarified.

Current K5 baseline/evaluation estimator path:

- `realbooks_cost_model.models`

K5 baseline/evaluation credibility module:

- `realbooks_cost_model.models.credibility`

Legacy and compatibility modules:

- `realbooks_cost_model.modeling.credibility`
- `realbooks_cost_model.modeling.grouped_estimator`

The legacy modules now document their compatibility role and point reviewers to the K5 baseline/evaluation estimator path. Current architecture supersedes this Day 4 label for quote/resolution: canonical quote estimates route through `realbooks_cost_model.pricing.resolve_price_for_location`.

The K5 baseline/evaluation engineering prior is:

```text
ENGINEERING_PRIOR_K = 25
```

This value is documented as an engineering prior, not a learned actuarial credibility parameter.

# Documentation Updates

Key documents and reports updated or created:

- `docs/methodology/k5_historical_transactions_ingestion.md`
- `docs/methodology/k5_mvp_cost_estimator.md`
- `reports/k5_2023_data_quality_summary.md`
- `reports/k5_historical_transactions_eda_report.md`
- `reports/k5_model_suitability_recommendations.md`
- `reports/k5_feature_leakage_review.md`
- `reports/k5_baseline_model_diagnostics.md`
- `reports/k5_estimator_evaluation.md`

The documentation consistently preserves MVP limitation language:

- not a production machine-learning model
- not causal inference
- not a contractor quote
- not final regional pricing zones
- not customer-facing without validation and human review

# Tests And Verification

Tests were added or updated for:

- workbook loading
- ingestion validation
- ZIP normalization
- region assignment
- report generation
- EDA utilities
- estimator support classification
- credibility weighting
- fallback behavior
- prediction result serialization
- empirical ranges
- CLI text output
- CLI JSON output
- CLI error handling
- grouped-validation report structure
- documentation and report limitation language

Final verification:

```bash
pytest -q
# 307 passed

python -m compileall src tests scripts
# passed
```

# Overall Summary

Day 4 established a traceable MVP workflow from curated K5 transaction data to cleaned data, statistical EDA, model-suitability analysis, leakage review, and an auditable internal cost estimator.

The project now has a baseline estimator that can produce structured, reviewable estimates with support counts, fallback logic, geographic metadata, empirical ranges, warnings, and limitations. The current evidence supports using simple category-based benchmarks as the statistical baseline while using the credibility-weighted fallback estimator as the more operationally useful MVP estimator because it is more explainable and auditable.

The next logical step is to define the MVP input/output contract and demo workflow so Aaron or Olga can test the estimator without mistaking it for a production pricing engine.

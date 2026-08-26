# Artifact Governance — Reports, CSVs, and Data

Date: 2026-06-11
Scope: defines which artifacts are canonical, which are generated, which are
private, and how to regenerate, archive, and name them. The `.gitignore`
policy and `scripts/check_artifact_governance.py` enforce these boundaries.

---

## 1. Artifact classes

| Class | Definition | Location | Version-controlled? |
|---|---|---|---|
| Source data (raw/private) | Client workbooks, raw transaction exports, personal notes | `data/raw/`, `data/private/` | **Never** |
| Reference data | Small, non-private lookups: crosswalks, zone mappings, metro ZIP lists, manual benchmarks | `data/reference/` | Yes |
| Templates | Blank collection/ingestion templates | `data/templates/`, `outputs/tables/*_template.csv` | Yes |
| Derived data | Cleaned/processed datasets built from raw data | `data/processed/`, `data/interim/` | No — regenerate |
| Diagnostics | Generated CSV/JSON/PNG evidence tables and figures | `reports/**` (non-md), `outputs/**` | No — regenerate |
| Decision reports | Generated markdown summaries that explain findings and decisions | `reports/*.md` | Yes (evidence trail) |
| Narrative docs | Hand-written methodology, architecture, stakeholder docs | `docs/**` (markdown only) | Yes |
| Rendered docs | HTML/PDF renders of markdown sources | `archive/` (or regenerate on demand) | No |

## 2. Canonical reports

These markdown reports are the decision-process evidence and are tracked:

- **Data quality / ingestion:** `reports/data_audit.md`,
  `reports/k5_2023_data_quality_summary.md`, `reports/seed_workbook_inventory.md`,
  `reports/seed_pricing_ambiguities.md`
- **EDA:** `reports/k5_historical_transactions_eda_report.md`
- **Model diagnostics:** `reports/k5_baseline_model_diagnostics.md`,
  `reports/k5_estimator_evaluation.md`, `reports/k5_feature_leakage_review.md`,
  `reports/k5_model_suitability_recommendations.md`,
  `reports/statistical_validation_summary.md`,
  `reports/grouped_validation_summary.md`,
  `reports/support_sensitivity_summary.md`,
  `reports/category_refinement_summary.md`
- **Geography / zone promotion evidence** (these support the conclusion that
  geographic zones are **not yet canonical**):
  `reports/k5_geographic_zone_validation.md`,
  `reports/geographic_pricing_resolution_validation.md`,
  `reports/zone_candidate_evaluation_summary.md`,
  `reports/refined_zone_candidate_evaluation_summary.md`,
  `reports/zip_support_gap_analysis.md`,
  `reports/experimental_candidate_zones_summary.md` (ADR 0003 null result),
  `reports/scope_residual_geography_summary.md` (ADR 0004 no-op statement)
- **Taxonomy:** `reports/service_taxonomy_inventory.md`
- **Operational schema:** `reports/job_scope_feature_dictionary.md`

## 3. Canonical CSVs / reference files

- `data/reference/k5_zip_county_cbsa_crosswalk.csv` — ZIP↔county↔CBSA crosswalk
- `data/reference/k5_metro_zips.json`, `data/reference/zone_mappings.json`
- `data/reference/angies_list_manual_benchmarks.csv` — manually collected external benchmarks
- `data/external/house_remodel_cost_benchmarks.csv` — public benchmark ranges;
  never training truth
- `data/reference/property_blueprint_calculator_schema.csv` and
  `data/reference/external_cost_source_comparison.csv` — public source-role
  governance references
- `data/reference/renovation_cost_sources_reconciliation.json` — confirms that
  duplicated Cost To Renovate values were reconciled rather than appended
- `data/reference/*_template.csv` — provider/geographic reference templates
- `data/templates/seed_pricing_mapping_template.csv`
- `data/templates/realbooks_historical_transaction_template.xlsx` — blank
  collection workbook (validated empty by tests)
- `outputs/tables/angies_list_manual_collection_template.csv`

## 4. Generated outputs — never hand-edit

Everything under `reports/` and `outputs/` is produced by a script. Do not edit
these files manually; fix the generating script and regenerate. The markdown
summaries in Section 2 are tracked as evidence snapshots, but they are still
script-generated — a tracked summary must always match a rerun of its script
against the same inputs.

## 5. Raw/private — never commit

- `data/raw/K5_Investments_2023_historical_transactions.xlsx` (client transactions)
- `data/raw/BRRRS Calculator (1).xlsx` (seed-pricing workbook)
- `data/raw/aaron_transactions_original.csv` (raw export)
- `data/processed/*` (derived from private data)
- `data/private/*` (meeting notes, personal exports)
- Any credentials, tokens, `.env` files, or root-level workbook/PDF/CSV handoffs

`.gitignore` blocks all of these; the block is verified by
`git check-ignore` audits in the cleanup summary.

Run the automated repository hygiene check before commit/review:

```bash
python scripts/check_artifact_governance.py
```

The check reports forbidden artifacts and where they should live. It never
deletes files automatically.

## 6. How to regenerate reports

Run from the repo root with the project venv (`pip install -r requirements.txt`):

```bash
# Data quality & ingestion
python scripts/ingest_combined_reference_workbook.py            # public reference outputs
python scripts/extract_angi_provider_listings.py                # private diagnostic provider outputs
python scripts/audit_transactions.py --current data/raw/aaron_transactions_original.csv \
  --output reports/data_audit.md --summary-output reports/data_quality_summary.csv
python scripts/prepare_k5_historical_transactions.py \
  --input data/raw/K5_Investments_2023_historical_transactions.xlsx \
  --output data/processed/k5_2023_historical_transactions_cleaned.csv \
  --report reports/k5_2023_data_quality_summary.md

# EDA
python scripts/run_k5_eda.py                                # EDA report, profile, figures, tables

# Validation & evaluation
python scripts/validate_statistical_performance.py
python scripts/evaluate_grouped_validation.py
python scripts/evaluate_support_sensitivity.py
python scripts/validate_k5_geo_zones.py
python scripts/validate_geographic_pricing_resolution.py
python scripts/evaluate_zone_candidates.py
python scripts/evaluate_candidate_pricing_zones.py
python scripts/evaluate_category_refinement.py
python scripts/report_service_taxonomy_inventory.py

# Experimental layers (ADR 0003 / ADR 0004 — opt-in, non-canonical)
python scripts/evaluate_experimental_candidate_zones.py
python scripts/evaluate_scope_residual_geography.py

# Seed pricing (requires the private BRRRS workbook in data/raw/)
python scripts/inspect_seed_workbook.py
python scripts/extract_seed_pricing.py

# Current demo and release validation
python scripts/check_source_archive.py
python scripts/check_unified_pricing_documentation.py

# Plain-language operator guides (PDFs remain local under output/pdf/)
python scripts/build_plain_language_pdf_guides.py --check
```

Scripts that need private inputs fail cleanly when the workbook is absent;
place the file in `data/raw/` locally (never commit it).

## 7. How to archive old reports

When a report is superseded:

1. Move the old file to `archive/` (gitignored, local-only), or delete it if it
   is fully regenerable and adds no historical value.
2. If the old report stated a conclusion that has changed, note the change in
   `docs/stakeholder/decision_register.md` — the register, not the stale file,
   is the record of reversals.
3. Never leave two reports making contradictory current claims in tracked paths.

## 8. Naming future reports

- `snake_case`, descriptive subject first: `<subject>_<artifact-type>.md`
  (e.g. `zone_candidate_evaluation_summary.md`).
- Dated snapshots get an ISO suffix: `<subject>_YYYY-MM-DD.md`
  (e.g. `resolver_hardening_2026-06-09.md`). Undated names imply "current".
- Generated tables mirror their report name:
  `<subject>_metrics.csv`, `<subject>_by_category.csv`, etc.
- Stakeholder deliverables live under `docs/stakeholder/`; current demo and
  release instructions live in `docs/MVP_DEMO_GUIDE.md` and
  `docs/operations/UNIFIED_PRICING_RUNBOOK.md`.

## 9. Distinguishing the data tiers

- **Source data** — what came from Aaron/clients; immutable, private (`data/raw/`).
- **Reference data** — small public lookups the code depends on (`data/reference/`).
- **Derived data** — anything a pipeline produced (`data/processed/`, `data/interim/`).
- **Diagnostics** — evidence tables/figures for engineers (`reports/**` non-md, `outputs/`).
- **Stakeholder deliverables** — markdown records written for Aaron, Michael,
  and Olga (`docs/stakeholder/`).

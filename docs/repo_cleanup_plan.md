# Repo Cleanup Plan — realbooks-regional-cost-model

Date: 2026-06-11
Status: classification complete; this plan was produced **before** any file was moved or deleted.

Purpose: separate canonical source code, experimental code, reports, CSV outputs,
documentation, tests, and raw/private artifacts so the repo is understandable,
auditable, and presentation-ready for Aaron, Michael, and Olga — without changing
model behavior, conclusions, or promotion criteria.

---

## 1. Current repo structure summary

```text
realbooks-regional-cost-model/
  README.md                      # stale: still the original planning brief
  AGENTS.md                      # agent/coding standards (current)
  pyproject.toml, requirements.txt
  .codex/instructions.md         # tracked agent instructions
  *.xlsx / *.pdf at root         # private workbooks + meeting notes (gitignored, but messy)
  documentation.md, generate_docs.py, flake8/mypy/pylint_report.txt   # root clutter
  app/                           # Streamlit demo (tested)
  examples/                      # runnable demo scripts (tested)
  scripts/                       # 17 CLI scripts that generate reports/ artifacts
  src/realbooks_cost_model/      # canonical package (data, geo, pricing, modeling, models,
                                 #  evaluation, features, pipelines, seed, taxonomy, external,
                                 #  regions, reporting, analysis, personalization)
  src/realbooks_cost_model/docs/ # 2 methodology docs living inside the package
  src/*.egg-info/                # build artifact (not ignored)
  tests/                         # 64 flat test modules
  docs/                          # ~60 flat markdown docs + generated HTML/PDF/log renders
  data/{raw,interim,processed,external,reference,templates}/
  reports/                       # generated evidence (all gitignored today)
  outputs/{figures,tables,reports}/
  realbooks_claude_skills/       # Claude skill definitions, two parallel formats
  .mypy_cache/, .DS_Store files  # local noise
```

Git state: only ~30 files are tracked (the original scaffold). Almost all of the
working repo is untracked. The cleanup therefore mostly decides **what should
become trackable** and what must stay out of version control.

---

## 2. File classification (groups A–I)

### A. Canonical source code — KEEP (do not move)

- `src/realbooks_cost_model/` — all subpackages: `data/`, `geo/`, `pricing/`,
  `modeling/`, `models/`, `evaluation/`, `features/`, `pipelines/`, `seed/`,
  `taxonomy/`, `external/`, `regions/`, `reporting/`, `personalization/`.
- `app/demo_streamlit_app.py` — demo UI (covered by `tests/test_demo_streamlit_app.py`).
- `examples/` — runnable demos (covered by `tests/test_demo_mvp_cost_estimation.py`).
- `scripts/` — all 17 report/evaluation CLIs; each is referenced by docs, reports,
  or tests (e.g. `tests/test_validate_geographic_pricing_resolution_script.py`).

Notes on apparent duplicates (verified NOT duplicates — keep all):

- `data/schema.py` and `data/schemas.py` are documented backward-compatibility
  shims re-exporting `data/transaction_schema.py` and `data/reference_schemas.py`.
- `models/credibility.py`, `modeling/credibility.py`, `pricing/credibility.py`
  are layered (modeling imports models' `ENGINEERING_PRIOR_K`); each has tests.
- `pipelines/build_modeling_dataset.py` is the legacy raw-CSV path still used by
  `examples/demo_mvp_cost_estimation.py`; it contains hard-coded `/Users/raymond`
  paths that must be fixed (Section 10).

### B. Tests — KEEP (flat layout retained)

All 64 `tests/test_*.py` modules. The proposed `tests/{unit,integration,...}`
split is **deliberately not applied**: the flat layout is the repo convention,
pytest discovery works, and moving 64 files adds churn/risk with no functional
gain. Two tests hard-code doc/template paths and must be updated when those
files move:

- `tests/test_baseline_estimators.py` reads `docs/k5_mvp_cost_estimator.md`
- `tests/test_geography_taxonomy.py` reads `docs/geography_taxonomy.md`
- `tests/test_historical_transaction_template.py` reads root
  `realbooks_historical_transaction_template.xlsx`

### C. Documentation — KEEP, reorganized into `docs/` subfolders

Mapping (all markdown; renders handled in G):

| Target | Files |
|---|---|
| `docs/` (root) | `project_brief.md`, `repo_learning_guide.md`, `repo_cleanup_plan.md`, `repo_cleanup_summary.md` |
| `docs/architecture/` | `geographic_pricing_resolution_architecture.md`, `geographic_pricing_resolution_workflow.md`, `geographic_resolution_contract.md`, `geolocation_architecture.md`, `provider_geolocation_architecture.md`, `repo_architecture_map.md`, `geography_safety_guards.md`, `geography_taxonomy.md`, `mvp_contract.md` |
| `docs/adr/` | (already in place) `0001-modeling-package-disposition.md`, `0002-zip-zone-vocabularies.md` |
| `docs/methodology/` | `candidate_pricing_zones.md`, `candidate_zone_promotion_workflow.md`, `candidate_c_tracking.md`, `pricing_zone_governance.md`, `geographic_zone_validation.md`, `geography_validation_policy.md`, `grouped_validation.md`, `seed_pricing_assumptions.md`, `seed_pricing_ingestion.md`, `seed_to_live_blending.md`, `support_sensitivity_analysis.md`, `sarasota_pricing_zones.md`, `k5_historical_transactions_ingestion.md`, `k5_mvp_cost_estimator.md`, `modeling_plan.md`, `data_dictionary.md`, `service_taxonomy.md`, `job_scope_fields.md`, `CREDIBILITY.md` (from `src/realbooks_cost_model/docs/`), `code-audit-and-refactor-plan.md` (from `src/realbooks_cost_model/docs/`), `artifact_governance.md` (new) |
| `docs/stakeholder/` | `executive_proposal.md`, `problem_strategy.md`, `problem_strategy_presentation_outline.md`, `demo_briefing_for_ray.md`, `demo_mvp_walkthrough.md`, `demo_mvp_cost_estimation.md`, `geographic_pricing_demo_readiness.md`, `realbooks_day_3_summary.md`, `realbooks_day_4_summary.md`, `stakeholder_input_request_plan.md`, `angies_list_research.md`, `technology_evaluation.md`, `current_project_state.md`, `decision_register.md`, `assignment_alignment.md` (new) |
| `docs/reports/` (narrative engineering phase reports) | `phase0-reconciliation.md`, `modeling_hardening_phase_summary.md`, `pricing_zone_promotion_summary.md`, `resolver_hardening_2026-06-09.md`, `geo_layer_review_2026-06-09.md`, `geolocation_refactor_summary.md` |
| `docs/planning/` | `next_steps_execution_plan.md`, `codex_execution_plan.md`, `remaining_work_plan.md`, `mvp_release_checklist.md`, `mvp_scope.md` |

`docs/planning/` is added beyond the proposed layout because the repo has a
distinct set of execution-plan docs that are neither methodology nor
stakeholder deliverables.

Root `documentation.md` (source of the readable-code PDF) moves to
`docs/archive/code_documentation.md`; its renderer `generate_docs.py` moves to
`scripts/generate_code_documentation.py` with output redirected to
`outputs/reports/` (gitignored).

The cleanup deliverables stay at `docs/repo_cleanup_plan.md` and
`docs/repo_cleanup_summary.md` (exact assignment paths) rather than
`docs/cleanup/`.

### D. Reports — KEEP on disk; markdown summaries become trackable

Everything under `reports/` is generated by `scripts/` and is currently fully
gitignored. Policy change (codified in `docs/methodology/artifact_governance.md`):

- **Track** `reports/*.md` and `reports/demo_readiness/*.md` — these are the
  decision-process evidence (validation summaries, EDA findings, data-quality,
  promotion evaluations, leakage review, model suitability). Small, reviewable,
  and required for defensible reporting.
- **Do not track** `reports/**/*.csv`, `*.json`, `figures/*.png`,
  `demo_readiness/*.{html,pdf}` — regenerable via scripts; regeneration commands
  documented in the governance doc.

No reports are deleted. `reports/zone_candidate_*` vs
`reports/refined_zone_candidate_*` are different evaluation stages, both part of
the promotion-decision evidence trail — keep both.

### E. CSV/template artifacts — KEEP tracked

- `data/templates/seed_pricing_mapping_template.csv`
- `data/reference/*_template.csv` (canonical provider entities, provider listing
  instances, geographic pricing reference)
- `data/reference/k5_zip_county_cbsa_crosswalk.csv`, `k5_metro_zips.json`,
  `zone_mappings.json`, `angies_list_manual_benchmarks.csv` (small, non-private,
  required by geo/zone logic and tests) — gitignore allowlist widened so the
  small non-template reference files are trackable too.
- `outputs/tables/angies_list_manual_collection_template.csv` (already allowlisted).
- `realbooks_historical_transaction_template.xlsx` — **move** from root to
  `data/templates/`; it is a blank collection template (test asserts it contains
  no data rows) and is required by `tests/test_historical_transaction_template.py`.

### F. Experimental code — KEEP in place, labeled (not physically moved)

- `src/realbooks_cost_model/geo/clustering.py`, `geo/zone_design.py`,
  `geo/candidate_pricing_zones.py` — clustering/zone-candidate research; tested.
- `src/realbooks_cost_model/analysis/` — EDA and category-refinement diagnostics; tested.
- `src/realbooks_cost_model/pipelines/build_modeling_dataset.py` — legacy ingestion path.

Rationale for not moving into an `experiments/` package: each module is imported
by tests and scripts; renaming imports across ~64 test modules is high-risk
churn that cannot change behavior, only break it. Isolation is achieved by
labeling (module docstrings already mark provisional/experimental status,
`geo/zone_registry.py` encodes promotion status) and by the canonical-vs-
experimental table added to `README.md`. This honors the constraint to preserve
all code required for current tests.

- `realbooks_claude_skills/` — agent-workflow skill definitions in two parallel
  formats. Kept (documents review/validation workflows); flagged for human
  review to pick one format (Section 9).

### G. Generated/cache/local artifacts — DELETE or ARCHIVE (gitignored)

Delete outright (regenerable, zero information value):

- `.mypy_cache/`, all `.DS_Store` files, `src/realbooks_regional_cost_model.egg-info/`
- `flake8_report.txt`, `mypy_report.txt`, `pylint_report.txt` (lint runs)
- `docs/repo_learning_guide.log` (pandoc log)

Move to `archive/` (new, gitignored — local evidence, out of version control):

- `docs/*_2026-06-09.html`, `docs/problem_strategy_presentation_outline.html`,
  `docs/repo_learning_guide.{html,pdf}` — renders of markdown twins
- `docs/Next_Steps_Execution_Plan.pdf`, `docs/realbooks_day_3_summary.pdf`,
  `docs/realbooks_day_4_summary.pdf` — renders of markdown twins
- `docs/realbooks_day_1_summary.pdf`, `docs/realbooks_day_2_summary.pdf` —
  **no markdown twin exists**; archived, flagged for human review (consider
  recreating day-1/day-2 markdown so the full daily-summary series is tracked)
- `Code_Documentation.pdf` (root) — render of `documentation.md`
- `docs/current_project_status.md` — superseded by the richer
  `current_project_state.md` (2026-06-09); archived with the rest rather than
  left to contradict the newer doc

### H. Sensitive/private artifacts — QUARANTINE (never commit)

All already gitignored at root, but relocated into governed, ignored folders:

- `K5_Investments_2023_historical_transactions.xlsx` → `data/raw/` (matches the
  default fallback path already coded in `analysis/k5_eda.py`)
- `BRRRS Calculator (1).xlsx` → `data/raw/` (script defaults updated to match)
- `Raymond Assignment Walk-thru - 2026_05_27 ... Notes by Gemini.pdf` →
  `data/private/` (new, gitignored — personal meeting notes)
- Already correctly placed and ignored: `data/raw/aaron_transactions_original.csv`,
  `data/processed/k5_2023_historical_transactions_cleaned.csv`,
  `data/processed/modeling_dataset.csv`

### I. Obsolete/duplicate artifacts

- `docs/current_project_status.md` — superseded (→ archive, see G).
- Rendered HTML/PDF twins (→ archive, see G).
- No source modules or tests were found to be orphaned: every `src` module is
  imported by tests/scripts; every script is referenced by docs or tests.

---

## 3. Files to keep and why — summary

Everything in groups A, B, C, D, E plus labeled experimental code (F). The
deciding rule: needed by tests, demos, report generation, or to explain the
decision process (promotion criteria, validation evidence, data-quality limits).

## 4. Files to move

| From | To |
|---|---|
| ~50 `docs/*.md` | `docs/{architecture,methodology,stakeholder,reports,planning}/` per table in C |
| `src/realbooks_cost_model/docs/{CREDIBILITY.md,code-audit-and-refactor-plan.md}` | `docs/methodology/` |
| `documentation.md` | `docs/archive/code_documentation.md` |
| `generate_docs.py` | `scripts/generate_code_documentation.py` |
| `realbooks_historical_transaction_template.xlsx` | `data/templates/` |
| `K5_Investments_2023_historical_transactions.xlsx`, `BRRRS Calculator (1).xlsx` | `data/raw/` (ignored) |
| Gemini walkthrough notes PDF | `data/private/` (ignored) |
| Rendered HTML/PDF/superseded docs (G) | `archive/` (ignored) |

All `docs/...` path references in code, tests, scripts, and docs are rewritten
to the new locations in the same change.

## 5. Files to delete and why

Only zero-information regenerable noise: `.mypy_cache/`, `.DS_Store`,
`*.egg-info/`, root lint report txt files, pandoc log. Nothing else is deleted.

## 6. `.gitignore` additions

`*.egg-info/`, `.mypy_cache/`, `.ruff_cache/`, root `/*_report.txt`,
`docs/*.html`, `docs/*.pdf`, `docs/*.log`, `data/private/`, `archive/`,
`.vscode/`, `.idea/`, `*.pem`, `*.key`, `credentials*`, `secrets*`,
plus report-tracking allowlist changes (Section 7).

## 7. Reports/CSVs that remain version-controlled

- `reports/*.md`, `reports/demo_readiness/*.md` (new allowlist)
- `data/reference/*.csv`, `data/reference/*.json` (small, non-private)
- `data/templates/*` including the relocated xlsx template
- `outputs/tables/angies_list_manual_collection_template.csv`

## 8. Reports/CSVs regenerated rather than committed

All `reports/**` CSV/JSON/PNG/HTML/PDF outputs, `outputs/` contents (except the
allowlisted template), `data/processed/**`, anything in `archive/`.
Regeneration commands are documented in `docs/methodology/artifact_governance.md`.

## 9. Human review required before further action

1. `docs/realbooks_day_1_summary.pdf`, `day_2` (archived): only copies of the
   day-1/2 stakeholder summaries; decide whether to recreate as markdown.
2. `realbooks_claude_skills/`: duplicate formats (plain md vs `.claude/skills`);
   pick one or move into the project `.claude/` directory.
3. `pipelines/build_modeling_dataset.py` + `examples/demo_mvp_cost_estimation.py`:
   legacy raw-CSV path; decide whether to retire after the K5 pipeline fully
   replaces it (paths are fixed now; retirement is a separate decision).
4. `data/processed/modeling_dataset.csv` and
   `k5_2023_historical_transactions_cleaned.csv`: derived from private data;
   stay local/ignored — confirm whether a synthetic sample should be added under
   `data/sample/` for reviewers without the raw workbook.
5. Whether to `git add` the newly trackable docs/reports — this plan stages
   nothing automatically; committing remains a human action.

## 10. Local absolute paths to remove

- `src/realbooks_cost_model/pipelines/build_modeling_dataset.py` lines 87–88 —
  replace `__main__` block with argparse + project-relative defaults
  (`data/raw/aaron_transactions_original.csv`, `data/processed/modeling_dataset.csv`).
- `scripts/extract_seed_pricing.py`, `scripts/inspect_seed_workbook.py` —
  default workbook path updated from root to `data/raw/BRRRS Calculator (1).xlsx`
  (CLI `--workbook` flag already exists; only the default moves).
- `tests/test_audit.py` contains the literal `/Users/raymond` only as a
  guard assertion (asserts its absence) — intentionally kept.

## 11. Risks of cleanup

1. **Doc-path references**: ~60 docs move; references in code comments,
   docstrings, tests, scripts, and other docs must be rewritten. Mitigation:
   filename-unique global rewrite + grep audit + full test run.
2. **Test breakage from template/doc moves**: three tests hard-code paths
   (Section B); updated in the same change and verified by `pytest -q`.
3. **Streamlit missing from `.venv`** breaks full-suite collection; fix by
   installing requirements (streamlit is already declared in `requirements.txt`).
4. **gitignore allowlist mistakes** could expose private files. Mitigation:
   `git status --ignored` audit after the change; verify the K5/BRRRS/processed
   files still show as ignored.
5. **Behavior change risk**: none expected — no model code changes except the
   `__main__` path fix in `build_modeling_dataset.py`; verified by the suite.

## 12. Execution steps

```bash
# 1. caches & noise
find . -name .DS_Store -not -path "./.git/*" -not -path "./.venv/*" -delete
rm -rf .mypy_cache src/realbooks_regional_cost_model.egg-info
rm flake8_report.txt mypy_report.txt pylint_report.txt docs/repo_learning_guide.log

# 2. quarantine private artifacts (ignored locations)
mkdir -p data/private archive
mv "K5_Investments_2023_historical_transactions.xlsx" "BRRRS Calculator (1).xlsx" data/raw/
mv "Raymond Assignment Walk-thru - 2026_05_27 06_56 EDT - Notes by Gemini.pdf" data/private/
mv Code_Documentation.pdf docs/*_2026-06-09.html docs/*.pdf docs/repo_learning_guide.html \
   docs/problem_strategy_presentation_outline.html docs/current_project_status.md archive/

# 3. docs restructure (git mv for tracked files; mv otherwise) per Section C mapping
# 4. global reference rewrite for moved doc paths; update 3 hard-coded test paths
# 5. move template xlsx to data/templates/; move generate_docs.py & documentation.md
# 6. fix build_modeling_dataset.py __main__ + script workbook defaults
# 7. rewrite .gitignore per Section 6/7
# 8. add docs/methodology/artifact_governance.md, docs/stakeholder/assignment_alignment.md
# 9. rewrite README.md
# 10. pip install -r requirements.txt (streamlit); pytest -q; python -m compileall src tests
# 11. git status --ignored audit; write docs/repo_cleanup_summary.md
```

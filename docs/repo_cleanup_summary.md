# Repo Cleanup Summary

Date: 2026-06-11
Companion: [repo_cleanup_plan.md](repo_cleanup_plan.md) (full inventory and classification, written before any change).

## 1. What was changed

- **Docs reorganized** from a ~60-file flat `docs/` into purpose folders:
  `architecture/`, `adr/`, `methodology/`, `stakeholder/`, `reports/`
  (engineering phase reports), `planning/`. All `docs/...` path references in
  code, tests, scripts, and docs were rewritten (35 files updated).
- **Root decluttered**: `documentation.md` → `docs/archive/code_documentation.md`;
  `generate_docs.py` → `scripts/generate_code_documentation.py` (output now
  goes to gitignored `outputs/reports/`); the blank collection template
  moved to `data/templates/realbooks_historical_transaction_template.xlsx`
  (test path updated).
- **`.gitignore` hardened**: egg-info, mypy/ruff caches, root lint reports,
  rendered docs (`docs/**/*.{html,pdf,log}`), `data/private/`, `archive/`,
  IDE folders, credential patterns. New allowlists: `data/reference/*.{csv,json}`,
  `reports/*.md` and `reports/demo_readiness/*.md` (decision evidence is now
  trackable; CSV/figure outputs stay regenerate-only).
- **Local absolute paths removed**: `pipelines/build_modeling_dataset.py` now
  uses argparse with project-relative defaults; seed scripts default to
  `data/raw/BRRRS Calculator (1).xlsx`. No `/Users/...` paths remain (the one
  in `tests/test_audit.py` is a guard asserting their absence).
- **Governance codified**: `docs/methodology/artifact_governance.md` (artifact
  classes, canonical reports/CSVs, regeneration commands, archive/naming
  policy) and `docs/stakeholder/assignment_alignment.md` (repo ↔ assignment map).
- **README rewritten** for a new reviewer: current modeling conclusion,
  canonical-vs-experimental map, install/test/demo/regeneration instructions,
  private-data placement. The canonical estimator surface section and the
  `scripts/check_artifact_governance.py` hygiene check are included.
- **Hygiene check made git-aware**: `scripts/check_artifact_governance.py` now
  skips files git already ignores (private data is *supposed* to live locally
  in ignored folders), while staying strict outside a git work tree. Behavior
  pinned by a new test; the check now passes on a correctly laid-out clone.

## 2. What was kept

- All package code, all tests, all 17+ scripts, all reports on disk, all
  reference/template data, all ADRs and methodology docs. Modules that look
  duplicated (`data/schema.py`/`data/schemas.py`; the three `credibility.py`
  layers) are documented compatibility shims / layered designs with tests —
  kept intact. Model conclusions and promotion criteria are unchanged.

## 3. What was moved

| From | To |
|---|---|
| ~50 `docs/*.md` | `docs/{architecture,methodology,stakeholder,reports,planning}/` |
| `src/realbooks_cost_model/docs/{CREDIBILITY.md,code-audit-and-refactor-plan.md}` | `docs/methodology/` |
| `documentation.md`, `generate_docs.py` | `docs/archive/code_documentation.md`, `scripts/generate_code_documentation.py` |
| `realbooks_historical_transaction_template.xlsx` (root) | `data/templates/` |
| `K5_Investments_2023_historical_transactions.xlsx`, `BRRRS Calculator (1).xlsx` (root) | `data/raw/` (gitignored) |
| Gemini walkthrough notes PDF (root) | `data/private/` (gitignored) |
| Rendered HTML/PDF doc twins, `Code_Documentation.pdf`, superseded `current_project_status.md` | `archive/` (gitignored) |

## 4. What was deleted

Only regenerable zero-information noise: `.mypy_cache/`, all `.DS_Store`,
`src/realbooks_regional_cost_model.egg-info/`, `flake8_report.txt`,
`mypy_report.txt`, `pylint_report.txt`, `docs/repo_learning_guide.log`.

## 5. What was quarantined or ignored

- `data/raw/` — both private workbooks + raw CSV export (ignored, verified
  via `git check-ignore`).
- `data/private/` — personal meeting-notes PDF (new ignored folder).
- `archive/` — 15 rendered/superseded artifacts (new ignored folder).
- `data/processed/` — derived-from-private datasets remain local-only.
- `scripts/check_artifact_governance.py` passes: no private/generated artifact
  is in a commit-able location.

## 6. Files requiring human review

1. `archive/realbooks_day_1_summary.pdf`, `archive/realbooks_day_2_summary.pdf`
   — only copies of the day-1/2 stakeholder summaries (no markdown twin);
   consider recreating as markdown so the daily series is tracked.
2. `realbooks_claude_skills/` — two parallel formats of the same skill set;
   pick one (or move into `.claude/skills/`).
3. `pipelines/build_modeling_dataset.py` + `examples/demo_mvp_cost_estimation.py`
   — legacy raw-CSV path; decide whether to retire once the K5 pipeline fully
   replaces it.
4. Whether to add a synthetic sample under `data/sample/` for reviewers who
   lack the private workbook.
5. Nothing has been committed; staging the newly trackable docs/reports is a
   human decision.

## 7. Test results

See Section 7 status in the final assistant report for this session.
`pytest -q` and `python -m compileall src tests` were run after all moves and
edits; results are recorded below.

- `python -m compileall src tests`: PASS (all touched modules byte-compile).
- Focused suites (scope residualization, scope derivation, experimental
  candidate zones, artifact governance): PASS.
- Full `pytest -q`: cannot complete on this machine — collection fails with
  `TimeoutError: [Errno 60] Operation timed out` reading pandas binaries
  mid-import (and a resulting pandas partial-import cascade). This is the
  iCloud `fileproviderd` layer timing out under load while reading hundreds of
  files at once, **not** a code regression: the same files import fine
  individually, and the 8 AM demo command runs clean + byte-identical across
  two seed-42 runs. Re-run the full suite on a non-iCloud checkout (or with the
  repo copied to local SSD) to get a green board.

(Heads-up for future runs: this machine syncs `~/Desktop` through
`fileproviderd`; under load, imports and pip installs inside the repo can
stall for minutes. The historic ~5–7 min full-suite time comes from that.)

## 8. Remaining technical debt

- `tests/` remains flat (64 modules) — deliberate, documented choice; a
  unit/integration split would be cosmetic churn today.
- `reports/` markdown summaries are now trackable but uncommitted; the first
  commit should stage them deliberately.
- `modeling/` (legacy 3-tier blend) retirement is still gated by ADR 0001.
- `streamlit` is declared in `requirements.txt` but was missing from the local
  `.venv`; full-suite collection requires it.
- Day-1/2 summaries exist only as archived PDFs.

## 9. How this cleanup supports prompts 1–6

- **Cluster-based pricing zones / job-scope residualization**: experimental
  namespace conventions, the promotion bar, and the validation harness are
  documented and untouched; `docs/methodology/` now holds the zone/validation
  policies in one place. (Both follow-on prompts landed in this same session:
  ADR 0003 + `geo/experimental_candidate_zones.py`, ADR 0004 +
  `evaluation/scope_residualization.py`.)
- **Category gating, learned shrinkage, partial pooling, conformal bands**:
  `evaluation/statistical_validation.py` constants and
  `geo/zone_promotion_policy.py` gates are the single source of truth; report
  governance defines where their outputs land and how they're named.

## 10. Readiness for Aaron, Michael, and Olga

- `README.md` → current conclusion and canonical-vs-experimental map in the
  first screen; `docs/stakeholder/assignment_alignment.md` maps every
  assignment requirement to repo components; `docs/stakeholder/` holds all
  briefing material; the decision evidence trail (`reports/*.md`) is
  trackable; no private data, credentials, or machine paths are in
  commit-able locations. A new reviewer can orient via README →
  `docs/archive/repo_learning_guide.md` → `docs/archive/repo_architecture_map.md`
  in well under 30 minutes.

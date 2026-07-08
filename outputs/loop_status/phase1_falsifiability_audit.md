# Phase 1 — Guardrail Falsifiability Audit

Method: introduce a deliberate violation in source, run the guarding test
file, require failure, revert, require green. A guardrail that cannot fail
is not a guardrail. Working tree verified clean after each revert.

| # | Guardrail | Violation applied | Guarding tests | Result |
|---|---|---|---|---|
| 1 | Geography non-promotion | `MIN_REAL_ROWS_PER_METRO` 100 → 1 | `test_geography_promotion_policy.py` | FAILED under violation ✓ |
| 2 | Synthetic/seed vs real separation | `NON_OBSERVED_SOURCE_TYPES` dropped `"synthetic"` | `test_synthetic_separation_guardrails.py` | FAILED under violation ✓ |
| 3 | Refined-category mapping | `general_materials → repairs_maintenance` (refinement disabled for dominant block) | `test_category_refinement.py` | FAILED under violation ✓ (cycle 2) |
| 4 | Job-level table logic | `job_total_amount` sum → mean (conservation broken) | `test_job_level_table.py` | FAILED under violation ✓ |
| 5 | ZIP-Cartesian prohibition | classifier returns `zip_observed` for state-derived ZIP rows | `test_external_seed_roles.py` | FAILED under violation ✓ (cycle 2) |

Self-correction cycles used: 2 of 3 (both were tautological violations —
a constant the tests also referenced, and a duplicate dict key silently
overridden — not guardrail defects; the guardrails failed once the
violation targeted behavior).

CI: `.github/workflows/ci.yml` (install → compileall → pytest) green on
`RealBooks-Inc` and the fork at `main@56d9303` (runs verified 2026-07-08).

**Exit gate met → `REPO_STABILIZED`.**

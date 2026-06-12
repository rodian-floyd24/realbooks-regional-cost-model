---
name: realbooks-repo-orientation
description: Use when first entering, auditing, or explaining the RealBooks regional cost model repository. Helps identify project structure, current MVP state, core modules, data flow, known limitations, and what should be treated as canonical versus legacy.
---

# RealBooks Repo Orientation Skill

## Purpose

Use this skill to orient yourself in the RealBooks regional cost model repository before making changes, writing summaries, reviewing code, or preparing demo material.

The RealBooks project is a regional rehab-cost estimation MVP. Its purpose is to estimate renovation/project costs using available historical transaction data, service category, location, sparse-data fallback logic, and credibility-weighted estimates.

The project should be described as an auditable MVP unless explicit validation proves otherwise. Do not call it production-ready, statistically validated, or fully automated unless tests and documentation support that claim.

## Core Business Objective

RealBooks wants a system where a user can input:

- Location, usually ZIP code.
- Service or project category.
- Possibly property type or cost unit later.

The system should output:

- Estimated cost.
- Selected geographic level.
- Support count.
- Baseline estimate.
- Local estimate when available.
- Credibility weight.
- Confidence label.
- Warnings.
- Fallback trace or explanation.

## Canonical Modeling Philosophy

Prefer transparent, auditable estimates over black-box machine learning.

Default modeling order:

1. Validate and normalize input.
2. Check ZIP-level support.
3. If ZIP is sparse, try nearest credible ZIP.
4. If unavailable, fall back to zone.
5. Then county.
6. Then CBSA.
7. Then state.
8. Then service-category baseline.
9. Return warnings whenever broader fallback is used.

## Important Terminology

Use:

- MVP
- auditable
- credibility-weighted
- support threshold
- fallback hierarchy
- provisional zone
- validated zone candidate
- service-category baseline

Avoid overclaiming:

- Do not say "true market price."
- Do not say "validated region" unless validation tests support it.
- Do not say "AI pricing engine" unless discussing future direction.
- Do not say "production-ready" unless the repo has deployment, monitoring, tests, and data governance.

## Files to Inspect First

When orienting:

1. README.md
2. docs/
3. src/realbooks_cost_model/pricing/
4. src/realbooks_cost_model/geo/
5. src/realbooks_cost_model/models/
6. src/realbooks_cost_model/data/
7. tests/
8. reports/
9. scripts/
10. .gitignore

## Key Checks

Determine:

- Which resolver is canonical.
- Whether duplicate legacy modules exist.
- Whether data is committed in unsafe locations.
- Whether ZIP normalization is consistent.
- Whether transaction data is enriched with reference geography.
- Whether support thresholds are documented.
- Whether outputs are auditable.
- Whether test coverage matches the fallback hierarchy.
- Whether external benchmark collection is compliant and manual.
- Whether provider/listing geography is diagnostic only.

## Output Format

When asked to summarize repo state, return:

1. Current state.
2. What works.
3. What is risky.
4. What is incomplete.
5. Recommended next steps.
6. Demo-safe wording.

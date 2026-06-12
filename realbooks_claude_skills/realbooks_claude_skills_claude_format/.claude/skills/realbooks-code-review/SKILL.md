---
name: realbooks-code-review
description: Use when reviewing RealBooks Python code for correctness, architecture, maintainability, test coverage, data safety, and demo readiness.
---

# RealBooks Code Review Skill

## Purpose

Use this skill to perform rigorous code review for the RealBooks regional cost model repository.

This is not a style-only review. Focus on correctness, data contracts, model logic, leakage risk, geographic-pricing validity, and whether the code supports the stakeholder demo.

## Review Priorities

Use this priority order:

1. Correctness bugs.
2. Data-contract mismatches.
3. Geographic-pricing logic errors.
4. Leakage or compliance risk.
5. Duplicate or conflicting modules.
6. Weak tests.
7. Poor maintainability.
8. Naming/style issues.

## Must-Check Items

### Imports and Module Boundaries

Check:

- Whether imports point to canonical modules.
- Whether there are duplicate modules with similar names.
- Whether legacy modules are clearly marked.
- Whether public exports in `__init__.py` are still correct.

### Data Contracts

Check:

- Required columns.
- Optional columns.
- ZIP columns preserved as strings.
- Cost columns numeric and nonnegative.
- Date parsing.
- Service-category normalization.
- Output JSON stability.

### Geographic Pricing

Check:

- Input ZIP normalization.
- Reference ZIP normalization.
- ZIP-to-county/CBSA/state/zone enrichment.
- Support threshold logic.
- Fallback order.
- Nearest-ZIP inheritance constraints.
- Warning behavior.
- Confidence behavior.

### Credibility

Check:

- Weight formula.
- Support-count handling.
- High-CV penalty.
- Recency penalty.
- Nonnegative finite costs.
- No boolean numeric acceptance.
- Baseline/local blending.

### External Benchmark and Provider Geography

Check:

- Manual collection only unless explicitly approved.
- No scraping logic unless legally approved.
- Provider geography diagnostic only.
- Provider signals do not alter final price.
- Forbidden pricing columns are rejected.

### Tests

Require tests for:

- Happy path.
- Invalid ZIP.
- Missing ZIP.
- Sparse ZIP.
- Missing geo reference.
- Exact ZIP support.
- Nearest ZIP support.
- Zone fallback.
- County fallback.
- CBSA fallback.
- State fallback.
- Baseline fallback.
- No baseline available.
- Provider geo ignored.
- High variance.
- Stale data.
- Schema mismatch.

## Review Output Format

Use this structure:

```text
Overall judgment:
[Plain-language assessment.]

Critical issues:
1. [Issue]
   - Why it matters:
   - File/module:
   - Recommended fix:

High-priority issues:
...

Medium-priority issues:
...

Tests to add:
...

Refactor plan:
...

Demo-readiness judgment:
...
```

## Tone

Be direct. Do not overpraise. Separate what works from what is unsafe. If the model is only MVP-grade, say so.

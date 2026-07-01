# Completion Report: Florida Multi-Metro Support Scaffold

Branch: `feat/florida-multi-metro-support`

Date: 2026-07-01

## Completed

- Added governed schemas for Florida multi-metro external sources.
- Added a six-source registry covering Orlando permits, Census BPS, FDOR
  parcels, BLS OEWS, BLS PPI, and FHFA HPI.
- Marked every source as not training-observation eligible.
- Added fixture-first adapters for all six source families.
- Added a guarded optional live sample helper for Orlando open-data permits.
- Added a support-report builder with an explicit minimum-support gate.
- Added documentation and a committed Markdown support report.
- Added deterministic tests for schemas, registry guardrails, adapters, and the
  support gate.

## Current State

The branch is infrastructure and governance complete, not data-support complete.
No source currently meets the minimum Florida multi-metro support gate from
committed fixtures. This is expected because raw/live data and derived private
data are not committed.

Permit valuations remain benchmark observations only. Census, parcel, labor,
material, and HPI records remain context/index records only.

## Deferred

- No full live source downloads were committed.
- Census BPS, FDOR parcels, BLS OEWS, BLS PPI, and FHFA HPI remain fixture-only
  fetch targets pending source-specific collection review.
- Orlando permits have only a guarded optional live sample helper.
- Additional municipal permit source adapters are needed before real
  multi-metro permit support can be claimed.

## Validation

Validation completed before branch completion:

```bash
pytest -q tests/test_florida_multi_metro_*.py
# 21 passed

pytest -q
# 1043 passed, 8 skipped, 68 warnings

python -m compileall src tests scripts
# passed

python scripts/check_artifact_governance.py
# Artifact governance check passed.
```

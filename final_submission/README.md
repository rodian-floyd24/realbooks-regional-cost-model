# RealBooks final check-in package

Prepared: 2026-08-16

Presentation freeze tag: `presentation-ready-2026-08-16`

## Deliverables

- `report_RayOdian.docx` - five-page scope-first practicum report.
- `slide_RayOdian.pptx` - ten-slide final check-in presentation.
- `build/final_submission/build_report.py` - reproducible DOCX builder.
- `build/final_submission/build_deck.mjs` - reproducible PPTX builder.

The report and deck center the implemented property workflow: 56 controlled
scopes, explicit quantity and unit inputs, conservative location resolution,
versioned estimates, budget overrides, bids, contracts, change orders, and
scope-reconciled final-paid outcomes. ADRs 0016-0019 provide the governing
decision sequence.

## Verified runtime result

Command:

```bash
XDG_CACHE_HOME=/tmp/realbooks-pytest-cache \
MPLCONFIGDIR=/tmp/realbooks-mpl-cache \
pytest -q
```

Result on 2026-08-16:

```text
1520 passed, 8 skipped, 67 warnings in 2326.24s (0:38:46)
```

The repository also contains 1,252 explicitly defined test functions across
158 test modules before parametrized expansion. The runtime result above is the
authoritative execution outcome for this freeze.

Warnings were non-failing:

- one Joblib physical-core detection fallback; and
- 66 scikit-learn feature-name warnings from LightGBM validation tests.

## Controlled-pilot limitations

- Runtime ZIP-to-county coverage remains a seven-ZIP prototype.
- The official national HUD-USPS 2022 Q4 artifact is unavailable because an
  authenticated HUD bearer token was not supplied.
- Florida county-zone mappings are technically complete but await stakeholder
  approval.
- Every Florida zone multiplier remains fixed at `1.00`.
- State multipliers are provisional benchmark adjustments.
- There are zero eligible completed prospective outcomes.
- No demonstrated local accuracy advantage or competitor-superiority claim is
  authorized.

## Presentation position

Describe the repository as a governed internal planning prototype. Its current
strength is controlled scope, traceability, versioning, and evidence hygiene.
Its next milestone is production adoption and linked prospective capture, not
an additional ungrounded model.

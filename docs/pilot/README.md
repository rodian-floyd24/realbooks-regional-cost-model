# Positive-Billing Prospective Pilot

The frozen baseline is
`positive-billing-pilot-caab2afe37f66d59.v1`, backed by artifact
`caab2afe37f66d59`. Its machine-readable manifest is
`positive_billing_pilot_baseline.json`. ADR 0014 is the governing decision;
ADR 0012 continues to govern the estimator and ADR 0013 retains the
feedback-loop priority and modeling moratorium.

Validate the freeze without retraining:

```bash
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
```

The check detects artifact ID or file drift, model/calibration/feature/policy
version mismatch, training-data fingerprint drift, and any change from
geographic production weight `0.0`. An artifact change requires a new model
version, repeated governed validation, prospective comparison, explicit human
review, and a documented promotion decision.

Render the separate prospective report:

```bash
PYTHONPATH=src python scripts/run_prospective_pilot_evaluation.py
```

An eligible outcome must be linked to a request created before the outcome,
retain the immutable original point/interval and required versions, use a
controlled finalized provenance, and have explicit completion/censoring
status. Quotes and approved estimates are not final outcomes; open, canceled,
and missing outcomes are not zeros. Abstained requests remain visible for
coverage learning but are excluded from numerical-error scoring.

The genuine live store contains zero requests and zero finalized actuals after
app-test traffic was quarantined on 2026-07-23. The correct result is
`NO_PROSPECTIVE_OUTCOMES_AVAILABLE`; prospective accuracy is unknown.

Review gates are minimums, never automatic promotion:

- Data integrity: 30 eligible outcomes and 10 unique properties.
- Preliminary review: 100 eligible outcomes, 20 properties, 90 observation
  days, and 30 outcomes in any evidence tier evaluated independently.

Future outcomes are evaluated against the immutable prediction and model
version recorded when each request was created.

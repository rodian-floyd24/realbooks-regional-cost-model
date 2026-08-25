# Multi-Scope Property Estimator Architecture

Date: 2026-08-01

The property estimator composes the accepted 56-scope catalog. It does not
replace the scope estimator or alter the frozen positive-billing pilot.

```mermaid
flowchart LR
  QUICK["Quick answers"] --> BASKET["Editable controlled-scope basket"]
  DETAIL["Detailed 56-scope intake"] --> BASKET
  TAXONOMY["Construction taxonomy and confirmation"] --> BASKET
  MEDIANS["Versioned median hierarchy"] --> ENGINE["Property calculation service"]
  BASKET --> ENGINE
  ENGINE --> RESULT["Totals, contingency, planning range, warnings"]
  RESULT --> SQLITE["Immutable SQLite snapshots"]
  RESULT --> EXPORTS["Reconciled CSV and PDF"]
  RESULT --> COMPARE["Bid / estimate / actual comparison"]
  RESULT --> UNDERWRITE["Downstream flip / BRRRR summary"]
  PHOTOS["Captioned photo metadata"] --> SQLITE
  PHOTOS --> EXPORTS
```

`pricing.property_estimator` owns authoritative calculations and contracts.
Streamlit owns only input collection, session-state basket editing, and
presentation. `pricing.property_exports` owns the static PDF report.

The resolution order remains exact scope/construction/job, scope/construction,
scope, then Faster Freedom catalog. An unconfirmed geographic construction
suggestion cannot select an exact construction node. ZIP does not activate a
price multiplier. Approved broad-region factors must retain provenance.

Property square footage is read only after the policy-labeled allowance is calculated
and produces a diagnostic ratio. It never enters a scope price.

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
  BASKET --> HASH["estimate-input-fingerprint.v1"]
  HASH --> RESULT
  RESULT --> GUARD["Freshness + authorization service"]
  GUARD --> EXPORTS["On-demand CSV and in-memory PDF"]
  RESULT --> COMPARE["Bid / estimate / actual comparison"]
  RESULT --> UNDERWRITE["Downstream flip / BRRRR summary"]
  PHOTOS["Captioned photo metadata"] --> SQLITE
  PHOTOS --> EXPORTS
```

`pricing.property_estimator` owns authoritative calculations and contracts.
Streamlit owns only input collection, session-state basket editing, and
presentation. `pricing.property_exports` owns the static PDF report.

New calculations carry `estimate-input-fingerprint.v1`, the canonical payload,
SHA-256, calculation timestamp, and complete version contract. Canonical JSON
is UTF-8, key-sorted, compact, and preserves ordered lists and explicit nulls.
Governed numbers use normalized base-10 strings; ZIP values remain strings.
Derived totals, timestamps, widget state, generated IDs, and filesystem paths
are excluded. Legacy snapshots without reconstructable inputs remain readable
but unverifiable and require recalculation before downstream use.

`application.property_service` owns freshness, authorization, reconciliation,
and governed writes below Streamlit. PDF generation is explicit and in memory.

The resolution order remains exact scope/construction/job, scope/construction,
scope, then Faster Freedom catalog. An unconfirmed geographic construction
suggestion cannot select an exact construction node. ZIP does not activate a
price multiplier. Approved broad-region factors must retain provenance.

Property square footage is read only after the final allowance is calculated
and produces a diagnostic ratio. It never enters a scope price.

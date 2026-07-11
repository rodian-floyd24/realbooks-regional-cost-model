# RealBooks MVP Demo Walkthrough

## 1. Problem Framing

The current goal is a regional rehab-cost estimator where a user enters location plus item/service category and receives a defensible predicted cost or cost range.

This is an MVP foundation, not a production forecasting engine. The purpose of the demo is to show that RealBooks can ingest structured transaction-like records, preserve geography correctly, apply simple validation, and return an explainable estimate with support diagnostics. The current system should be treated as a prototype for learning and decision support, not as a final pricing authority.

## 2. What Is Already Working

The repository now demonstrates the core MVP path:

- Structured transaction ingestion using tabular rehab-cost observations.
- Schema validation for ZIP codes, source types, cost units, and nonnegative costs.
- ZIP normalization and preservation as strings, including leading zeros.
- Provisional Sarasota geography assignment from ZIP, city/county, county, or state fallback.
- Sparse-ZIP fallback logic from ZIP to candidate zone, county, state, and service-category baseline.
- Credibility-weighted estimates using explicit support counts and an engineering prior.
- Support counts so users can see how much evidence backs the estimate.
- Warnings and limitations when support is sparse or fallback is broad.
- Text and JSON outputs for demo, UI, or API-style consumption.

The demo script uses synthetic fixture data only. It does not load private raw transaction files from `data/raw/`.

## 3. K5 / Historical Transaction Progress

The K5/historical transaction work has established a practical data foundation for future estimator training:

- Curated and validated the 1,169-record working dataset.
- Reconciled it against the older approximately 1,400-row audit file.
- Added historical CSV comparison logic.
- Detects row-count deltas, schema drift, new, removed, and changed records.
- Flags weak keys and documents limitations in historical matching.

This work is important because the estimator should ultimately learn from validated RealBooks transaction history. For now, external and synthetic data should be treated as benchmark or prior information, not ground truth.

## 4. Estimator Demo

The user-facing flow is intentionally simple:

```text
ZIP + service category -> estimate + support count + fallback path + warning if sparse
```

Run the text demo from the repository root:

```bash
python examples/demo_realbooks_mvp_estimator.py
```

Run the JSON demo from the repository root:

```bash
python examples/demo_realbooks_mvp_estimator.py --json
```

The script shows three scenarios:

- A well-supported ZIP/category estimate for `34232` and `painting`.
- A sparse-ZIP fallback for `34238` and `bathroom`.
- A weak category/geography case for `34242` and `specialty_item_with_low_support`.

The JSON output is shaped for downstream UI/API use, with stable blocks for `input`, `estimate`, `support`, and `warnings`.

## 5. Geographic Validation

The project has moved from merely defining static zones toward validating legitimate pricing zones.

Current Sarasota zones are provisional. Service-category medians currently appear to remain the strongest baseline. Geography should only be promoted when it improves holdout validation. Candidate zones should be validated using ZIP, county, CBSA, support counts, and observed cost variance. Weak zones should be flagged, revised, or retired.

This means the demo should not claim that the current zones are final. The right message is that the repository now has the machinery to test whether a geographic grouping deserves to influence pricing.

## 6. Recommended Next Steps

1. Harden evaluation metrics.
2. Build a repeatable baseline evaluation runner.
3. Continue K5/RealBooks transaction ingestion.
4. Strengthen ZIP/county/CBSA validation.
5. Delay dynamic clustering until there is enough transaction support.
6. Keep external data compliant and diagnostic unless approved.

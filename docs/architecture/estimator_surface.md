# Estimator Surface

Date: 2026-08-18

The current candidate is one canonical source-aware pricing table, one governed
target-aware estimator artifact, and one fail-closed calculator. The older
property and positive-billing surfaces below remain frozen references while the
candidate is evaluated; Insurance, Faster Freedom, K5, and RealBooks are not
separate competing applications.

## Unified pricing candidate

```text
Insurance + Faster Freedom + K5 + RealBooks
  -> canonical-pricing-evidence.v1
  -> role / grain / unit / scope / leakage governance
  -> unified-source-aware-pricing-hierarchy.v2
     (internal compatibility heads)
  -> app/unified_pricing_calculator.py
```

The calculator accepts only target partitions represented by the exact model
artifact and exact canonical-table fingerprint. It has no legacy, synthetic, or
geographic fallback. Source and geography fields are lineage, not prediction
features. Run it locally with:

```bash
export REALBOOKS_PRICING_ASSET_MODE=private_local
python scripts/run_unified_pricing_app.py -- --server.headless true
```

This is an internal candidate, not a production-promoted quote engine or an
accuracy claim. See `docs/architecture/unified_pricing_estimator.md`.

## Frozen multi-scope property reference

The Streamlit app opens on a property basket composed from the Faster Freedom
scope catalog:

```text
PropertyEstimateInput
  -> load_scope_catalog
  -> load SHA-verified median artifact (or explicit catalog fallback)
  -> confirm construction only from user-supplied information
  -> resolve each line through exact / subcategory / scope / catalog hierarchy
  -> calculate contingency once and reconcile category/property totals
  -> PropertyEstimate
  -> immutable snapshot and optional prospective operational record
```

Historical, external, synthetic, operational, and catalog rows may contribute
to a starting median while retaining their source roles. Operational rows must
be reviewed, accounting-resolved, unit-comparable line outcomes. The separate
`estimate_scope_cost` function remains a single-scope compatibility surface and
shares the explicit construction-confirmation and missingness invariant.

This path is an internal planning allowance, not a calibrated predictive model
or a customer quote.

## Frozen observed-billing reference

The stable service boundary is:

```python
from realbooks_cost_model.serving import EstimateRequest, serve_estimate
```

The Streamlit comparison mode uses
`realbooks_cost_model.serving.estimate_service.serve_and_capture`, which calls
the same service and then appends exactly one validated request record.

For `individual_expense`, the service loads the frozen
`positive_billing_estimator` artifact and applies the governed evidence-tier
serving policy:

```text
EstimateRequest
  -> serve_estimate
  -> PositiveBillingEstimator.predict(category, subcategory)
  -> apply_positive_billing_serving_policy
  -> EstimateResponse
```

Only `service_category` and `sub_category` affect the point estimate.
Geography is diagnostic with production weight `0.0`.

## Surface classification

| Layer | Module | Status | Used for |
|---|---|---|---|
| Canonical pricing table | `pricing.canonical_evidence` | **Unified candidate input** | Source-aware roles, financial grains, units, scope identity, eligibility, and dispositions |
| Unified estimator | `training.unified_pricing` | **Unified internal candidate** | One artifact with target-aware, unit-preserving heads and source/family weighting |
| Unified calculator | `app/unified_pricing_calculator.py` | **Unified internal candidate** | Exact hash validation, supported-head pricing, and fail-closed abstention |
| Scope catalog | `pricing.scope_catalog` | Frozen planning reference | Predefined scope prior, quantity normalization, feedback weighting, anomaly review |
| Scope catalog reference | `data/reference/faster_freedom_scope_catalog.csv` | Superseded source reference | Versioned components, action, labor trade, material, unit, price, and lineage |
| CPI catalog reference | `data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv` | **Unified candidate prior** | Approved June 2026 CPI restatement in native Faster Freedom namespace |
| Scope geography profiles | `data/reference/scope_geography_profiles.csv` | **Current static prior** | State and Florida-metro benchmark initialization; no ZIP-level learning |
| Scope evidence products | `pricing.scope_evidence` | **Current descriptive support** | RealBooks old-taxonomy proxy aggregates and exact-schema synthetic scenarios, both dynamic weight zero |
| Service contract | `serving.estimate_service` | **Frozen pilot** | Request validation, grain routing, response contract, capture |
| Positive-billing estimator | `pricing.positive_billing_estimator` | **Frozen pilot** | Category/subcategory partial pooling and paired conformal interval |
| Serving policy | `pricing.serving_policy` | **Current** | Evidence-tier presentation and global abstention |
| Pilot governance | `governance.pilot_baseline` | **Current** | Artifact/version/feature/zero-geography drift checks |
| Project/recurring router | `serving.estimate_service._job_grain_response` | Descriptive | Episode summaries with manual review; not validated predictions |
| Geographic resolver | `pricing.resolve_price_for_location` | Legacy/research compatibility | Geographic fallback studies and older callers; not the current Streamlit estimator |
| Baseline models | `models/` | Diagnostic/evaluation | Benchmark reports |
| Legacy grouped prototype | `modeling/` | Legacy | Compatibility only |
| Candidate geography/external mechanisms | `geo/`, `external/`, `features/`, `evaluation/` | Experimental | Governed research with production weights zero |
| Synthetic data | `synthetic/`, `data/synthetic/` | Scenario prior | Stress/cold-start studies; never prospective evidence |

## Frozen pilot contract

- artifact: `caab2afe37f66d59`;
- pilot: `positive-billing-pilot-caab2afe37f66d59.v1`;
- model: `positive-billing-partial-pool.v2`;
- calibrator: `positive-billing-log-split-conformal.v2`;
- official features: category and subcategory;
- geography weight: `0.0`.

Validate the boundary without retraining:

```bash
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
```

## Product behavior

Supported and sparse recognized subcategories receive numerical responses
with different product statuses. A known parent with an unknown child receives
an explicit category-level estimate. An unknown parent produces
`ABSTAIN_INSUFFICIENT_EVIDENCE` with no validated point or interval.

Every numerical response includes support, pooling, interval severity,
fallback trace, versions, decision guidance, and zero-weight geography
diagnostics. It is an internal planning response, not a customer quote.

## Promotion boundary

Legacy and research modules do not become production merely because they exist.
Any replacement requires:

1. correct request-time features;
2. training-only feature construction and support counts;
3. property-held-out and future-time improvement;
4. no material tail-risk or calibration regression;
5. offline-to-service artifact equivalence;
6. prospective evidence when new intake fields are used; and
7. an explicit recorded human promotion decision or new ADR.

ADR 0012 defines the scientific billing estimator, ADR 0013 the modeling
moratorium, ADR 0014 billing-pilot serving and prospective gates, ADR 0015 the
external/geographic research foundation, and ADR 0016 the predefined scope
catalog and operational credibility loop. ADR 0017 defines the scope-catalog
static geography, aggregate evidence, and same-market dynamic transition.

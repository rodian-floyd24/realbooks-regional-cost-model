# Repository Learning Guide

This guide follows the code that runs today. Start with the serving path, then
move outward to data capture, evaluation, geography/external research, and
legacy compatibility.

## Mental model

The repository has four distinct lanes:

1. **Serve an internal planning response.** A category/subcategory hierarchy
   returns an evidence-tiered point and calibrated interval or abstains.
2. **Capture request-time lineage and later outcomes.** Predictions remain
   immutable; documented outcomes enrich the original request.
3. **Evaluate honestly.** Retrospective hard splits and prospective outcomes
   remain separate.
4. **Research future features.** Geography, external data, and richer scope are
   tested under leakage-safe governance and have no current production weight.

The current target is the cost of a positive billing event conditional on a
recorded event and controlled category/subcategory. It is not event occurrence,
full-project cost, or a customer quote.

## Follow one estimate

The Streamlit interface begins in
[`app/demo_streamlit_app.py`](../app/demo_streamlit_app.py).

```text
Streamlit form
  -> EstimateRequest + JobContext
  -> serving.estimate_service.serve_and_capture
  -> serving.estimate_service.serve_estimate
  -> pricing.positive_billing_estimator
  -> pricing.serving_policy
  -> EstimateResponse
  -> data.estimate_requests.EstimateRequestStore
```

Important files:

| File | Why it matters |
|---|---|
| `serving/estimate_service.py` | Validates input, routes estimate grain, builds the response contract, and captures requests |
| `pricing/positive_billing_estimator.py` | Loads/fits the category/subcategory partial-pooling estimator and paired conformal calibrator |
| `pricing/serving_policy.py` | Maps evidence tiers to estimate, low-confidence, category fallback, or abstention behavior |
| `pricing/interval_utility.py` | Labels interval width as `NORMAL`, `BROAD`, or `VERY_BROAD` without changing endpoints |
| `governance/pilot_baseline.py` | Verifies the frozen artifact, versions, feature contract, and zero geography weight |
| `data/estimate_requests.py` | Stores immutable predictions and atomic, idempotent outcome updates |

For individual expenses, only `service_category` and `sub_category` affect the
point estimate. ZIP is diagnostic. Quantity/unit, work action, composition,
room/system, finish tier, and property/project IDs are collected for
interpretation, linkage, and future evaluation.

Project/task and recurring-service selections use descriptive episode
summaries. They require manual review and must not be described as validated
predictive models.

## Evidence routing

The serialized artifact supplies support metadata:

```text
recognized subcategory with >=30 events -> supported_subcategory
recognized sparse subcategory           -> partially_pooled_subcategory
known parent, missing/unseen child       -> parent_category_fallback
unseen parent                            -> global_fallback -> abstain
```

Global fallback returns no validated point or predictive interval. A retained
global historical median is a separate descriptive reference.

## Follow one outcome

The private live store is
`outputs/estimate_requests/estimate_requests.csv`. It is ignored by Git.

```text
immutable served request
  -> operator selects the exact request ID
  -> controlled workflow state and evidence provenance
  -> EstimateOutcomeUpdate validation
  -> atomic current-state CSV replacement
  -> append-only private correction ledger
  -> prospective eligibility and metrics
```

Quotes and approved estimates remain pre-completion evidence. Final paid,
invoice, receipt, user-entered actual, and other documented actuals remain
distinct. Canceled, not-performed, lost, open, and unknown requests never
become zero-cost outcomes.

The outcome implementation lives in:

- `data/estimate_requests.py`
- `evaluation/prospective_pilot.py`
- `evaluation/operational_readiness.py`
- `scripts/report_operational_feedback_lane.py`

## Frozen pilot

The current baseline is:

- artifact `caab2afe37f66d59`;
- pilot `positive-billing-pilot-caab2afe37f66d59.v1`;
- model `positive-billing-partial-pool.v2`;
- calibrator `positive-billing-log-split-conformal.v2`;
- request features `service_category` and `sub_category`;
- geographic production weight `0.0`.

Validate it without fitting or changing anything:

```bash
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
```

## Evaluation lanes

### Retrospective

`evaluation/positive_billing_validation.py` and related research modules use
property-held-out, future-time, and diagnostic ZIP-held-out splits.
Hyperparameters, support counts, transformations, and calibration must be
constructed within training data. Candidate promotion additionally requires
tail-risk and calibration safety plus explicit human approval.

### Prospective

`evaluation/prospective_pilot.py` scores only genuine requests with eligible
finalized outcomes and complete immutable lineage. It never substitutes
retrospective rows when prospective data is missing.

```bash
PYTHONPATH=src python scripts/run_prospective_pilot_evaluation.py
```

ADR 0014 review gates are minimum eligibility conditions, not promotion:

- 30 eligible outcomes and 10 properties for data-integrity review;
- 100 outcomes, 20 properties, 90 days, and 30 outcomes in an independently
  reviewed tier for preliminary review.

## Geography and external data

Geography has production weight `0.0`.

The research foundation is split into:

| Path | Responsibility |
|---|---|
| `geo/identity.py` | Stable geographic codes, crosswalk vintages, and weighted ZIP membership |
| `geo/enrichment.py` and `geo/providers/` | Optional property/location context with warnings-not-exceptions behavior |
| `external/bitemporal.py` | Reference time, release time, ingestion time, revision state, role, and missingness |
| `external/official_adapter.py` | Official-source normalization exercised by offline fixtures |
| `features/geography_mechanisms.py` | Research-only mechanism construction with missingness preserved |
| `GEOGRAPHY_EXTERNAL_EXPERIMENT_PROTOCOL.md` | Required historical-as-of and grouped validation rules |

External benchmark values are not RealBooks transaction truth. A 2026 value
cannot enter a 2023 historical prediction unless the analysis is explicitly a
separate current-dollar restatement.

## Legacy and compatibility code

`pricing.resolve_price_for_location` and the geographic fallback resolver
remain for compatibility and geographic research. They are not the estimator
used by the current Streamlit service.

Other fenced layers include:

- `models/`: baseline and diagnostic models;
- `modeling/`: legacy grouped-median compatibility;
- candidate zone and clustering modules: experimental;
- LightGBM/PCA/PCR/PLS/resampling scripts: challenger research;
- synthetic data: scenario priors and stress tests only.

Do not route new product behavior through those layers without a governed
promotion decision.

## Common workflows

Setup:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Safe isolated demo:

```bash
REALBOOKS_ESTIMATE_REQUEST_STORE=/tmp/realbooks_demo_requests.csv \
  streamlit run app/demo_streamlit_app.py
```

Operational reports:

```bash
PYTHONPATH=src python scripts/report_operational_feedback_lane.py \
  --as-of 2026-07-23
```

Verification:

```bash
pytest -q
python -m compileall src tests
python scripts/check_artifact_governance.py
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
```

## Where new work belongs

| Change | Start here |
|---|---|
| Request or response contract | `serving/estimate_service.py` |
| Current estimator behavior | `pricing/positive_billing_estimator.py` and `pricing/serving_policy.py` |
| Streamlit presentation | `app/demo_streamlit_app.py` |
| Outcome schema/update behavior | `data/estimate_requests.py` |
| Property/project identity | `data/linkage.py` |
| Prospective metrics/readiness | `evaluation/prospective_pilot.py`, `evaluation/operational_readiness.py` |
| External feature source | `external/` plus bitemporal contract tests |
| Geographic identity/context | `geo/` |
| Promotion decision | `docs/adr/` and `docs/EVALUATION_PROTOCOL.md` |

## Guardrails

- Preserve ZIP codes as strings.
- Do not commit private stores, raw client data, credentials, addresses,
  invoices, receipts, or notes.
- Keep request-time and later-confirmed scope separate.
- Keep retrospective and prospective evidence separate.
- Treat fixtures, synthetic rows, permits, and benchmarks according to their
  governed roles.
- Do not activate geography or a challenger without hard-split evidence and an
  explicit human decision.

See [`../AGENTS.md`](../AGENTS.md) for the complete project policy.

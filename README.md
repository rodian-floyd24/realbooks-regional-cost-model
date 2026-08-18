# RealBooks Regional Cost Model

Internal decision-support prototype with two intentionally separate planning
lanes:

1. a predefined Faster Freedom scope catalog for component-level allowances
   and transparent operational feedback; and
2. the frozen positive-billing pilot for estimating the cost of a recorded
   rehab billing event from controlled RealBooks category/subcategory data.

This is not a customer-facing quote engine. It does not predict whether work
will occur or when it will occur. Scope-catalog totals are planning allowances,
not contractor quotes or validated production accuracy. Nearby geography has
no separate ZIP-level price effect. The scope-catalog lane uses versioned
state and broad Florida-market benchmark priors for static initialization;
these are not observed geographic effects.

## Authoritative costbook and production-schema lane

The hash-pinned Insurance 2026 Q2 workbook supplied and authorized by Aaron is
a third, deliberately separate lane. It is authoritative RealBooks costbook
truth for governed base unit-cost/component training and approved reporting
calculations. It is not an observed bid, transaction, invoice, or final-paid
outcome, and it contains no geographic evidence. Its adapter preserves every
source row, applies explicit eligibility/quarantine gates, prevents duplicate-
family leakage and source-volume domination, and retains workbook-row lineage.
The governed roles are separately recorded as
`authoritative_costbook_training_truth` and
`authoritative_reporting_costbook`.

Aaron's data-model reference is the canonical production contract. The local
transport adapter validates `Project → RehabCalculation →
RehabCalculationItem` plus Asset, RehabRegion, RehabCategory, and
RehabProperty relationships without redefining the production ORM. Historical
`RehabCalculationItem.typical_cost` is always `system_allowance`. See
[`docs/architecture/realbooks_rehab_integration.md`](docs/architecture/realbooks_rehab_integration.md),
[`docs/methodology/insurance_costbook_training.md`](docs/methodology/insurance_costbook_training.md),
and [ADR 0020](docs/adr/0020-authoritative-insurance-costbook-and-realbooks-rehab-adapter.md).

## Current planning surfaces

The default Streamlit surface is now a multi-scope property estimator. Quick
mode proposes a visible controlled-scope basket; detailed mode exposes all 56
scopes and the construction taxonomy. Both use the same property calculation
contract, immutable local snapshots, and reconciled CSV/PDF exports. See
[`docs/PROPERTY_ESTIMATOR_WORKFLOW.md`](docs/PROPERTY_ESTIMATOR_WORKFLOW.md).

The Streamlit interface opens on the predefined scope catalog implemented by
ADR 0016. Its versioned reference contains 56 reusable scopes extracted from
the Faster Freedom workbook with component, action, labor trade, material
class, quantity basis, unit, static price, and workbook lineage.

ADR 0018 adds explicit construction subcategories and controlled job types.
Geography proposes applicable construction defaults (for example, Florida
stucco versus other regional wall systems) before price resolution. Starting
prices use the exact scope/subcategory/job median when available, then fall
back to scope/subcategory, scope, and finally the Faster Freedom catalog price.
Each median exposes row count, P10/P90, source composition, and mapping
confidence.

The current property estimator is governed as `property-product-contract.v4`
for prospective evaluation. Operational use follows an append-only estimate →
user budget → bid → approved contract → change-order/final outcome sequence
with stable property/project identifiers and explicit version lineage.
Ambiguous bid lump sums remain unmapped, and approved scope growth is separated
from original-scope pricing error. See
[`docs/OPERATIONAL_ACCURACY_LOOP.md`](docs/OPERATIONAL_ACCURACY_LOOP.md),
[the August 5 check-in alignment review](docs/reports/checkin_alignment_2026-08-05.md),
and [ADR 0019](docs/adr/0019-frozen-product-contract-and-operational-learning.md).
No prospective accuracy or competitor-superiority claim is made.

The catalog price is a `static_catalog_prior`. Eligible finalized outcomes
from the exact scope and broad market gradually replace its static geographic
weight through:

```text
observed_weight = n_eff / (n_eff + 25)
```

Paid and invoice evidence has the highest weight. Quotes are supplementary;
manual adjustments have weight `0.10` and are capped. Synthetic, fixture,
unlinked, invalid, and unreviewed anomalous evidence has zero influence.

Every scope also has two explicitly non-learning evidence summaries:

- a historical RealBooks category/subcategory proxy aggregate with count,
  total, mean, median, P10/P90, property count, ZIP count, and match level; and
- exact-schema synthetic scenarios spanning all 56 scopes and 55 broad
  geography profiles.

Historical rows predate `scope_id`, so the proxies are descriptive and may be
shared across scopes. Synthetic rows are simulation only. Both have dynamic
weight fixed at zero.

The observed-billing comparison mode retains the frozen pilot:

The Streamlit demo and service layer use the frozen positive-billing pilot:

| Contract | Current value |
|---|---|
| Artifact | `caab2afe37f66d59` |
| Pilot | `positive-billing-pilot-caab2afe37f66d59.v1` |
| Point model | `positive-billing-partial-pool.v2` |
| Calibration | `positive-billing-log-split-conformal.v2` |
| Official predictors | `service_category`, `sub_category` |
| Geography weight | `0.0` |
| Response schema | `5.0.0` |

The estimator is a transparent category/subcategory median hierarchy with
training-selected partial pooling and a paired 90% split-conformal interval.
Identical controlled scope receives the same point estimate and interval for
every ZIP; only diagnostic geographic metadata may differ.

**Administrative crosswalk consistency is not pricing validation.** Geographic
identity checks can verify that ZIP, county, metro, and state fields agree;
they cannot establish a geographic cost effect or authorize geographic
adjustment.

Serving behavior is evidence-tiered:

| Evidence tier | Product behavior |
|---|---|
| `supported_subcategory` | `PLANNING_ESTIMATE_AVAILABLE` |
| `partially_pooled_subcategory` | `LOW_CONFIDENCE_PLANNING_ESTIMATE` |
| `parent_category_fallback` | `CATEGORY_LEVEL_PLANNING_ESTIMATE` |
| `global_fallback` | `ABSTAIN_INSUFFICIENT_EVIDENCE`; no validated point or interval |

Historical P10-P90 values are displayed separately from the calibrated
predictive interval. A global historical median, when shown, is descriptive
evidence—not a validated estimate.

## Start here

| If you want to… | Read or run |
|---|---|
| Understand what is live today | [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) |
| Understand model behavior and limitations | [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) |
| Demo the interface | [`docs/MVP_DEMO_GUIDE.md`](docs/MVP_DEMO_GUIDE.md) |
| Learn the codebase | [`docs/REPO_LEARNING_GUIDE.md`](docs/REPO_LEARNING_GUIDE.md) |
| See the serving boundary | [`docs/architecture/estimator_surface.md`](docs/architecture/estimator_surface.md) |
| Understand outcome collection | [`docs/OPERATIONAL_FEEDBACK_AND_RESEARCH_READINESS.md`](docs/OPERATIONAL_FEEDBACK_AND_RESEARCH_READINESS.md) |
| Understand the scope catalog and stack | [`docs/architecture/scope_catalog_feedback_architecture.md`](docs/architecture/scope_catalog_feedback_architecture.md) |
| Generate large synthetic research data | [`docs/methodology/empirical_synthetic_training_data.md`](docs/methodology/empirical_synthetic_training_data.md) |
| Train the future-state synthetic research suite | [`docs/methodology/synthetic_research_estimator_suite.md`](docs/methodology/synthetic_research_estimator_suite.md) |
| Review the July 27 research update | [`docs/presentations/RealBooks_Progress_Update_2026-07-27.pptx`](docs/presentations/RealBooks_Progress_Update_2026-07-27.pptx) |
| Review evaluation and promotion rules | [`docs/EVALUATION_PROTOCOL.md`](docs/EVALUATION_PROTOCOL.md) |
| Review binding decisions | [`docs/adr/`](docs/adr/) |
| Rebuild the authorized costbook tables | [`docs/methodology/insurance_costbook_training.md`](docs/methodology/insurance_costbook_training.md) |
| Integrate canonical RealBooks rehab exports | [`docs/architecture/realbooks_rehab_integration.md`](docs/architecture/realbooks_rehab_integration.md) |

The governing decisions for the current pilot are:

- ADR 0012: scientific target and transparent estimator.
- ADR 0013: feedback-loop priority and modeling moratorium.
- ADR 0014: evidence-tier serving, abstention, and prospective review gates.
- ADR 0015: bitemporal external features and stable geographic identity.
- ADR 0016: predefined scope catalog, credibility feedback, and anomaly review.
- ADR 0017: static broad-geography priors, scope evidence, and dynamic transition.
- ADR 0018: construction taxonomy and all-source median hierarchy.
- ADR 0019: frozen property contract and prospective operational learning.
- ADR 0020: authorized Insurance costbook and canonical RealBooks rehab adapter.

## Quickstart

Python 3.11 or newer is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Validate the frozen artifact without retraining:

```bash
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
```

Inspect or estimate the predefined scope catalog:

```bash
python scripts/estimate_scope_catalog.py --list
python scripts/estimate_scope_catalog.py \
  --scope-id kitchen__full_replacement \
  --quantity 1
```

When the authorized local workbook changes, regenerate and verify the curated
reference:

```bash
python scripts/build_faster_freedom_scope_catalog.py
python scripts/build_faster_freedom_scope_catalog.py --check
python scripts/build_scope_evidence_products.py
python scripts/build_scope_evidence_products.py --check
PYTHONPATH=src python scripts/build_construction_price_medians.py \
  --artifact-version construction-price-medians.v2 \
  --promotion-record outputs/property_operations/approved_median_promotion.json
```

Run the Streamlit demo with an isolated request store so demonstrations do not
enter the genuine prospective lane:

```bash
REALBOOKS_ESTIMATE_REQUEST_STORE=/tmp/realbooks_demo_requests.csv \
REALBOOKS_PROPERTY_ESTIMATE_STORE=/tmp/realbooks_property_estimates.sqlite \
REALBOOKS_OPERATIONAL_LEARNING_STORE=/tmp/realbooks_demo_property_operations.sqlite \
  streamlit run app/demo_streamlit_app.py
```

The default scope-catalog mode works from the tracked reference file and does
not require private transaction data. The observed-billing pilot loads the
first available transaction file from:

1. `outputs/canonical_expenses/transactions.csv`
2. `data/processed/k5_2023_with_purchase_channel.csv`
3. `data/processed/k5_2023_historical_transactions_cleaned.csv`

Those files are private or generated and are intentionally not supplied by the
GitHub repository. To rebuild the cleaned K5 fallback locally, place the
authorized private workbook under `data/raw/` and run:

```bash
python scripts/prepare_k5_historical_transactions.py \
  --input data/raw/K5_Investments_2023_historical_transactions.xlsx \
  --output data/processed/k5_2023_historical_transactions_cleaned.csv \
  --report reports/k5_2023_data_quality_summary.md
```

Never commit the source workbook or generated private transaction files.

Validate the tracked inventory without either private source:

```bash
python scripts/build_data_snapshot.py --check
```

With the authorized Insurance workbook available locally, build private
canonical and quarantine tables using the exact CLI documented by
`python scripts/build_insurance_costbook_training.py --help`. With an
authorized canonical RealBooks export, run
`python scripts/reconcile_realbooks_rehab_export.py --help`. Both commands fail
closed with clear messages when private inputs are absent; generated row-level
outputs stay ignored.

## Operational feedback lane

The default live request store is
`outputs/estimate_requests/estimate_requests.csv`. Every genuine served
request retains its immutable prediction, interval, evidence tier, artifact
and policy versions, request-time scope, and zero geography weight. Later
outcomes update that request atomically and append to a private correction
ledger.

Scope-catalog requests use the same immutable request IDs and audited outcome
updates. The catalog feedback adapter normalizes costs to the selected scope
unit, applies explicit evidence weights, and creates a human-review queue for
extreme prior ratios, robust peer outliers, unit mismatches, invalid quantities,
or missing stable linkage.

Quotes and approved estimates are not final costs. Prospective scoring requires
a completed request with controlled invoice, receipt, final-paid, or other
eligible documented actual provenance.

Generate privacy-safe aggregate reports:

```bash
PYTHONPATH=src python scripts/report_operational_feedback_lane.py \
  --as-of 2026-07-23
```

Render the separate prospective report:

```bash
PYTHONPATH=src python scripts/run_prospective_pilot_evaluation.py
```

As of 2026-07-23, the genuine live store is empty after app-test traffic was
quarantined locally. The operational queue therefore has 0 genuine requests,
0 eligible finalized outcomes, and challenger status `NOT_READY`. The generated
aggregate sources of truth are:

- [`reports/operational_feedback_lane_audit.md`](reports/operational_feedback_lane_audit.md)
- [`reports/outcome_followup_queue.md`](reports/outcome_followup_queue.md)
- [`reports/prospective_performance.md`](reports/prospective_performance.md)
- [`reports/challenger_reevaluation_readiness.md`](reports/challenger_reevaluation_readiness.md)

Review gates permit investigation; they never authorize automatic retraining:

- Data-integrity review: 30 eligible outcomes and 10 unique properties.
- Preliminary review: 100 eligible outcomes, 20 properties, 90 days, and at
  least 30 outcomes in any independently evaluated evidence tier.
- Any model change still requires hard-split validation and an explicit human
  promotion decision.

## Repository map

| Path | Responsibility |
|---|---|
| `app/` | Streamlit interface; defaults to the scope catalog and retains the frozen billing-pilot mode |
| `artifacts/` | Frozen serialized estimator used by the pilot |
| `src/realbooks_cost_model/serving/` | Request/response contracts, grain routing, decision guidance, and capture |
| `src/realbooks_cost_model/pricing/positive_billing_estimator.py` | Current category/subcategory point model and calibrator |
| `src/realbooks_cost_model/pricing/property_estimator.py` | Default multi-scope hierarchy, contingency, persistence, and export contract |
| `src/realbooks_cost_model/pricing/scope_catalog.py` | Controlled catalog, single-scope compatibility, feedback weighting, and anomaly gate |
| `src/realbooks_cost_model/pricing/scope_evidence.py` | Broad-market static priors, descriptive RealBooks proxy aggregates, and exact-schema synthetic scenarios |
| `src/realbooks_cost_model/pricing/serving_policy.py` | Evidence-tier product behavior and global abstention |
| `src/realbooks_cost_model/data/` | Request store, schemas, validation, provenance, and property/project linkage |
| `src/realbooks_cost_model/evaluation/` | Retrospective validation, prospective monitoring, and readiness gates |
| `src/realbooks_cost_model/geo/` | Geographic identity, enrichment, and research-only diagnostics |
| `src/realbooks_cost_model/external/` | Provenance-stamped, bitemporal external-feature research foundation |
| `src/realbooks_cost_model/synthetic/` | Governed prior-driven scenarios and empirical research simulators |
| `scripts/` | Reproducible CLIs for validation, reports, audits, and research |
| `tests/` | Deterministic behavior and governance checks |
| `docs/adr/` | Accepted and proposed architecture decisions |
| `docs/presentations/` | Dated internal meeting decks with simulation and governance boundaries |
| `reports/` | Aggregate decision evidence; never raw private request details |
| `data/reference/` | Stable, nonprivate reference files and offline fixtures |
| `data/raw/`, `data/processed/`, `outputs/` | Private or generated local lanes; ignored by Git |

### Current, descriptive, and legacy surfaces

- **Default planning surface:** `pricing.property_estimator.calculate_property_estimate`;
  multi-scope hierarchy resolution with immutable property snapshots.
- **Single-scope compatibility:** `pricing.scope_catalog.estimate_scope_cost`;
  governed feedback with explicit construction confirmation.
- **Frozen observed-billing pilot:** `serving.estimate_service.serve_estimate`
  and `serve_and_capture`, backed by `pricing.positive_billing_estimator`.
- **Descriptive grain routing:** project/task and recurring-service selections
  summarize derived episodes and require manual review; they are not validated
  predictive models.
- **Legacy geographic resolver:** `pricing.resolve_price_for_location` remains
  for compatibility and geographic research. It is not the current Streamlit
  production estimator.
- **Research-only:** candidate geography, external mechanisms, PCA, Ridge,
  PCR, PLS, LightGBM, resampling challengers, synthetic training arms, and the
  operational-synthetic multi-grain estimator suite.

## Data roles

| Data | Governed role |
|---|---|
| Faster Freedom scope catalog | `static_catalog_prior`; initial allowance, never observed truth |
| Historical RealBooks scope proxies | Descriptive category/subcategory aggregates; never direct `scope_id` support |
| RealBooks finalized transactions | Preferred observed cost labels |
| Quotes and approved estimates | Supplementary pre-completion evidence |
| Public cost guides and scraped prices | `benchmark_prior`, never transaction truth |
| Permits | Benchmark/context unless explicitly promoted |
| Scope-catalog broad geography | Static benchmark prior that initializes catalog price; ZIPs within a profile are invariant |
| Frozen-pilot geography and external market data | Diagnostic/research features with production weight zero |
| Synthetic rows | Scenario priors, pipeline/model experiments, and stress tests; never real support, default production training, evaluation truth, or prospective outcomes |
| App fixtures and demo requests | Isolated test data; never prospective evidence |

ZIP codes are strings and must retain leading zeros. External observations must
retain source URL, retrieval/release dates, vintage, role, and missingness.
Historical experiments may use only information available as of each request
time.

## Model moratorium

Do not tune or promote new production models merely because the algorithms are
available. ADR 0013 keeps high-capacity ML, automatic geographic adjustment,
project-total ML, and occurrence modeling out of production until the
prospective lane has materially better outcome, scope, linkage, property,
market, and time coverage. The deterministic ADR 0016 catalog policy is not an
ML promotion and does not replace the frozen billing pilot.

External and geographic research may continue only inside the governed,
historical-as-of protocol. All such production coefficients remain `0.0`.

Large empirical synthetic data may also be generated locally for pipeline and
model-development experiments. It remains derived private data and is excluded
from Git. Experiments intended to compare with the governed billing-event
baseline use held-out real evaluation. The separate operational-synthetic
future-state suite uses property/project-disjoint synthetic evaluation and
labels every result as simulation-based. See
[`docs/methodology/empirical_synthetic_training_data.md`](docs/methodology/empirical_synthetic_training_data.md).

For operational schema and interface preparation, generate a relational
synthetic population with stable project/job/line identifiers, quantities and
units, work actions, labor/material components, physical scope, finish tiers,
quote/invoice/payment states, dates, change orders, and intentional
large-quoted-project sampling:

```bash
python scripts/generate_operational_rehab_synthetic_data.py
PYTHONPATH=src python scripts/train_synthetic_research_estimators.py
PYTHONPATH=src python scripts/check_synthetic_research_estimators.py
streamlit run app/research_synthetic_streamlit_app.py
```

The files remain ignored under `outputs/synthetic/rehab_operations_v1/` and are
never RealBooks truth. The live replacement contract and public-source field
map are documented in
[`docs/data_contracts/rehab_operational_outcomes_contract.md`](docs/data_contracts/rehab_operational_outcomes_contract.md)
and
[`data/reference/rehab_operational_source_catalog.csv`](data/reference/rehab_operational_source_catalog.csv).
The active modeling architecture and genuine-data replacement path are in
[`docs/methodology/synthetic_research_estimator_suite.md`](docs/methodology/synthetic_research_estimator_suite.md).

## Verification

Run before review:

```bash
pytest -q
python -m compileall src tests
python scripts/check_artifact_governance.py
PYTHONPATH=src python scripts/validate_positive_billing_pilot_baseline.py
git diff --check
```

The default test suite is offline. Live provider checks are opt-in and must
respect public-source terms:

```bash
REALBOOKS_LIVE_TESTS=1 pytest tests/test_live_geo_providers.py
```

## Privacy and Git hygiene

- Never commit credentials, `.env`, private workbooks, addresses, invoices,
  receipts, raw notes, or the live estimate-request store.
- Keep private source files under `data/raw/` or another ignored private lane.
- Keep generated private outputs under `outputs/`.
- Commit only aggregate, privacy-safe reports.
- Preserve ZIP codes as strings.
- Run `python scripts/check_artifact_governance.py` before staging.

See [`AGENTS.md`](AGENTS.md) for the full development and data policy.

# RealBooks Regional Cost Model

This repository now has one canonical, source-aware pricing architecture.
Insurance, Faster Freedom, K5, and RealBooks are evidence sources—not separate
competing applications. One canonical table retains their authority, financial
stage, native grain, unit, scope namespace, eligibility, and disposition. One
governed estimator artifact uses target-aware heads where amounts are not
scientifically interchangeable.

The governed local cohort contains 13,520 source records expanded to 53,079
target-aware evidence rows. The estimator firewall admits 19,449 and retains
33,630 as explicit exclusions:

| Source | Source rows | Evidence rows | Governed use |
|---|---:|---:|---|
| Insurance 2026 Q2 | 11,649 | 51,208 | Authoritative unit/component/crew targets after row gates |
| Faster Freedom | 56 | 56 | CPI-adjusted native-namespace prior anchors |
| K5 | 1,202 | 1,202 | Historical transaction and line-item totals in native heads |
| RealBooks | 613 | 613 | `system_allowance` calibration candidates; currently zero eligible |

The model never pools transaction totals, unit costs, component costs, and
system allowances into one label. Raw `source_system`, `source_role`, and
`authority` control governance and weighting but are not unconstrained
predictors. `governed_namespace_key` is deliberately used as a scope-identity
firewall so unbridged namespaces cannot share a fallback. Whole
`leakage_group_id` groups keep declared duplicate/assembly variants together
across deterministic splits;
`evidence_family_id` separately controls weight and is not a blanket split key.
Repeated family rows divide rather than multiply weight, units never fall back
across units or target heads, and synthetic evidence is excluded. Insurance
`crew_code` and `crew_trade` are preserved without mixing them into other
targets: they condition only the crew-hourly-rate head's highest hierarchy
level, whose broader fallbacks remain unchanged.

The hash-pinned Insurance workbook supplied and authorized by Aaron is
`authoritative_costbook_training_truth` and its reporting view is
`authoritative_reporting_costbook`. It is not a bid, invoice, transaction, or
final-paid outcome. Faster Freedom is a planning prior restated by BLS St. Louis
CPI through June 2026 and rounded under the approved policy. K5 contains
first-party billing totals but zero direct unit-cost labels. Historical
`RehabCalculationItem.typical_cost` remains `system_allowance`.

No geographic signal is invented inside the estimator. Insurance has unknown
geography; Faster Freedom's St. Louis history identifies its CPI reference;
RealBooks currently has zero admitted rows; and no geography field enters the
unified model's prediction features. The calculator applies a separately
governed 50-state benchmark after the base lookup. That provisional factor is
rebased to Florida/Sarasota at 1.0000 and is not a learned local-market effect,
contractor outcome, or county/ZIP precision claim. Administrative crosswalk consistency is not pricing validation.

The 613 RealBooks records reproduce the 116-calculation count gate through an
authorized development-database reconstruction. They cannot prove identical
August 16 membership or a production point-in-time snapshot. All 613 remain
outside estimator fit until source-graph, reviewed mapping, unit, and quantity
gates are satisfied.

The unified calculator is a publicly distributable demonstration candidate,
not a binding quote engine, tax advice, production database writer, or
production-accuracy claim:

```bash
streamlit run app/unified_pricing_calculator.py
```

The public deployment loads a manifest-bound derived serving bundle containing
only governed lookup values and presentation choices; canonical rows,
disposition rows, production identifiers, and property identities are not
published. Private local validation may still verify the exact model,
canonical-table, and disposition hashes. The three-step UI selects a plain
category, searches a human work label and relevant variant, then collects
quantity, the automatically resolved unit, state, and ZIP before one Calculate
action. Results put final allowance first, reconcile the itemized unit price,
extended cost and 10% contingency, and show only sources that actually
contributed. Any pricing-input change hides stale output and its CSV/PDF
downloads until recalculation; detailed lineage is optional. The release defaults to
`data/manifests/unified_pricing_release.v1.json` and can be overridden with
`REALBOOKS_UNIFIED_PRICING_RELEASE` only when an independently supplied expected
hash is also set in `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`. The state table
may be overridden with `REALBOOKS_STATE_MULTIPLIERS`; its exact hash and version
are also release-bound. Hash drift fails closed—there is no legacy or synthetic
fallback, and no unapproved geography enters the estimator. The older property
estimator and positive-billing pilot remain frozen historical/reference
surfaces while this candidate is evaluated; they are not competing source
applications. See
[`docs/architecture/unified_pricing_estimator.md`](docs/architecture/unified_pricing_estimator.md),
[`docs/methodology/unified_pricing_evidence_and_estimator.md`](docs/methodology/unified_pricing_evidence_and_estimator.md),
[ADR 0021](docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md),
and the generated
[`reports/unified_pricing_release.md`](reports/unified_pricing_release.md).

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
| Understand the one-table/one-estimator candidate | [`docs/architecture/unified_pricing_estimator.md`](docs/architecture/unified_pricing_estimator.md) |
| Review the privacy-safe unified release | [`reports/unified_pricing_release.md`](reports/unified_pricing_release.md) |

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
- ADR 0021: one source-aware pricing table and governed estimator artifact.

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
python scripts/build_unified_pricing_release.py --check
```

With the authorized Insurance workbook available locally, build private
canonical and quarantine tables using the exact CLI documented by
`python scripts/build_insurance_costbook_training.py --help`. For RealBooks,
install `pip install -e '.[realbooks-database]'`, connect to the authorized
private network, and verify transaction-enforced read-only access with
`python scripts/check_database_connection.py`. Then use
`python scripts/export_realbooks_rehab.py --help`,
`python scripts/build_realbooks_uid_crosswalk_candidates.py --help`, and
`python scripts/reconcile_realbooks_rehab_export.py --help`. These commands
fail closed on missing or mismatched private inputs; row-level exports,
candidate queues, and reconciliations remain ignored and owner-readable only.

With all authorized local inputs available, build the source-aware table, train
the one governed estimator, verify the aggregate release, and start the
candidate calculator:

```bash
python scripts/build_canonical_pricing_evidence.py --help
python scripts/train_unified_pricing_estimator.py --help
python scripts/build_unified_pricing_release.py --local-preflight
streamlit run app/unified_pricing_calculator.py
```

The row-level evidence, dispositions, and private source exports remain ignored.
The serialized model also remains ignored and private-derived: singleton-
support lookup cells may reproduce exact source values. It is not a safe model
artifact to publish. The tracked unified release manifest contains hashes,
versions, aggregate counts, controls, and aggregate holdout metrics only.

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
| `app/unified_pricing_calculator.py` | Internal one-estimator candidate; exact table/model hashes and fail-closed serving |
| `app/demo_streamlit_app.py` | Frozen property/billing reference interface; not a competing source application |
| `artifacts/` | Frozen pilot plus ignored local unified estimator artifact |
| `src/realbooks_cost_model/pricing/canonical_evidence.py` | Four-source canonical pricing evidence and dispositions |
| `src/realbooks_cost_model/training/unified_pricing.py` | One target-aware, source/family-weighted estimator artifact |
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
No geographic signal is invented. Insurance has unknown geography; Faster

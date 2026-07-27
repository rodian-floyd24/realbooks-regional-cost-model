# Synthetic Research Estimator Suite

Status: `RESEARCH_SYNTHETIC_ONLY`
Version: `operational-synthetic-research-suite.v1`
Governed pilot baseline: `positive-billing-pilot-caab2afe37f66d59.v1`

## Purpose

The complete RealBooks dataset currently available is the development
constraint. The frozen operational simulation is therefore an active modeling
substrate, not merely a schema fixture. It allows the future-state feature,
training, calibration, registry, API, UI, monitoring, lifecycle-ingestion, and
retraining architecture to be built now.

Simulation performance cannot prove real-world accuracy, satisfy prospective
review gates, or promote a production model. That scientific restriction does
not prohibit synthetic-only engineering and model research.

## Implemented models

| Artifact | Grain | Target |
|---|---|---|
| `line_item_cost` | Line item | Final invoice line cost |
| `job_total_cost` | Job | Final invoice job total |
| `project_total_cost` | Project | Final invoice project total |
| `quote_to_final_adjustment` | Project | Final cost and adjustment relative to initial quote |
| `change_order_probability` | Job | Probability of an approved nonzero change |
| `change_order_magnitude` | Job | Signed approved change magnitude |
| `invoice_payment_state` | Job | Paid, partially paid, invoice open, or canceled |
| `high_cost_risk` | Project | Weighted training-P90 high-cost routing |
| `conditional_interval` | Multiple | Weighted conditional split-conformal residual radius |

All serialized artifacts, service responses, monitoring records, metrics, and
registry entries carry `model_role=RESEARCH_SYNTHETIC_ONLY`.

## Request-time feature contracts

The model views use the fields that the future RealBooks intake and outcome
pipeline is expected to support:

- service category;
- work action;
- quantity and unit;
- room, building system, and physical scope;
- finish/quality tier;
- project scope and property-complexity tiers;
- component-presence and labor/material line composition;
- initial quote only for quote-adjustment, lifecycle, change-order, and
  high-cost routing models.

Final invoice totals, paid amounts, final payment state, completion dates, and
approved change outcomes are targets or lifecycle evidence. They are excluded
from predictor contracts.

## Evaluation

Each repeated split separates fit, interval-calibration, and test partitions
by property. Because every project belongs to one property, projects are also
disjoint. Inverse selection weights are used for:

- model fitting;
- MAE, median absolute error, WAPE, and underestimation;
- P90/P95 tail thresholds and tail errors;
- interval calibration and coverage;
- classifier discrimination and probability calibration.

Regression models report conditional interval coverage and width. Classifiers
report balanced accuracy, log loss, expected calibration error, ROC AUC,
average precision, and Brier score where applicable. Stress scenarios vary
quantity, quote amount, scope-field availability, and labor/material
composition.

Every number is labeled simulation-based. No synthetic row enters the frozen
positive-billing estimator, its evidence tiers, its calibrator, its
prospective reports, or its promotion gates.

## Train, verify, and run

```bash
python scripts/generate_operational_rehab_synthetic_data.py
python scripts/check_operational_rehab_synthetic_data.py
PYTHONPATH=src python scripts/train_synthetic_research_estimators.py
PYTHONPATH=src python scripts/check_synthetic_research_estimators.py
PYTHONPATH=src python scripts/rehearse_operational_lifecycle.py
streamlit run app/research_synthetic_streamlit_app.py
```

Generated model artifacts, metrics, the registry, the SQLite rehearsal
database, and research prediction logs remain in the ignored
`outputs/synthetic/research_estimator_suite_v1/` lane. The current aggregate
research report is `reports/synthetic_research_estimator_suite.md`.

## Genuine-data replacement path

`OperationalTables` is the substitution boundary. When genuine RealBooks
operational records become available:

1. map them to the same project, job, line, revision, and document contracts;
2. preserve request-time versus outcome-time feature availability;
3. replace the synthetic loader with an observed-data adapter;
4. rerun property-held-out and future-time evaluation;
5. recalibrate intervals and classifier probabilities;
6. compare offline artifacts with service behavior;
7. record an explicit human promotion decision if validation warrants it.

The feature builders, split protocol, model registry, API response, research
UI, lifecycle assembly, monitoring, and retraining command remain in place.
The future task is recalibration and validation, not building the system from
scratch.

# Estimator Surface

Date: 2026-06-11

This document defines which code path may produce a quote/resolution estimate
for demo or review. The goal is one auditable pricing surface and clearly fenced
supporting layers.

| Layer | Module | Status | Used for |
| --- | --- | --- | --- |
| Canonical resolver | `pricing.resolve_price_for_location` | canonical | demo/quote/resolution |
| Baseline models | `models/` | diagnostic/evaluation | benchmark reports and K5 baseline CLI |
| Legacy grouped prototype | `modeling/` | legacy/prototype | compatibility only |
| Seed pricing | `seed/` | prior layer | future sparse-cell support, not live observations |
| Evaluation | `evaluation/` | offline validation | reports only |
| Governed calibrated estimator | `evaluation.governed_estimators` + `scripts/run_governed_estimators.py` | offline planning artifact | batch billing-event/project-task estimates with held-out conformal ranges |
| Experimental zones | `geo.zone_design`, `geo.experimental_candidate_zones` | experimental | candidate-zone studies only |

## Canonical Quote Path

Use:

```python
from realbooks_cost_model.pricing import resolve_price_for_location
```

The package root also lazily exposes the same resolver:

```python
from realbooks_cost_model import resolve_price_for_location
```

This resolver owns quote/resolution behavior. It returns the selected geography,
support count, credibility weight and label, warnings, empirical prediction band,
and `fallback_trace`.

## Supporting Surfaces

`models.K5MVPBaselineEstimator` remains available because reports, tests, and
the baseline diagnostic CLI use it. It is not the production-style quote path.

`modeling.GroupedMedianEstimator` and the seed/external/live blend helpers are
legacy/prototype compatibility surfaces. They remain intact for older demos and
tests, but new quote-producing code should not depend on them.

`models.baseline.train_baseline_model` trains a RandomForest benchmark for
offline comparison only. It must not produce MVP quotes.

`evaluation.governed_estimators` is the reproducible batch-planning surface for
the 2026-07-14 all-data analysis. It keeps K5 billing events and the legacy
project/task target separate, selects a hard-split winner, and emits 90%
split-conformal ranges under `outputs/reports/`. It does not replace the
canonical interactive resolver or authorize customer-facing quotes.

## Credibility Boundaries

- Canonical resolver: `pricing/credibility.py`, using
  `support / (support + min_support)` with CV and recency penalties.
- Baseline/evaluation layer: `models/credibility.py`, using `n / (n + 25)`.
- Legacy grouped prototype: `modeling/credibility.py`, legacy/prototype only.

## Governance

Run the hygiene check before review:

```bash
python scripts/check_artifact_governance.py
```

Candidate pricing zones are experimental unless they pass the unchanged
statistical promotion bar and human review. Seed records are priors, not live
support observations. Job-scope fields are additive future-accuracy inputs and do
not change the canonical resolver today.

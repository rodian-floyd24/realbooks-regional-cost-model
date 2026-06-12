# RealBooks Regional Cost Model: Repo Learning Guide

This guide provides a technical breakdown of the RealBooks Regional Cost Model prototype as it is built today. It is meant for developers and data scientists to understand the MVP architecture, core data flows, and specific modeling logic currently implemented in the repository.

## 1. What This Repo Is For

This repository supports an explainable prototype for estimating rehab and repair costs by geography, category, and available evidence. The current model is not a production machine-learning system. It is an MVP that favors deterministic validation, geographic fallback, and credibility-weighted blending over opaque modeling.

The core question is:

> Given a rehab category, location, and available cost evidence, how can RealBooks produce a reasonable estimate while explaining what data was used?

The current answer is:

1. Validate and normalize input records.
2. Preserve ZIP codes as strings.
3. Assign or inherit a provisional geographic cost zone.
4. Build a prior from seed and legally permitted external benchmark data.
5. Blend that prior with live RealBooks-style transaction evidence using credibility weighting.
6. Return diagnostics showing source costs, weights, and method.

## 2. Directory Map

Important project areas:

```text
src/realbooks_cost_model/
  data/          Pydantic schemas, validators, loaders, audit helpers
  external/      External benchmark schemas and manual collection templates
  features/      Deterministic feature-building and normalization helpers
  geo/           ZIP normalization, distance logic, provisional zone fallback
  modeling/      Credibility weighting and MVP cost estimators
  pipelines/     Dataset construction scripts
  regions/       Static region helpers

tests/           Deterministic tests using synthetic/sample data
docs/            Project notes, scope docs, contracts, and guides
examples/        Small runnable MVP demonstrations
data/            Raw, interim, processed, external, and reference folders
outputs/         Generated tables, figures, and reports
```

Raw data belongs in `data/raw/`, processed data in `data/processed/`, and stable lookup/reference files in `data/reference/`. Tests should use synthetic or manually created sample data.

## 3. Main Data Flow

```mermaid
flowchart TD
    A["Raw record or estimation request"] --> B["Schema validation and field normalization"]
    B --> C["ZIP normalization and geographic lookup"]
    C --> D{"Local data available?"}
    D -- "Yes" --> E["Compute local live aggregate"]
    D -- "No or sparse" --> F["Nearest-ZIP zone inheritance"]
    F --> G["Credibility-weighted blending"]
    E --> G
    G --> H["Diagnostic blended estimate"]
```

`Compute local live aggregate` does not mean live data skips blending. The aggregate still enters the credibility formula, so the prior keeps nonzero weight unless the code explicitly bypasses it.

## 4. Schemas And Validation

Production-intended records are validated against strict Pydantic schemas before entering the modeling pipeline. The main schema file is `src/realbooks_cost_model/data/schemas.py`.

Key models:

- `RehabCostObservation`: canonical rehab-cost observation for model training and evaluation.
- `ExternalBenchmarkCostRecord`: manually collected or legally permitted external benchmark ranges used as priors or comparison points, not ground truth labels.
- `ZipCodeRecord`: ZIP-level geography/reference data with ZIP codes stored as strings.

The current `RehabCostObservation` schema includes:

```text
observation_id
project_id
investor_id
service_category
sub_category
zip_code
cost_value
cost_unit
transaction_date
source_type
```

A stronger historical transaction schema for later rehab prediction should include at least:

```text
project_id
transaction_date
zip_code
city
state
property_type
rehab_category
line_item_or_scope
scope_description
observed_cost
quantity
unit
source_type
source_file_or_vendor_reference
confidence_or_quality_flag
```

Useful future fields include `material_grade`, `labor_included`, and `permit_included` when the source data can support them.

## 5. ZIP Code Rules

ZIP-code preservation is a hard rule in this repo. ZIPs must remain strings because integer conversion can destroy leading zeros, such as `"03301"`.

Core helpers live in `src/realbooks_cost_model/geo/zipcodes.py`:

- `normalize_zip_code()` strips whitespace, supports ZIP+4 by keeping the first five digits, pads integer inputs, and rejects invalid values.
- `find_nearest_zip_with_data()` returns the nearest ZIP with usable pricing data when coordinates exist.
- `inherit_zone_from_nearest_zip()` returns a direct zone assignment when available, otherwise inherits from the nearest ZIP with a known zone.

When coordinates are available for both the target ZIP and candidate ZIPs, the system calculates haversine distance to the nearest known ZIP and inherits its provisional zone. Missing or invalid coordinates cause that candidate path to be ignored.

Treat current regional zones and nearest-ZIP inheritance as fallback heuristics, not final statistically validated regions.

## 6. Credibility Weighting

The mathematical heart of the MVP is in `src/realbooks_cost_model/modeling/credibility.py`.

Live transaction evidence receives weight:

```text
w = n / (n + k)
```

The prior keeps weight:

```text
1 - w = k / (n + k)
```

Where:

- `n` is the raw or effective count of reliable live observations.
- `k` is the smoothing constant. The current default is `25`.
- `w` is clamped between `0.0` and `1.0`.

In the main estimator, `n` is currently passed as the live observation count. Lower-level credibility helpers also accept an effective count so later versions can adjust sample size for reliability or data quality.

Example:

```text
n = 100
k = 25
w = 100 / 125 = 0.8
prior weight = 25 / 125 = 0.2
```

So live data increasingly dominates as sample size grows, while the prior retains nonzero stabilizing weight under this formula.

## 7. Cost Estimation Contract

The diagnostic estimator is in `src/realbooks_cost_model/modeling/cost_estimator.py`.

`estimate_blended_cost()` creates a prior from seed and external benchmark costs, then blends that prior with live cost evidence:

```text
prior = (1 - external_weight) * seed_cost + external_weight * external_cost
estimated_cost = (1 - live_weight) * prior + live_weight * live_cost
```

It returns a frozen `BlendedCostEstimate` dataclass with:

```text
estimated_cost
prior_cost
seed_cost
external_cost
live_cost
n_live
live_weight
external_weight
method
```

This is intentionally frontend-friendly. A caller can explain that an estimate blended external market priors with, for example, a `37.5%` live weight applied to `15` comparable local historical projects:

```text
15 / (15 + 25) = 0.375
```

Method labels include `seed_only`, `seed_external_prior`, `seed_live_blend`, and `seed_external_live_blend`.

## 8. Runnable Demo

Start with:

```bash
python examples/demo_mvp_cost_estimation.py
```

The demo is deterministic and synthetic. It shows:

- ZIP normalization, including leading-zero preservation.
- Provisional Sarasota zone assignment.
- Sparse ZIP zone inheritance from synthetic ZIP coordinates.
- Seed, external benchmark, and live-cost blending.
- Diagnostic output including `prior_cost`, `live_weight`, `estimated_cost`, and `method`.

The demo values are not real Sarasota pricing recommendations and do not use private, scraped, authenticated, contractor, or live RealBooks data.

## 9. Tests To Run

Repository guardrail commands:

```bash
pytest -q
python -m compileall src tests
python examples/demo_mvp_cost_estimation.py
```

Useful focused tests while learning:

```bash
pytest tests/test_credibility.py -q
pytest tests/test_cost_estimator.py -q
pytest tests/test_zipcodes.py -q
pytest tests/test_schemas.py -q
```

The tests are designed to be deterministic and use synthetic/sample data.

## 10. Current Limitations

The current MVP:

- Does not train a production machine-learning model.
- Does not infer causal cost drivers.
- Uses heuristic ZIP and zone inheritance.
- Treats external benchmarks as priors, not truth.
- Uses `k=25` as an engineering prior, not a learned actuarial credibility parameter.
- Does not yet provide confidence intervals or prediction bands.
- Does not claim provisional Sarasota or other regional zones are final.
- Should not be treated as a customer-facing pricing engine without validation and human review.

The most important future improvement is calibrating `k` from historical error. Later work should estimate it from empirical process variance, parameter variance, or tune it by out-of-sample prediction error.

## 11. Review Checklist

When changing this repo, check:

- ZIP codes remain strings everywhere.
- No credentials, secrets, private client data, or scraped data are added.
- Raw, processed, reference, and output data stay separated.
- External benchmark records are legally and contractually permitted.
- Core math has deterministic tests.
- Edge cases cover missing coordinates, sparse local data, zero live observations, invalid costs, and leading-zero ZIPs.
- Estimates remain explainable through diagnostics and method labels.

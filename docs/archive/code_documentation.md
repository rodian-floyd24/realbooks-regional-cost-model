---
title: "RealBooks Regional Cost Model"
subtitle: "Readable Code Documentation"
author: "RealBooks Prototype"
date: "May 28, 2026"
geometry: margin=0.85in
fontsize: 10.5pt
mainfont: Helvetica
colorlinks: true
toc: true
toc-depth: 2
---

# Quick Summary

This repository is a Python prototype for estimating real estate rehab costs by region. It is intentionally simple, testable, and explainable.

The current MVP answers this question:

> Given a rehab category, location, and early evidence, how can RealBooks produce a reasonable cost estimate while clearly explaining what data was used?

The prototype does **not** use private data, credentials, contractor identities, or live website scraping. Tests use synthetic data.

# How The Prototype Works

The MVP flow is:

```text
Raw or synthetic cost records
  -> schema validation
  -> ZIP normalization
  -> provisional zone assignment
  -> sparse ZIP inheritance
  -> credibility-weighted cost blending
  -> diagnostic estimate output
```

The important design principle is that ZIP codes are identifiers, not numbers. They must stay as strings so leading zeros are preserved.

# Main Concepts

## Seed Data

Seed data is the starting estimate before enough RealBooks historical or live transaction data exists. It is useful for early MVP behavior, but it should not dominate forever.

## External Benchmark Data

External benchmark data, such as public Angi-style cost-guide ranges, is treated as a retail-pricing prior or high-side reference. It is not ground truth for RealBooks investor costs.

## Live RealBooks Data

Live RealBooks transaction data should become the preferred evidence source after it is validated and has enough local sample size.

## Credibility Weighting

The model uses a simple credibility formula:

```text
w(n) = n / (n + k)
```

Where:

- `n` is the number of reliable live observations.
- `k` controls how much evidence is needed before live data dominates.
- `n = 0` means the seed/prior estimate dominates.
- `n = k` means prior and live data are weighted equally.
- large `n` means live data dominates.

# Repository Map

| Area | Purpose |
| --- | --- |
| `src/realbooks_cost_model/data/` | Schemas, validators, and CSV loading. |
| `src/realbooks_cost_model/external/` | Manual external benchmark template and Angi-style schema. |
| `src/realbooks_cost_model/geo/` | ZIP normalization, distance logic, Sarasota zones, and clustering utilities. |
| `src/realbooks_cost_model/modeling/` | Credibility weighting and blended cost estimator. |
| `src/realbooks_cost_model/features/` | Early transaction cleaning and region feature creation. |
| `src/realbooks_cost_model/pipelines/` | Deterministic raw-to-training-data pipeline. |
| `examples/` | Runnable synthetic demos. |
| `tests/` | Deterministic tests for core logic. |
| `docs/` | Strategy, technology, pricing-zone, and demo documentation. |
| `outputs/tables/` | Empty manual templates and small approved-safe benchmark samples. |

# Core Modules

## Data Validation

### `data/schemas.py`

Defines the main prototype data records:

| Schema | Purpose |
| --- | --- |
| `ExternalBenchmarkCostRecord` | Stores seed or external benchmark cost ranges. |
| `ZipCodeRecord` | Stores ZIP-level geography/reference fields. |
| `RehabCostObservation` | Stores unified cost observations for modeling. |

Key rules:

- Costs cannot be negative.
- State abbreviations must be uppercase two-letter strings.
- ZIP codes are stored as strings.
- Supported source types include `seed`, `external_benchmark`, `live_transaction`, `receipt_ocr`, and `manual`.

### `data/validators.py`

Shared validation helpers:

| Function | What It Does |
| --- | --- |
| `normalize_optional_zip_code()` | Returns a stripped ZIP string or `None`. |
| `normalize_required_zip_code()` | Requires a nonempty ZIP string. |
| `normalize_state_abbreviation()` | Validates and uppercases state codes. |
| `validate_nonnegative_cost()` | Rejects negative costs. |
| `validate_source_type()` | Validates source type values. |

## External Benchmark Collection

### `external/angies_list_schema.py`

Defines `AngiesListManualCollectionRecord`, a schema for manually collected public benchmark rows.

Important policy:

- Manual public high-level price ranges are allowed for MVP research.
- Automated scraping requires explicit approval.
- Rows should be marked `source_type = external_benchmark`.
- Data is a benchmark prior, not a training-label truth source.

### `external/manual_collection_template.py`

Generates the empty CSV template:

```text
outputs/tables/angies_list_manual_collection_template.csv
```

The template contains headers only. It does not include scraped data.

## Geographic Logic

### `geo/zipcodes.py`

Handles ZIP normalization and sparse ZIP fallback.

| Function | What It Does |
| --- | --- |
| `normalize_zip_code()` | Converts ZIP inputs to five-character strings. |
| `find_nearest_zip_with_data()` | Finds the nearest ZIP that has usable data. |
| `inherit_zone_from_nearest_zip()` | Assigns a sparse ZIP to the nearest known zone. |
| `compute_zip_distance_matrix()` | Builds ZIP-to-ZIP distance tables. |
| `coerce_zip_records_to_dataframe()` | Normalizes ZIP records from dicts, objects, or DataFrames. |

Examples:

```python
normalize_zip_code(" 34232 ")      # "34232"
normalize_zip_code("34232-1234")   # "34232"
normalize_zip_code("03301")        # "03301"
normalize_zip_code(1234)           # "01234"
```

### `geo/distance.py`

Provides haversine distance utilities:

- `haversine_distance_miles()` raises errors for invalid coordinates.
- `safe_haversine_distance_miles()` returns `None` when coordinates are missing or invalid.

### `geo/zones.py`

Defines provisional Sarasota County pricing zones:

| Zone ID | Zone Name |
| --- | --- |
| `SRQ_CENTRAL_LWR_ADJACENT` | Central Sarasota / Lakewood Ranch-adjacent |
| `SRQ_COASTAL_PREMIUM_BARRIER` | Coastal / Premium Barrier Island |
| `SRQ_VENICE_OSPREY_NOKOMIS` | Venice / Osprey / Nokomis |
| `SRQ_NORTH_PORT_ENGLEWOOD_SOUTH` | North Port / Englewood / Southern Sarasota County |

These zones are starting hypotheses, not final pricing regions. They should be validated with RealBooks transaction data, supplier proximity, contractor density, drive time, permit activity, and property values.

### `geo/clustering.py`

Provides exploratory clustering tools for future pricing-region analysis.

Key guardrails:

- ZIP code is never used as a numeric feature.
- Missing numeric values are median-imputed before clustering.
- KMeans uses deterministic random state.
- Clustering output is exploratory until validated by observed cost data.

## Cost Estimation

### `modeling/credibility.py`

Implements simple credibility weighting:

| Function | Purpose |
| --- | --- |
| `credibility_weight()` | Computes `n / (n + k)`. |
| `blend_seed_and_live()` | Blends seed cost with live cost. |
| `blend_seed_external_live()` | Blends seed, external benchmark, and live cost. |
| `effective_sample_size_weight()` | Allows future reliability-adjusted weighting. |

### `modeling/cost_estimator.py`

Provides `estimate_blended_cost()`, which returns a diagnostic object:

| Field | Meaning |
| --- | --- |
| `estimated_cost` | Final blended estimate. |
| `prior_cost` | Seed/external prior before live blending. |
| `seed_cost` | Starting seed estimate. |
| `external_cost` | Optional external benchmark cost. |
| `live_cost` | Optional live RealBooks-style observed cost. |
| `n_live` | Count of reliable live observations. |
| `live_weight` | Credibility weight assigned to live data. |
| `method` | Explanation label, such as `seed_external_live_blend`. |

# Runnable Demo

The synthetic demo is:

```text
examples/demo_mvp_cost_estimation.py
```

Run it from the repository root:

```bash
python examples/demo_mvp_cost_estimation.py
```

The demo shows:

1. ZIP normalization.
2. Provisional Sarasota zone assignment.
3. Sparse ZIP geographic inheritance.
4. Synthetic seed, external benchmark, and live costs.
5. Credibility-weighted blending.
6. Diagnostic output.

Expected key output:

```text
prior_cost:     $15,300.00
live_weight:    0.3750
estimated_cost: $14,887.50
method:         seed_external_live_blend
```

# Testing

Run the full test suite:

```bash
pytest -q
```

Run the demo tests:

```bash
pytest tests/test_demo_mvp_cost_estimation.py -q
```

Run the compile check:

```bash
python3 -m compileall src tests examples
```

Current expected result after the demo update:

```text
79 passed
```

# Current Guardrails

The repository follows these rules:

- Do not commit secrets, API keys, passwords, or credentials.
- Do not use private client data in tests or demos.
- Do not scrape live websites without explicit approval.
- Do not bypass access controls.
- Do not treat public retail benchmark data as ground truth.
- Preserve ZIP codes as strings.
- Keep models explainable before adding complexity.
- Use synthetic tests for deterministic behavior.

# What To Build Next

Recommended next implementation tasks:

1. Add evaluation metrics by region and category.
2. Add a small baseline runner script that trains and evaluates on synthetic/sample CSV input.
3. Add a clearer sample-data generator so demos and tests share the same synthetic fixtures.

# One-Page Mental Model

The project is not trying to predict everything at once. It starts with a conservative MVP:

```text
Seed estimate
  + approved external benchmark prior
  + provisional Sarasota zones
  + nearest-ZIP inheritance
  + credibility weighting
  + live RealBooks data as it matures
```

That gives RealBooks a practical answer to the core modeling question:

> Live data overrides seed data as local sample size and reliability increase.

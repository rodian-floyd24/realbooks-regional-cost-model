# MVP Cost-Estimation Demo

This document describes the deterministic demo in `examples/demo_mvp_cost_estimation.py`.

## Purpose

The demo shows how the current RealBooks regional rehab-cost prototype can move from a ZIP code and sparse local evidence to an explainable blended cost estimate. It is intentionally small and synthetic so the behavior is easy to test and review.

## Data Disclaimer

All values in the demo are synthetic. The demo does not use private data, scraped data, authenticated sources, contractor identities, live website calls, or real RealBooks transaction records.

The example is for architecture validation only. It should not be interpreted as a Sarasota pricing recommendation or a production model result.

## Demonstrated Flow

1. Normalize ZIP codes while preserving string behavior.
2. Assign a known ZIP to a provisional Sarasota pricing zone.
3. Handle a sparse ZIP by inheriting the nearest available zone from synthetic ZIP coordinates.
4. Define synthetic seed, external benchmark, and live cost inputs.
5. Blend those inputs with `estimate_blended_cost()`.
6. Print blended-estimator diagnostics: `prior_cost`, `live_weight`, `estimated_cost`, and `method`.

`estimated_cost` in this demo is a legacy diagnostic attribute from the seed/external/live blending helper. It is not the public MVP prediction payload field. Public estimator payloads use `predicted_cost`.

## Synthetic Inputs

The demo uses:

| Input | Synthetic Value | Purpose |
| --- | ---: | --- |
| `seed_cost` | 15000.00 | Initial seed estimate before local evidence is mature. |
| `external_benchmark_cost` | 16500.00 | External retail-pricing benchmark prior. |
| `live_cost` | 14200.00 | Synthetic local RealBooks-style observed cost. |
| `n_live` | 15 | Synthetic count of reliable live observations. |
| `external_weight` | 0.20 | Small weight for the external benchmark inside the prior. |
| `k` | 25 | Credibility threshold for live data. |

The resulting prior is:

```text
prior_cost = 0.8 * 15000 + 0.2 * 16500 = 15300
```

The live credibility weight is:

```text
live_weight = n / (n + k) = 15 / (15 + 25) = 0.375
```

The blended estimate is:

```text
estimated_cost = (1 - 0.375) * 15300 + 0.375 * 14200 = 14887.50
```

## How To Run

From the repository root:

```bash
python examples/demo_mvp_cost_estimation.py
```

Expected diagnostic fields include:

```text
prior_cost
live_weight
estimated_cost
method
```

## Verification

Run:

```bash
pytest tests/test_demo_mvp_cost_estimation.py -q
pytest -q
python3 -m compileall src tests examples
python examples/demo_mvp_cost_estimation.py
```

## Interpretation

This demo is the MVP logic path, not a production estimator. It demonstrates that RealBooks can keep the earliest cost model explainable:

- ZIP codes remain strings.
- Provisional Sarasota zones are hypotheses.
- Sparse ZIPs can inherit from nearby ZIPs.
- External benchmark data is a prior, not ground truth.
- Live data receives more influence as reliable sample size grows.

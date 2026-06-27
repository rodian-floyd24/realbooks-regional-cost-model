# Cost Estimate Contract

The single contract that both the **Projects** budgeting feature and the **AI
agents** call. It is deterministic and auditable: the same request always yields
the same estimate, and every estimate explains where its number came from.

Types live in `realbooks_cost_model.estimation.contracts`; the estimator is
`realbooks_cost_model.estimation.estimator.CostEstimator`.

## Input — `EstimateRequest`

| Field | Required | Notes |
|---|---|---|
| `category` | yes | Service/work category (e.g. `flooring_install`). |
| `subcategory` | no | Finer work type when known. |
| `quantity` | no (default 1) | Number of `unit`s. |
| `unit` | no | `job`, `sqft`, `each`, … (drives whether the estimate is scaled). |
| `finish_tier` | no | `basic` \| `standard` \| `premium` (see taxonomy). |
| `scope` | no | `labor` \| `material` \| `labor_and_material`. |
| `urgency` | no | `standard` \| `expedited` \| `emergency`. |
| `state`,`metro`,`county`,`zip_code` | no | Location, most specific first. |
| `room` | no | Room/area label, used only for grouping into `RoomEstimate`. |

**Advisory inputs today.** `finish_tier`, `scope`, `urgency`, and the geographic
fields are accepted and echoed back, but are **not yet used to select cohorts** —
the historical transactions do not carry these dimensions, and the experiments
show geography does not yet improve accuracy. They are part of the contract now so
the request shape is stable, and they become active inputs once the data supports
them. `category`/`subcategory`/`quantity` are the active inputs in this version.

## Output — `ItemEstimate`

| Field | Meaning |
|---|---|
| `central_estimate` | Credibility-weighted empirical **median** for the matched cohort, scaled by `quantity`. |
| `low_estimate` / `high_estimate` | Empirical **quantiles** (p25/p75) of the cohort — an observed dispersion band, **not** a statistical CI. |
| `geographic_level_used` | `zip` \| `county` \| `metro` \| `state` \| `national` \| `none`. |
| `sample_support` | Number of observed transactions in the matched cohort. |
| `support_class` | `high` \| `moderate` \| `sparse` (thresholds in code). |
| `credibility` / `credibility_label` | Shrinkage weight `n/(n+k)` toward the broader prior, and its label. |
| `source_basis` | Share of cohort that is observed internal truth vs external benchmark. |
| `method` | Always `empirical_median_credibility_weighted` in this version. |
| `fallback_level` / `fallback_trace` | The cohort level used, and the ordered levels tried. |
| `warnings` | Sparse support, broad fallback, out-of-range, benchmark-heavy, etc. |

### Methodology

- **Central** = empirical median of the most specific cohort with enough support,
  **credibility-blended** toward the broader (prior) cohort:
  `estimate = w·local_median + (1−w)·prior_median`, `w = n/(n+k)`.
- **Range** = empirical p25/p75 of the chosen cohort (scaled by quantity). These
  are observed quantiles, never model variance.
- **Hierarchical fallback** (most → least specific), recorded in `fallback_trace`:
  `subcategory×geo → subcategory → category×geo → category → global`.
- **Support / credibility** make sparse cohorts defer to broader, better-supported
  ones and flag low-confidence estimates instead of asserting precision.

## Aggregation — `RoomEstimate`, `ProjectEstimate`

- **Central** rolls up additively: room central = Σ item centrals; project central
  = Σ room centrals.
- **Ranges are NOT summed naively.** Summing every item's low and every item's
  high overstates the band (it assumes all items hit their extremes together).
  Instead, each side of the band is combined in **quadrature** using per-item gaps
  measured from each item's own central (centrals are blended medians and need not
  sit at the midpoint of their range):

  ```
  central   = Σ centr[i]
  low_gap   = sqrt( Σ ( centr[i] − low[i]  )^2 )
  high_gap  = sqrt( Σ ( high[i]  − centr[i] )^2 )
  low, high = max(0, central − low_gap),  central + high_gap
  ```

  Because `sqrt(Σ x²) ≤ Σ x`, this band always lies **within** the naive additive
  band. It is an **independence approximation**, not a statistical CI, and is
  labeled as such. The naive band is retained as `naive_low`/`naive_high` for
  transparency, and a warning notes the assumption.
- Aggregates carry rolled-up `sample_support` (min across items, the weakest link),
  the worst child `support_class`, and the union of child warnings.

## End-to-end: building the estimator from the canonical dataset

The estimator is fit on the **reconciled canonical dataset** — one row per economic
event, the output of `scripts/reconcile_expense_transactions.py` — so the
deduplicated truth flows straight into estimates with no schema translation by the
caller:

```python
from realbooks_cost_model.estimation.build import build_estimator_from_canonical
from realbooks_cost_model.estimation.contracts import EstimateRequest

estimator = build_estimator_from_canonical()        # loads + adapts + fits
estimate = estimator.estimate_project([
    EstimateRequest(category="repairs_maintenance", room="whole_home",
                    zip_code="34293", county="Sarasota", state="FL"),
])
```

`build_estimator_from_canonical` loads the canonical CSV, maps it through the
canonical-schema adapter (`schema.normalize_transactions(df, "canonical_dataset")`),
keeps only **observed internal truth** (`live_transaction` / `internal_realbooks`;
external benchmark sources are excluded), and fits the `CostEstimator`. Run a
demonstration estimate against the real dataset with:

```bash
python -m realbooks_cost_model.estimation.build
```

**Schema unification.** Every historical source frame — the cleaned K5 extract,
the modeling dataset, the parsed expense reports, and the reconciled canonical
dataset — maps to one shape via `schema.normalize_transactions(df, source)` →
`CANONICAL_COLUMNS`, so downstream code reads a single vocabulary regardless of
origin (resolving the prior three-incompatible-schemas split).

## What this contract deliberately is **not**

- Not a machine-learning prediction and not a contractor quote.
- Its ranges are **observed empirical quantiles**, never model/RF variance
  presented as a confidence interval.
- It does not apply fitted geographic multipliers yet (deferred until the data is
  representative — see `external_data_integration.md`).

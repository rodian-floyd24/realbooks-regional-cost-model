# Project Brief

## Objective

Provide RealBooks with **one deterministic, auditable cost-estimation contract**
that powers both products that need rehab-cost numbers:

1. the **Projects** renovation-budgeting feature (room → item budgeting), and
2. the **AI agents** that quote and plan projects.

Both consume the *same* estimator and the *same* response shape, so a number
shown in the budgeting UI and a number an agent cites are produced identically
and carry the same evidence and warnings.

## Reframed problem

The earlier framing — "given location + category, predict one expense" — is too
narrow for the product. The product needs a **structured scope in, a structured
estimate out**, aggregated up a hierarchy:

- **Input** (`EstimateRequest`): location, room, item/service, quantity, unit,
  finish tier, labor/material scope, urgency.
- **Output** (`ItemEstimate` → `RoomEstimate` → `ProjectEstimate`): central
  estimate, low/high range, geographic level used, sample support, credibility,
  source basis, and warnings.
- **Aggregation**: item → room → project, **without naively summing the
  uncertainty bounds** (see `estimate_contract.md`).

The full contract is specified in [estimate_contract.md](estimate_contract.md).

## Method now vs. later

**Now (data is sparse):** empirical **medians** with **quantile ranges**,
**hierarchical fallback**, and **credibility weighting**. This is deterministic,
explainable, and reproducible.

**Deferred until the data justifies it:** machine-learning models and fitted
geographic coefficients. The held-out experiments
([external_data_integration.md](external_data_integration.md)) show external
geography does not yet improve accuracy on the current data, and the supervised
data is small and Sarasota-concentrated (mostly Aaron/K5). Revisit ML and
geography only when more representative transactions arrive.

> **Do not present model variance as a confidence interval.** RandomForest (or any
> model) spread is not a statistical CI on this dataset. Ranges come from observed
> empirical quantiles, and are labeled as such.

## Sequenced plan

1. **Unify the transaction schemas.** One `CanonicalTransaction` with a documented
   crosswalk from the historical sources.
2. **Define the estimate contract types** (`EstimateRequest`, `ItemEstimate`,
   `RoomEstimate`, `ProjectEstimate`) with scope fields and a scope taxonomy.
3. **Implement the deterministic median estimator** with credibility, fallback,
   and per-estimate fallback traces.
4. **Add room/item scope fields and taxonomy.**
5. **Expose one estimator contract** to both Projects and the AI agents.
6. **Revisit ML and geography** only after more representative transactions arrive.

## Repository shape

- `src/realbooks_cost_model/data/`: canonical transaction schema + source normalizer.
- `src/realbooks_cost_model/estimation/`: contract types + the deterministic estimator (the product API).
- `src/realbooks_cost_model/features/`, `regions/`, `models/`: cleaning, static regions, baseline RF (research/benchmark only — not the product path).
- `src/realbooks_cost_model/external/`, `experiments/`, `reconciliation/`: governed external data, held-out experiments, expense reconciliation.
- `tests/`, `scripts/`, `data/reference/`, `reports/`: tests, reproducible pipelines, curated data, durable reports.

## Open questions (for Michael / Aaron)

- Confirm the canonical fields the platform emits per transaction (so the schema
  crosswalk matches production, not just the historical extracts).
- What room/item taxonomy do Projects use today, so our scope taxonomy aligns?
- Which categories count as rehab/repair vs. operating expense for budgeting?
- Target geographic level for product decisions once data supports geography.

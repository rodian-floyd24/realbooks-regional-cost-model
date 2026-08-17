# ADR 0020: Activate official state rehab-cost multipliers

- Status: Accepted
- Date: 2026-08-17
- Decision owner: Raymond Odian-Floyd
- Supersedes: the state-pricing portions of ADR 0017 and ADR 0019 for new estimates

## Context

The active property estimator had a provisional state fallback copied from an
undated commercial renovation-cost table. Its source vintage was unknown and
it applied one blended factor to every scope. That was reproducible, but it was
not a sufficiently strong basis for an active nationwide pricing adjustment.

The scope catalog already separates labor-share and material-share engineering
priors. Official public sources can support corresponding state-level signals
without claiming unsupported ZIP or county precision.

## Decision

For new estimates, activate `official-state-rehab-cost-multipliers.v1` using:

- BLS May 2025 OEWS state annual mean wage for Construction and Extraction
  Occupations (`47-0000`) as the labor component; and
- BEA 2024 state Regional Price Parity for Goods as the material component.

Both components are rebased to Florida. The reference table uses a 50/50 blend
for simple comparison, while runtime pricing uses each scope's governed
labor/material shares:

```text
scope_multiplier = labor_share * state_labor_index
                 + material_share * state_material_index
```

The result multiplies the finish-adjusted catalog allowance. The reference
contains exactly 51 jurisdictions: the 50 states and District of Columbia.
Unsupported state or territory codes produce a recorded neutral fallback.

Florida county and zone identity remains active, but the local-zone component
remains `1.00`. Thus Florida resolves to the official Florida state anchor and
does not acquire an unvalidated local premium or discount.

`property-product-contract.v5`, `property-estimate.v5`,
`scope-basket-calculation.v3`, and `geographic-precedence.v2` govern new
estimates. Existing snapshots remain immutable and retain their recorded
earlier policies.

## Governance controls

- Every source URL, vintage, normalized extract hash, and original archive
  hash is recorded in the state multiplier manifest.
- The builder requires exactly one positive labor and goods value for every
  state and DC, reproduces all indexes from the Florida bases, and enforces a
  governed sanity range.
- Runtime loading rejects incomplete coverage, duplicate states, nonmatching
  formulas, non-benchmark roles, or training-truth eligibility.
- Estimate lines record the component indexes, scope shares, formula, and
  effective version used.
- The benchmark cannot be relabeled as a bid, contract, actual, or RealBooks
  transaction truth.

## Consequences

- Geography now informs the displayed line and property allowances outside
  Florida, rather than appearing only as descriptive metadata.
- Labor-heavy and material-heavy scopes can vary logically within the same
  state.
- The commercial undated state table remains historical lineage but is no
  longer an active calculator input.
- State-level adjustment is an explainable starting point, not evidence of
  county or ZIP accuracy. Local activation still requires scope-aligned bids,
  contracts, and final-paid outcomes under the prospective governance gates.

## Reproduction and evidence

The methodology and official artifacts are documented in
[`state_rehab_cost_multipliers.md`](../data_sources/state_rehab_cost_multipliers.md).
The active reference is
[`state_rehab_cost_multipliers.v1.csv`](../../data/reference/state_rehab_cost_multipliers.v1.csv),
with its signed-by-hash build evidence in the adjacent manifest.


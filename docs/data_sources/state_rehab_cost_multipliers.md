# State Rehab-Cost Multipliers

## Status

The state layer is active for new property estimates under
`property-product-contract.v5`. It is a nationwide benchmark prior, not an
observed RealBooks outcome, a contractor quote, or a county/ZIP accuracy claim.
Florida is the exact `1.00000000` reference because Sarasota County is the
governed operational anchor for the current catalog.

## Official inputs

| Component | Official series | Vintage | Runtime role |
| --- | --- | --- | --- |
| Labor | BLS OEWS annual mean wage, Construction and Extraction Occupations (`47-0000`) by state | May 2025 | State labor index |
| Materials | BEA Regional Price Parity, `RPPs: Goods` by state | 2024 | State material index |

The build retains the official download URLs, archive hashes, retrieval date,
and normalized raw extracts. Coverage is exactly the 50 states plus the
District of Columbia. Territories remain neutral unless a separately governed
benchmark is approved.

## Calculation

Each official component is rebased to Florida:

```text
state_labor_index = state BLS construction wage / Florida construction wage
state_material_index = state BEA goods RPP / Florida goods RPP
```

The published reference table reports a transparent 50/50 comparison:

```text
reference_multiplier = 0.50 * state_labor_index
                     + 0.50 * state_material_index
```

The calculator does not force that generic mix onto every rehab item. It uses
the governed labor and material shares in the scope catalog:

```text
scope_multiplier = scope_labor_share * state_labor_index
                 + scope_material_share * state_material_index
line_allowance = resolved_base_allowance * finish_factor * scope_multiplier
```

This means a labor-heavy scope responds more to the BLS index and a
material-heavy scope responds more to the BEA goods index. The shares are
engineering priors and remain visible in estimate lineage; they are not
claimed to be observed splits.

## Geographic precedence

1. Resolve ZIP to state and county with the active HUD-USPS artifact; use the
   Census ZCTA artifact only as the documented fallback.
2. Apply the official state labor/material benchmark.
3. For Florida, retain the stakeholder-approved seven-zone identity but apply
   a local-zone factor of `1.00` until scope-aligned local-price validation.
4. If the state lacks an approved official row, use an explicit neutral `1.00`
   fallback and record that status.

The state component and any future local component remain separate. A future
validated county/zone adjustment can therefore be composed without rewriting
the state evidence or historical estimate snapshots.

## Artifacts and reproduction

- `data/reference/state_rehab_cost_multipliers.v1.csv`: active 51-row reference.
- `data/reference/state_rehab_cost_multipliers.v1.manifest.json`: formula,
  hashes, vintages, range, and eligibility controls.
- `data/raw/public_benchmarks/bls_oews_state_construction_2025.csv`: normalized
  official labor input.
- `data/raw/public_benchmarks/bea_state_goods_rpp_2024.csv`: normalized official
  goods input.

Reproduce or verify the checked-in products offline:

```bash
python scripts/build_state_rehab_cost_multipliers.py --check
```

To refresh the official source vintages, download the two archives named in
the manifest and pass them with `--bls-archive` and `--bea-archive`. A refresh
is a reviewed version change; it must not silently recalculate historical
snapshots.

## Limitations and validation boundary

- BLS state occupation wages and BEA state goods prices are broad market
  signals. They do not measure a specific contractor, supplier, county, ZIP,
  property condition, or scope.
- The result is `benchmark_prior` and is never eligible for training truth.
- State coverage does not establish local accuracy. Bid, approved-contract,
  and documentary final-paid comparisons remain required by the operational
  evidence gates.
- Florida zone multipliers remain neutral. The assignment is approved, but it
  must not be described as a validated Florida pricing difference.

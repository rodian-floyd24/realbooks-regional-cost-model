# Florida Multi-Metro Support Sources

This branch adds a governed scaffold for evaluating whether external public
sources can support Florida multi-metro rehab-cost estimation research. The
goal is to unlock geography tests beyond Sarasota without treating context
data, indexes, or permit valuations as RealBooks invoice truth.

## Governance Position

Internal RealBooks receipts and reconciled invoices remain the preferred and
eventual ground-truth labels. The sources below can only provide benchmark,
context, index, or demand-pressure features until they pass explicit support
and validation gates.

Permit valuations are especially constrained: they are applicant-declared or
self-reported values, not paid invoices. They may help benchmark order of
magnitude by scope and geography, but they are not direct training labels.

## Registry

| Source ID | Provider | Role | Fetch status | Training label |
| --- | --- | --- | --- | --- |
| `orlando_permits` | City of Orlando | External benchmark observation | Optional live sample | No |
| `census_bps` | U.S. Census Bureau | Aggregate market context | Fixture only | No |
| `fdor_parcels` | Florida Department of Revenue | Property context | Fixture only | No |
| `bls_oews` | U.S. Bureau of Labor Statistics | Labor-cost index | Fixture only | No |
| `bls_ppi` | U.S. Bureau of Labor Statistics | Material/time index | Fixture only | No |
| `fhfa_hpi` | Federal Housing Finance Agency | Demand-pressure index | Fixture only | No |

The canonical source manifest is implemented in
`src/realbooks_cost_model/external/florida_multi_metro/source_registry.py`.

## Support Gate

The support report promotes permit benchmark evidence to
`meets_minimum_support` only when the normalized permit benchmark set has:

- At least 3 metros.
- At least 150 residential, labor-intensive, rehab-like benchmark observations.
- At least 30 observations in each supported metro.
- At least 5 distinct normalized scope categories.
- At least 12 months of date coverage.

Until this threshold is reached, permit rows remain `benchmark_only` or
`candidate_multi_metro_support`; context and index sources remain
`context_only`.

## Adapter Scope

The branch includes deterministic fixture-first normalizers for:

- Orlando permit application rows.
- Census BPS aggregate permit rows.
- Florida parcel context rows.
- BLS OEWS metro/trade wage rows.
- BLS PPI material/time index rows.
- FHFA HPI demand-pressure rows.

The Orlando adapter includes a guarded optional live sample helper for the
public Socrata endpoint. Tests do not call the network and no live payloads are
written or committed.

## Current Limitation

This branch does not claim Florida multi-metro support is complete. It creates
the governed path for measuring support. The next research step is to collect
permitted, small, reviewable fixture samples by metro/source and run the support
report against those normalized rows.

## Taxonomy Control

External sources must not create an unbounded rehab-item vocabulary. Permit work
types, source descriptions, cost-guide labels, receipt descriptions, and vendor
line items should be preserved as raw audit fields, then rolled up to the
controlled rehab hierarchy:

`system_group -> controlled_category -> controlled_subcategory -> item_label`

The default model-safe target is `controlled_category`. Subcategories require
support and clear parentage. Raw item labels are never default model targets;
they require explicit whitelist promotion and repeated support. Unknown,
bundled, mixed-scope, or one-off labels should route to manual review or
`other_review`, not become new categories.

## Commands

```bash
pytest -q tests/test_florida_multi_metro_*.py
pytest -q
python -m compileall src tests scripts
python scripts/check_artifact_governance.py
```

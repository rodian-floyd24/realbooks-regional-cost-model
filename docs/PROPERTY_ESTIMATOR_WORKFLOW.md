# Property Estimator Workflow

## Quick mode

Quick mode collects common underwriting answers and creates a proposed basket
of visible Faster Freedom scopes. It is a basket builder, not another
estimator. Review and edit every proposed row before calculation.

## Detailed mode

Detailed mode exposes all 56 scopes, quantity/unit, relevant conditional
construction questions, job type, line contingency, manual override, and
notes. Switching modes preserves the basket. Duplicate scopes retain separate
line identities.

## Results

The primary result shows total allowance, aggregated source-dispersion range,
contingency, scope count, largest categories, and visible warnings. Evidence,
source composition, fallback, formulas, and versions are progressively
disclosed. Cost per property square foot is diagnostic only.

Manual overrides change `effective_scope_allowance`; they never overwrite
`resolved_median_allowance` or any source observation. No prospective accuracy
claim is made.

## Costbook and RealBooks integration boundary

The Insurance costbook pipeline is not wired into this active surface. It
trains/evaluates a separate source-unit target and may support traceable
reporting calculations only after row-level eligibility gates. The current
property product keeps its existing catalog and calculation versions until a
separate promotion decision updates the complete input fingerprint.

Canonical RealBooks rehab exports enter through the transport adapter described
in `docs/architecture/realbooks_rehab_integration.md`. Production fields remain
canonical; richer estimator fields are derived extensions. Historical
`typical_cost` is a `system_allowance`, not an observed outcome, and missing
IDs, values, mappings, or units are never filled with synthetic identifiers or
false zeros.

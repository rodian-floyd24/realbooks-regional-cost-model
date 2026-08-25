# Priority-scope project calculator v1

Status: historical design record, superseded by
`priority_scope_project_calculator_v2.md`.

This v1 design introduced a multi-line Project workflow beside the original
single-scope flow and exposed the then-controlled 56-scope set. The current
`unified-pricing-calculator.v9` interface instead starts from 16 compact
homeowner-project baskets and places
the complete 1,558-scope technical catalog behind explicit Advanced opt-in.
Both designs require positive quantities in governed units and use the same
governed serving adapter and release fingerprints.

Each line reports its all-in unit price, extended total, reconciled labor,
material, equipment and residual allocations, support, pricing method,
evidence status, assumptions, exclusions, warnings, and the honest absence of
a prospectively calibrated interval. Allocations remain inside the all-in
total and are never added again. Project totals contain scope subtotal,
contingency, separately governed fees/adjustments (currently zero), and final
planning total.

Changing a location, scope, or quantity invalidates the stored result.
Exports carry a deterministic fingerprint bound to governed model, evidence,
policy, calculator, allowance, location, scope, and quantity lineage. Full
release and state-table hashes validate loading and UI staleness only.
Governed responses and exports bind a canonical governed-release fingerprint
that excludes the display benchmark, so state-table-only release rebuilds
cannot affect response or export bytes.
ZIP codes stay strings. The UI offers the reviewed outcome intake template but
does not write outcomes into training data.

Geography includes a separately displayed, unapplied provisional state
benchmark. That comparison is UI-only: project response bytes, notes, CSVs,
and PDFs contain no state-benchmark fields or prose. Prior-only lines remain
visibly prior-only. The calculator is suitable for governed research planning;
it is not validated production pricing and makes no superiority claim.

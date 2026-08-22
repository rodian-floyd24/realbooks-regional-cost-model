# Priority-scope project calculator v1

The existing `unified-pricing-calculator.v5` now supports both its original
single-scope workflow and a multi-line project workflow. Project mode collects
state and ZIP, exposes all 56 controlled Faster Freedom scopes, visually marks
the versioned priority registry, requires a positive quantity in the
controlled unit for each selected scope, and uses the same governed serving
adapter and release fingerprints as single-scope mode.

Each line reports its all-in unit price, extended total, reconciled labor,
material, equipment and residual allocations, support, pricing method,
evidence status, assumptions, exclusions, warnings, and the honest absence of
a prospectively calibrated interval. Allocations remain inside the all-in
total and are never added again. Project totals contain scope subtotal,
contingency, separately governed fees/adjustments (currently zero), and final
planning total.

Changing a location, scope, or quantity invalidates the stored result.
Exports carry a deterministic fingerprint bound to model, evidence, release,
state-table, calculator, allowance, location, scope, and quantity lineage.
ZIP codes stay strings. The UI offers the reviewed outcome intake template but
does not write outcomes into training data.

Geography is a provisional post-model state benchmark. Prior-only lines remain
visibly prior-only. The calculator is suitable for governed research planning;
it is not validated production pricing and makes no superiority claim.


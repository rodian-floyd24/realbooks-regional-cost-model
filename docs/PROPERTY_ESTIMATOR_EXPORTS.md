# Property Estimator Exports

CSV exports contain itemized rows, category subtotal rows, a reconciled
property-total row, hierarchy and evidence roles, source composition, mapping
confidence, overrides, contingency, ranges, and calculation versions.

PDF reports contain the property summary, total and planning range, category
subtotals, itemized scope table, visible warnings, assumptions, evidence
appendix, source composition, safe photo identifiers/captions, and versions.
Detailed formulas remain secondary to the underwriting result.

CSV and PDF totals originate from the immutable `PropertyEstimate` result;
exports never recalculate prices. Photos are documentation only and local file
paths are neither stored nor exported.


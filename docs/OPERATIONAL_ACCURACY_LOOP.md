# Operational accuracy loop

## Frozen version contract

The frozen pre-geography baseline is recorded in
`data/reference/regional_pricing_baseline.v1.json`; the active governed runtime
contract is pinned in `data/reference/property_pricing_contract.v1.json`.
`data/reference/property_estimator_product_contract.json` is a retained legacy
contract and is not the active pricing baseline. Each estimate, CSV export, and
operational snapshot carries the calculation, schema, pricing, finish,
geography, market-benchmark, taxonomy, catalog, median artifact, contingency,
application, and product-contract versions. Older snapshots retain their
original versions.

The controlled pilot uses operational schema `v5`, performance policy
`prospective-performance.v5`, and governance gates `operational-gates.v3`.
These versions add documentary final-paid evidence, line-level
amount/quantity/unit proof for both exact and reviewed finals, complete primary
stage chains, and prospective stage-order enforcement.
Legacy stores are never silently stamped as v5. A nonempty database without a
schema-version table is also refused; use a new pilot store or an explicit
reviewed migration so older evidence retains its original semantics.
Database-level uniqueness protects the one-estimate, one-budget, one-contract,
and one-final record per property/project invariants even if two intake requests
race; contractor bids remain intentionally one-to-many.

The UI-neutral operational feedback extension is
`operational-feedback.v1` (ADR 0022). It shares this v5 store and adds
hash-bound lifecycle bindings, typed financial events, documents, and
append-only reviews without rewriting any v5 estimate row. Public/demo use is
served by a distinct read-only adapter. Private research writes require an
explicit temporary fixture or ignored repository `outputs/` SQLite path, an
authenticated tenant/account context, and the hash-verified accepted authority
manifest; environment configuration cannot select a writer.

## Capture sequence

1. Calculate a prospective estimate with stable property and project identifiers.
2. Capture it before reviewing project outcomes. Selected scopes preserve construction and job type, quantity/unit, finish level, inspection completeness, evidence role, fallback, and explicit missing values.
3. Append any user-adjusted budget as a separate record. Never replace the immutable estimator amount with the user's budget.
4. Normalize bids to the 56-scope taxonomy only where the mapping is defensible. Keep the document reference and SHA-256, contractor token, original description, labor/material treatment, quantity/unit, tax, markup, permits, exclusions, mapping confidence, and whether the line amount is gross-inclusive or net-before-add-ons. Leave ambiguous lump sums unmapped. A project-level bid comparison is eligible only when the original document has an immutable hash and each frozen line has exactly one mapped bid line with the same scope, quantity, and unit; labor and material are both covered; confidence is at least 0.80; and no material exclusion remains. Add-ons are summed only when the amount basis says they are not already included.
5. Append the approved contract separately from the bid. Preserve its document reference, approval time, total, accepted-bid lineage, and whether the contract is exact-scope, reviewed/reconciled, unreviewed, or non-comparable.
6. Append approved change orders, invoices, completion state, final paid amount, immutable paid-evidence source/reference/SHA-256, final line amounts, final quantities/units, and variance cause. Then review the final paid total against the immutable original scope. Mark it `exact_original_scope` only when every frozen line has the same final quantity/unit, line amounts reconcile to total paid, accounting ambiguity is resolved, and every approved change order is a pure pricing correction. For changed scope, record a reviewer, review time, method, excluded change-order IDs, and explicit original-scope paid amount under `reviewed_reconciled`. A reviewed result must still allocate the comparable paid amount across every frozen line, at the frozen quantity/unit, with resolved accounting and at least 0.80 mapping confidence. Every approved non-pricing change—including `mixed` and `unresolved` changes—is excluded; pricing-only corrections remain in original scope. The comparable amount must equal total paid minus those excluded changes, and its line allocations must sum back to that amount. Unreviewed, non-comparable, and incomplete line reconciliations never enter accuracy metrics.
7. In the feedback extension, retain quote, accepted bid, contract, change
   order, invoice, receipt/payment, and final-paid records as distinct event
   types. A change order must reconcile separate original-price, added-scope,
   and quantity-growth amounts. Project totals allocate original-scope amounts
   across every frozen line and carry those line allocations through contract,
   price changes, invoice, and final. A changed quantity must be classified as
   quantity growth. Final paid must reconcile contract, every change class, its
   linked invoice, and payment events before it can be reviewed.
8. Apply the existing scope-catalog ratio and robust-peer anomaly policy only
   after exact compatibility checks. Any unreviewed or flagged event has zero
   evaluation/learning weight. Verification is bound to the immutable event and
   evidence hashes plus the current authority, anomaly, catalog, mapping, and
   normalization interpretation; it never transfers to a correction. The
   active project outcome must be completed, and scope/quantity growth remains
   ineligible original-scope truth. Missing status remains `unknown`; payment
   does not imply completion. The accepted catalog cannot be replaced at
   aggregate time.

The default local store is
`outputs/property_operations/property_learning.v5.sqlite`. The versioned path
prevents an older store from blocking capture after a fail-closed schema
upgrade; the retained unversioned/v4 store is never silently reinterpreted. It
follows the repository's ignored-output convention and contains no private
aggregate artifact committed to source control.

Only `prospective_live` records may count toward gates. Eligible estimates are
deduplicated by stable property/project pair. A primary evaluation chain requires
the frozen estimate, an explicitly original-scope user-adjusted budget, a positive
fully mapped bid accepted by the final and contract, a scope-aligned approved
contract, and a line-reconciled final paid amount. Comparable-bid gates require
the complete pre-completion chain and are counted by project; completed outcomes
require the whole chain and are counted by independent property. Demo, fixture,
synthetic, backfill, zero-dollar, partial, cancelled, and ambiguous records are
excluded. Set `REALBOOKS_OPERATIONAL_LEARNING_STORE` to a separate temporary
database for demonstrations.

Prospective timestamps are causal, timezone-aware, and checked at both capture
and score time: estimate calculation ≤ immutable freeze/capture ≤ budget event ≤
budget record ≤ bid receipt ≤ bid record ≤ contract approval/review/record ≤
completion ≤ reconciliation review ≤ recorded outcome. Actual event timestamps
are retained; capture time is never substituted for when a bid was received, a
contract was approved, or work completed. Retrospective evidence cannot enter the
prospective scorecard.

Original contractor document text is private operational evidence. It is stored
only inside the ignored local operational database, is never written to the
median artifact, CSV/PDF aggregate reports, tracked reference manifests, or
committed fixtures, and must not be copied into review documentation.

Construction medians are loaded only when the CSV SHA-256 matches its manifest,
every governed input is present and hashed, and the manifest is production
eligible. The frozen July 31 v1 file is retained as research lineage but is not
served because external and reviewed operational inputs were absent. Until a
complete artifact is built, estimates visibly record
`catalog-fallback.no-median-artifact`.

Reviewed outcomes never mutate an existing median artifact. A rebuild requires
a new artifact version, a recorded promotion decision naming that version, a
new content hash and input manifest, and the ordinary human promotion process.
The frozen research-only v1 version cannot be overwritten.

## Prospective evaluation

The property evaluation service calculates mean absolute error (MAE), median absolute error, WAPE, signed bias, underestimation rate, P90/P95 absolute tail error, low/high interval coverage, and range width. The unambiguous primary signed field is `mean_signed_bias_actual_minus_estimate`: positive means the estimator underpriced the reconciled original scope. The legacy `mean_signed_error` remains estimate minus actual for compatibility.

Results are separated by the complete frozen product-version contract before aggregation. Standard cuts are scope basket, category basket, finish level, evidence level, and selected geography. A multi-scope project remains a deterministic basket label; project-total error is not falsely assigned to each individual scope. User-adjusted budget, fully comparable bid, and scope-aligned approved contract are supplementary stage comparisons against the same reconciled final. They never replace original-estimate accuracy. The report separately emits estimate→bid, bid→final, and estimate→final transition metrics. Interval coverage and range width are reported only for the original estimator against the final, never for a transition or budget/bid/contract stage comparison.

When a frozen estimate contains line-level manual overrides, the scorecard also
reports the untouched system amount and the user-override amount on the same
eligible projects. The signed override delta is preserved, so future analysis
can test whether human adjustments improve error rather than silently mixing
them into model accuracy. This scorecard delta is the whole-property
post-contingency difference; the persistence event separately labels its line
delta basis as `line_pre_contingency`.

Planning dispersion is not called calibrated uncertainty. Coverage is unavailable until comparable completed outcomes exist. Estimates, bids, and finals retain distinct provenance.

Run the read-only scorecard with (the runner opens an existing v5 SQLite store
in read-only mode and does not create or stamp schema rows):

```bash
python scripts/run_property_prospective_pilot.py \
  --store outputs/property_operations/property_learning.v5.sqlite \
  --output outputs/reports/property_scope_aligned_prospective_pilot.json
```

If no eligible reviewed final exists, the report returns
`NO_SCOPE_ALIGNED_OUTCOMES`. It does not fail, convert missing outcomes to zero,
or substitute retrospective rows.

## Governance gates

| Gate | Requirement | Permitted result |
| --- | ---: | --- |
| Intake validation | 25 complete prospective estimates | Evaluate workflow completeness |
| Bid comparison | 20 projects with comparable bids | Measure estimate-to-bid error |
| Early outcomes | 15 completed projects | Diagnostic analysis only |
| Calibration candidate | 30+ independently linked completed properties | Test interval calibration |
| Accuracy claim | Larger, stable, multi-market prospective sample and Raymond's decision | Consider an external claim |

These thresholds are governance gates, not permanent statistical laws. Passing them never auto-promotes evidence. Promotion additionally requires comparable scope/quantity, real property/project linkage, temporal validity, resolved accounting, enough independent properties, and prospective improvement over the current fallback.

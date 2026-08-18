# Insurance costbook reporting methodology

## Deterministic calculation

`insurance-costbook-reporting.v1` selects exactly one row by immutable
`source_record_id`, exact effective period, and exact costbook version. It
requires both `authoritative_costbook_training_truth` provenance and the
distinct `authoritative_reporting_costbook` role, `RealBooks_Aaron` authority,
row-level reporting eligibility, USD currency, resolved unit/scope semantics,
and unknown geography. There is no temporal, synthetic, hierarchy, or
geographic fallback.

All money uses `Decimal`. The extended result is source unit cost multiplied
by the requested quantity and rounded to cents with `ROUND_HALF_UP` under
`usd-cent-half-up.v1`. Material, labor, and equipment extensions must reconcile
exactly to the reported total; any source one-cent component residual is shown
as an explicit reconciliation adjustment. A component-blank approved row is
reported as a lump-sum soft-cost component.

Every result retains the costbook version, calculation and rounding versions,
source file SHA-256, worksheet, Excel row, source-record identifier, authority,
and a deterministic lineage identifier. Rerunning the same request and source
produces byte-identical JSON.

This is an implementation of the RealBooks-approved costbook reporting
methodology. It does not select a tax treatment or depreciation class and is
not legal or tax advice. Production use still requires RealBooks approval of
the downstream reporting presentation and access controls.

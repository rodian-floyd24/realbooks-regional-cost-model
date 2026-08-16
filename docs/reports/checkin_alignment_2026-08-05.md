# August 5 check-in alignment review

Review date: 2026-08-13

Source: *Realbooks Check-in — 2026-08-05 09:00 EDT — Notes by Gemini*

Overall status: **Core framework aligned; controlled pilot not yet complete.**

This review distinguishes implemented code and governed reference data from
external dependencies, unvalidated price claims, and real-world evidence that
does not yet exist. “Implemented” does not mean locally accurate or ready for
an external superiority claim.

## Action-item status

| Owner in notes | Action | Status | Repository evidence / remaining condition |
| --- | --- | --- | --- |
| Raymond | Apply state multipliers | **Implemented** | Fifty state rows are rebased to the Florida source index, carry row-level lineage, and are labeled provisional benchmark adjustments. Runtime precedence is technically reviewed Florida county mapping (stakeholder review pending; neutral 1.00) → state → national/default 1.00. |
| Raymond | Map ZIP codes to counties with HUD 2022 Q4 | **Prepared; externally blocked** | The authenticated acquisition adapter, CLI default, blocked manifest, vintage validation, ambiguity policy, and matching 2010 Census county identity source are implemented. The official national HUD artifact is absent because no registered bearer token is available. Runtime therefore remains on the explicitly incomplete seven-ZIP prototype subset. |
| Raymond | Define coarse Florida regions | **Technical framework complete; stakeholder review pending** | All 67 Florida counties map uniquely to seven agreed coarse regions. County FIPS, stable `pricing_zone_id`, and display name are separate. The rows passed Codex-assisted technical identity and assignment checks; no human approval is claimed. All price multipliers remain 1.00 pending stakeholder review and local evidence. |
| Aaron | Develop user-delta / actual schema | **Implemented technically; no live evidence yet** | Property persistence v3 stores queryable state/county/zone identity and unique append-only line override events. Operational schema v5 separately stores frozen estimate, user budget, bid, approved contract, and documentary final-paid actual. Performance policy v5 reports a cohort-wide untouched-system metric and separately compares manual overrides on the affected projects. The local default v5 pilot store contains zero records as of 2026-08-13; no external live store was supplied. |
| Aaron | Propose post-summer continuation | **Not repository-verifiable** | Executive consultation and engagement continuation are organizational actions. No tracked decision or supplied confirmation proves completion. |

## Decision alignment

### Controlled pricing workflow

- The estimator uses 56 governed scopes with explicit positive quantity, unit,
  and catalog basis. Whole-property square footage is diagnostic only and does
  not change the allowance.
- Manual line overrides retain original amount, replacement amount, signed
  delta, reason, and timestamp. Project budgets, contractor bids, approved
  contracts, and final-paid actuals remain separate evidence stages.
- Public benchmarks and synthetic rows are benchmark/prior evidence only. They
  do not overwrite serving catalog prices and cannot masquerade as completed
  RealBooks transactions.
- Range plumbing is implemented, but source coverage is incomplete. Only one
  of 56 static catalog rows has a complete native low/high range; public scope
  guardrails cover only a subset. The UI correctly reports an incomplete range
  instead of inventing bounds.

### Geography

- When resolved, county identity and pricing-zone identity are separate and
  retained in current v4 estimate snapshots. Unresolved, default, and non-Florida
  estimates can legitimately have a null county or zone. The estimate database
  also has indexed state, county FIPS, and pricing-zone ID columns for querying
  without rewriting historical JSON.
- ZIP-to-county resolution retains every membership in the prepared national
  schema, uses highest residential ratio (total-address ratio fallback), and
  preserves allocation ratio, method, source version, and ambiguity.
- County-resolution provenance is visible in JSON, CSV, PDF, and the app.
- Outside Florida, only state precision is claimed. All state values remain
  provisional benchmark adjustments and are excluded from training truth.

### Feedback and validation

- The operational capture path is usable at the versioned default
  `outputs/property_operations/property_learning.v5.sqlite`; the prior empty v4
  file is retained and never silently upgraded.
- Accuracy reporting requires the complete prospective chain: frozen estimate,
  original-scope user budget, comparable accepted bid, approved contract, and
  scope-reconciled documentary final paid amount.
- The local default v5 pilot store has no completed eligible properties as of
  2026-08-13, and no external live store was supplied. The product contract
  therefore permits no local-accuracy or competitor-superiority claim.

## Corrections to the meeting narrative

1. **The frozen catalog is not Sarasota-observed pricing.** Its historical
   source is a St. Louis/Midwest investor rule-of-thumb workbook. Sarasota is
   the operational policy anchor, and transfer accuracy is unvalidated.
2. **Broad 2019/2020-to-current inflation normalization is not active.** The
   frozen estimator preserves source values unchanged. A provisional CPI helper
   exists outside the active calculator, and a permit research diagnostic can
   restate older material values, but neither supports the claim that all legacy
   installed prices are current-market normalized.
3. **Completed historical jobs do not yet validate the 56 controlled scopes.**
   Historical accounting rows lack the exact scope IDs, quantities, and units
   required for direct scope-aligned accuracy evidence.
4. **The illustrative Florida 1.02 / 0.99 / 0.98 factors are not activated.**
   County assignments passed Codex-assisted technical checks, but stakeholder
   review is pending and no human approval is claimed. Every Florida price
   multiplier remains 1.00 pending stakeholder review and evidence.

Recommended stakeholder wording:

> The calculator now has a governed scope, geography, and feedback framework.
> State adjustments are provisional benchmark priors, Florida county mappings
> remain neutral pending stakeholder review and validation, and national ZIP-to-county activation is
> waiting on the official HUD 2022 Q4 artifact. The current catalog is a frozen
> investor prior—not locally validated Sarasota pricing—and no accuracy or
> competitor-superiority claim is authorized until prospective outcomes pass.

## Remaining gates

1. Supply a registered HUD User bearer token, acquire the official complete
   2022 Q4 `query=All` ZIP-to-county response, validate it against the 2010
   Census county Gazetteer, pin hashes, and explicitly activate it.
2. Record real prospective chains and reach the documented 25-estimate,
   20-comparable-bid, 15-early-outcome, and 30-property calibration gates.
3. Give every legacy price a source economic date and introduce a new versioned
   labor/material temporal-adjustment policy; do not rewrite the frozen baseline.
4. Obtain inclusion-matched, governed ranges for the remaining scopes.
5. Obtain an external status from Aaron/leadership on project continuation.

## Verification commands

```bash
pytest -q
python -m compileall src tests
python scripts/build_faster_freedom_scope_catalog.py --check
python scripts/generate_kitchen_scope_discrepancy_report.py --check
```

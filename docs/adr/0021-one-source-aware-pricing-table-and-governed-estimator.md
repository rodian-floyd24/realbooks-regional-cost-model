# ADR 0021: One source-aware pricing table and governed estimator

<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->
## Unified pricing release truth (generated)

- Release: `unified-pricing-release.2026-08-19.v2` (effective `2026-08-19`).
- Governance policy: `unified-pricing-governance.2026-08-23.v2`; current release facts remain authoritative in the hash-bound release manifest.
- Model: `unified-source-aware-pricing-hierarchy.v2`; canonical evidence contract `canonical-pricing-evidence.v1`; evaluation `unified-pricing-head-evaluation.v1`.
- Private-local required assets: model `artifacts/unified_pricing_estimator.v1.json` via `REALBOOKS_UNIFIED_PRICING_MODEL`; evidence `data/processed/pricing/canonical_pricing_evidence.v1.csv` via `REALBOOKS_CANONICAL_PRICING_EVIDENCE`; dispositions `data/processed/pricing/unified_pricing_dispositions.v1.csv` via `REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`; evaluation `data/processed/pricing/unified_pricing_evaluation.v1.json` via `REALBOOKS_UNIFIED_PRICING_EVALUATION`; release `data/manifests/unified_pricing_release.v2.json` via `REALBOOKS_UNIFIED_PRICING_RELEASE` with digest `REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`; state multipliers `data/reference/florida_rebased_state_multipliers.v1.csv` via `REALBOOKS_STATE_MULTIPLIERS`; governance policy `data/policies/unified_pricing_governance.v1.json`.
- Population: 13,520 source records, 53,191 target-aware evidence records, 19,552 estimator-admitted, and 33,639 excluded.
- Source populations (source/evidence): Insurance 11,649/51,208; Faster Freedom 56/168; K5 1,202/1,202; RealBooks 613/613.
- Insurance mapping status: All Insurance families were deterministically reconciled and governed; three are currently approved for pricing and the remaining 11,515 are safely quarantined pending review. Current review evidence records 0 human-reviewed decisions; 0 human-reviewed approvals.
- Calculator: `unified-pricing-calculator.v8`; allowance calculation `unified-pricing-allowance.v6`; contingency `0.10`; default trust mode `governed_recommendation`.
- Public lookup disclosure: `public-pricing-lookup-disclosure.v1`; minimum 3 rows and 3 independent families; singleton cells `forbidden`; published levels `namespace_action_unit`; complementary suppression `single_non_overlapping_hierarchy_level_only`.
- Public choice disclosure: `public-pricing-choice-disclosure.v1`; minimum 3 rows and 3 independent families on the exact sanitized projection; singleton projections `forbidden`; descriptions `omit_row_descriptions`; identifiers `sha256_of_sanitized_public_projection`.
- Public value coarsening: `public-pricing-value-coarsening.v1`; monetary bucket `5.00`; labor-productivity bucket `0.25`; private-target reproduction `forbidden`.
- `base_unit_cost`: class `rejected`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Candidate estimate`.
- `scope_job_cost`: class `prior_only`, evaluation `not_promoted`, production promotion `absent`; internal-research label `Planning prior`.
- Production-promoted heads: none.
- Governed recommendation mode fails closed for the current product heads; it returns no recommended monetary result without a valid reviewer-approved, versioned, hash-bound promotion record.
<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->

- Status: Accepted
- Date: 2026-08-18
- Decision owner: RealBooks product direction supplied by Raymond
- Historical boundary: this ADR preserves the architectural decision; the
  generated release-truth block and linked v2 manifest are authoritative for
  current populations, versions, head status, and operational controls.

## Context

Insurance, Faster Freedom, K5, and the canonical RealBooks rehab graph describe
different evidence roles and financial grains. Treating each source as a
competing pricing application hides their shared purpose. Pooling their raw
amounts into one undifferentiated label would be equally unsafe: an Insurance
unit cost, a K5 billing-event total, a Faster Freedom planning prior, and a
RealBooks system allowance are not interchangeable outcomes.

## Decision

1. Build one `canonical-pricing-evidence.v1` table. Every source record is
   retained in at least one target-aware evidence row with source, authority,
   financial stage, unit, scope namespace, adjustment, eligibility, and
   disposition lineage.
2. Build one `unified-source-aware-pricing-hierarchy` estimator artifact family.
   Incompatible grains remain internal compatibility heads; they are not
   separate applications and never silently pool across targets or units.
3. Raw `source_system`, `source_role`, and `authority` control authorization,
   eligibility, weighting, and diagnostics; they are not unconstrained
   predictors. `governed_namespace_key` intentionally participates in fallback
   as a scope-identity/compatibility firewall so an unbridged source namespace
   cannot pool with another. Each source/family receives bounded mass so
   Insurance row volume cannot dominate merely by repetition.
4. Insurance supplies authoritative unit/component/crew targets after its row
   gates. Faster Freedom supplies only approved CPI-adjusted, native-namespace
   prior anchors. K5 supplies transaction-total and line-item-total supervision
   in its native heads. RealBooks `typical_cost` may enter only the
   `system_allowance_calibration` head after complete graph, reviewed mapping,
   unit, and quantity gates. Insurance `crew_code` and `crew_trade` remain
   explicit and condition only the most-specific crew-rate hierarchy level;
   they do not alter broader fallbacks or non-crew heads.
5. Scope namespaces remain separate unless a reviewed cross-source bridge is
   explicitly versioned. A name resemblance does not establish identity.
6. Split assignment is deterministic by leakage group. Evaluation truth is
   supervised evidence only; prior anchors and system allowances are never
   scored as final-paid outcomes. Synthetic rows remain excluded.
7. No geographic predictor is authorized by this decision. Insurance has
   unknown geography; Faster Freedom's St. Louis history explains the CPI
   reference only; RealBooks rows are ineligible; K5 native location metadata
   remains outside this estimator's prediction features. The calculator may
   display the separately governed `florida-rebased-state-multipliers.v1`
   table after the base lookup as an unapplied research comparison. That layer
   remains a provisional benchmark prior and cannot be represented as learned
   state, county, ZIP, observed-outcome evidence, or recommended arithmetic.
8. The unified Streamlit calculator must load the exact fingerprinted canonical
   table and model, serve only supported heads, and fail closed. It has no
   legacy or synthetic fallback; its unapplied state benchmark must be
   version/hash bound and explicit in lineage.

## Consequences

The governed local build preserves every source in target-aware evidence and
keeps the development-database RealBooks reconstruction explicit without
claiming it is a verified production point-in-time snapshot. Current admission
counts and head consequences belong only to the generated release truth.

The candidate artifact and calculator are available for internal testing, but
they are not production-promoted and establish no contractor-bid, final-paid,
geographic, tax-advice, or production-accuracy claim. Production database writes
remain outside the decision. The privacy-safe aggregate release record is
`data/manifests/unified_pricing_release.v2.json`.

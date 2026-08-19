# ADR 0021: One source-aware pricing table and governed estimator

- Status: Accepted
- Date: 2026-08-18
- Decision owner: RealBooks product direction supplied by Raymond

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
2. Build one `unified-source-aware-pricing-hierarchy.v1` estimator artifact.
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
   apply the separately governed `florida-rebased-state-multipliers.v1` table
   after the base lookup. That layer remains a provisional benchmark prior and
   cannot be represented as learned state, county, ZIP, or observed-outcome
   evidence.
8. The unified Streamlit calculator must load the exact fingerprinted canonical
   table and model, serve only supported heads, and fail closed. It has no
   legacy or synthetic fallback; its post-model state adjustment must be
   version/hash bound and explicit in lineage.

## Consequences

The governed local build contains 13,520 source records expanded to 53,079
target-aware evidence records. The 613 RealBooks rows are preserved but have
zero estimator admissions. They came from a development-database
reconstruction of the 116-calculation count gate, not a verified production
point-in-time snapshot. This prevents RealBooks allowance calibration while
still making the missing evidence explicit.

The candidate artifact and calculator are available for internal testing, but
they are not production-promoted and establish no contractor-bid, final-paid,
geographic, tax-advice, or production-accuracy claim. Production database writes
remain outside the decision. The privacy-safe aggregate release record is
`data/manifests/unified_pricing_release.v1.json`.

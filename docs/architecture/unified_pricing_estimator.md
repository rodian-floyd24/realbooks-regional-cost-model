# Unified source-aware pricing architecture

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

Date: 2026-08-18

## One product, source-aware evidence

Insurance, Faster Freedom, K5, and RealBooks are inputs to one governed pricing
system. They do not become four applications, and they are not forced into one
financial label.

```mermaid
flowchart TB
  INS["Insurance 2026 Q2<br/>authorized unit/component truth"]
  FF["Faster Freedom<br/>CPI-adjusted planning prior"]
  K5["K5<br/>historical billing totals"]
  RB["RealBooks rehab graph<br/>system allowances"]
  TABLE["Canonical pricing evidence v1<br/>source + role + grain + unit + scope + disposition"]
  FIREWALL["Governance firewall<br/>hash · role · mapping · unit · conflict · synthetic · geography"]
  MODEL["One governed estimator artifact<br/>target-aware compatibility heads"]
  APP["Unified Streamlit calculator<br/>exact artifact/table fingerprints"]

  INS --> TABLE
  FF --> TABLE
  K5 --> TABLE
  RB --> TABLE
  TABLE --> FIREWALL --> MODEL --> APP
```

The canonical table grain is one `(source record, target kind)` pair. A single
Insurance assembly can therefore emit unit-cost, material, labor, equipment,
manhours, and embedded-rate evidence without pretending those targets are one
number. The canonical contract preserves raw `crew_code` and `crew_trade` for
the crew targets instead of collapsing different crews that share a scope. Every
source record emits at least one evidence row, including an
explicit quarantined or incompatible row when it cannot train.

## Compatibility heads

One serialized estimator owns all heads. A head exists because financial or
unit semantics differ, not because its source is a competing application.

| Head family | Compatible evidence |
|---|---|
| Base/source-unit cost | Insurance supervised truth; bounded Faster Freedom native-unit priors |
| Source-basis job cost | Faster Freedom fixed-job priors |
| Components and crews | Insurance material, labor, equipment, manhours, and embedded crew rates |
| Historical totals | K5 transaction and line-item totals, in separate native heads |
| Allowance calibration | RealBooks `system_allowance` only after governed graph/scope/unit/quantity admission |

Fallbacks remain within the same compatibility partition and normalized unit.
`square_foot` cannot fall back to `each`; a transaction total cannot become a
unit price; a system allowance cannot become final-paid truth.

## Scope identity

`source_scope_key` is
`<scope_namespace>:<scope_catalog_version>:<scope_id>`. Insurance and Faster
Freedom use distinct namespaces. `canonical_scope_key` is populated only by an
approved, versioned cross-source bridge. Faster Freedom's reviewed native scope
identity is enough to use it as a bounded prior inside its namespace; it does
not establish an Insurance or RealBooks identity.

## Weighting and leakage control

- Source mass is normalized inside each compatibility head.
- Evidence families receive equal mass within a source; duplicate rows divide
  rather than multiply family mass.
- Faster Freedom is capped at 20% source mass when one supervised source is
  present.
- Whole `leakage_group_id` groups are assigned by deterministic SHA-256 hash.
  Random row splitting and leakage-group overlap are forbidden, with overlap
  audited separately for each source. `evidence_family_id` controls weighting
  and is explicitly not treated as a blanket split key. K5 or RealBooks
  weighting-family labels may span partitions when distinct source-native
  leakage groups justify it; the allowed overlap and explanation are recorded.
  Insurance and Faster Freedom must have zero weighting-family overlap.
- Only supervised targets are evaluation truth. Prior anchors and calibration
  targets are fit-only evidence.

Raw `source_system`, `source_role`, and `authority` plus geography are excluded
as unconstrained predictors. `governed_namespace_key` intentionally remains in
the hierarchy as a scope-identity/compatibility firewall: it prevents an
unbridged namespace from borrowing another namespace's fallback and does not
act as a learned raw-source coefficient. The crew-hourly-rate head alone adds
`crew_code` and `crew_trade` to its most-specific
`crew_scope_action_unit_tier_material` lookup; every broader fallback and every
other head retains the standard hierarchy.

## Serving boundary

Run the internal candidate with local, hash-matched artifacts:

```bash
export REALBOOKS_PRICING_ASSET_MODE=private_local
python scripts/run_unified_pricing_app.py -- --server.headless true
```

The defaults are
`data/processed/pricing/canonical_pricing_evidence.v1.csv`,
`data/processed/pricing/unified_pricing_dispositions.v1.csv`,
`data/processed/pricing/unified_pricing_evaluation.v1.json`,
`artifacts/unified_pricing_estimator.v1.json`, and the required tracked release
`data/manifests/unified_pricing_release.v2.json`. Override them with
`REALBOOKS_CANONICAL_PRICING_EVIDENCE`,
`REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`,
`REALBOOKS_UNIFIED_PRICING_EVALUATION`,
`REALBOOKS_UNIFIED_PRICING_MODEL`, and
`REALBOOKS_UNIFIED_PRICING_RELEASE`. A release-path override additionally
requires its independently supplied expected digest in
`REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`. The state table defaults to
`data/reference/florida_rebased_state_multipliers.v1.csv` and may be overridden
with `REALBOOKS_STATE_MULTIPLIERS`. The calculator checks the local model,
evidence, disposition, evaluation, and state-table hashes against their release
records.
Missing files, hash drift,
unsupported heads,
unseen units, synthetic lineage, or geographic prediction fields produce an
explicit abstention/setup error. No older estimator is used as a fallback.

The app reads only the evidence columns needed to build choices, uses the
hash-pinned precomputed admitted/excluded ledger, and caches loaded assets by
their exact content-hash tuple. This improves cold start without weakening the
governance decision or trusting an unpinned cache.

The public export boundary uses the release-governed disclosure and value-
coarsening controls shown in the generated truth block. It deterministically
reconstructs the private model and disposition ledger from retained canonical
evidence before export, suppresses lower-support cells, and selects only
governed interior bucket points. A public lookup value is never equal to any
admitted private target value; a bucket whose candidates all collide is
omitted. Rebinding fabricated hashes cannot bypass reconstruction.

The interaction defaults to a multi-scope Project basket assembled through
governed priority-scope default, explicit full-catalog search, technical detail
only when the price differs, quantity,
and unit fields. A Quick estimator preserves the single-scope path on the same
adapter. Model amount, optional user override, and delta stay separate; any
output-affecting edit hides stale totals, notes, and downloads. The estimator
first produces a geography-neutral base price. The
`florida-rebased-state-multipliers.v1` provisional benchmark is displayed as a
separate, unapplied research-comparison layer; it does not enter prediction
features or governed arithmetic and does not claim county/ZIP or
observed-contractor precision. Four currency outputs show the geography-neutral
unit price, extended price, fixed 10% contingency, and a policy-labelled total
when one is permitted. The
matched lookup cell carries its actual raw-row, independent evidence-family,
source-family, and source-list counts; hierarchy, artifact version, and fallback
are visible, while hashes and full lineage stay in one optional expander.
Unavailable components remain nonmonetary. Exact calculated response bytes
drive the table, immutable note, CSV, and wrapped/paginated PDF, and every
rendered monetary/evidence field is fingerprint-checked. A governed abstention
carries no monetary total. ZIP-state conflicts block through the weighted
identity contract; the release pins the exact contract and crosswalk
path/hash/version, ambiguity/vintage are visible, and identity does not affect
price. The input/artifact/state signature
removes stale output before a changed request can be mistaken for a current
result.

The calculator is an internal candidate, not a customer quote engine or a
production accuracy claim. It performs no database write.

The model is local/private-derived even though it contains no raw source table.
Singleton-support lookup cells can reproduce exact source values. Keep the
serialized model ignored; only aggregate hashes, counts, controls, and metrics
in the release manifest/report are privacy-safe to track.
# Geography identity and market effects

Geography has three independently replaceable layers. `geographic_identity`
retains weighted ZIP memberships and never changes price;
`provisional_benchmark_overlay` names the legacy state research comparison; and
`learned_market_effect` remains component-specific, zero-weight, and
`NOT_READY` until reviewed final-paid evidence clears a leakage-safe future
evaluation and separate promotion decision. The machine-readable contract is
`data/contracts/governance/geography_market_challenger.v1.json`, with the
current null result in `reports/geography_market_challenger.v1.json`. One
allocation validator enforces the complete 1.0 total and 0.01 selected-state
threshold across supported calculator and estimator paths. Market fit inputs
use strict booleans, equal-weight independent outcome units, and a digest over
all material fit/split values so identity or date mutations cannot preserve a
nominal training binding.

The provisional comparison is rendered only in the calculator UI. Governed
project response bytes, immutable notes, CSVs, and PDFs exclude its fields and
prose; it is neither contributing evidence nor part of exported arithmetic.

# Account personalization research boundary

Account spending personalization is a fourth, private research layer after the
governed baseline and any independently promoted market effect. It is
disabled by default and currently `NOT_READY`: zero same-account reviewed
final-paid outcomes qualify, the applied factor is 1.0, and no real account
factor artifact exists. The accepted serving response and its fingerprint stay
byte-exact when the feature is off; the calculator payload, immutable note,
CSV, and PDF do not accept a personalization input.

The governed contract is
`data/contracts/governance/account_personalization_research.v1.json` and the
public-safe null result is
`reports/account_personalization_research.v1.json`. Private research requires
a tenant predicate at the storage read, a digest over all qualification inputs,
eligibility requalification before fit and future metrics, exact scope/amount/version/market
compatibility, normalized original-scope final-paid outcomes, independent-unit
support, empirical shrinkage toward 1.0, caps, and a strict entity-disjoint
future evaluation. Policy parameters are immutable within their hash-bound
version. A private unique-account registry is receipt-bound to an authoritative
as-of enumeration and its source/version/query assertion, binds every candidate
evaluation, rejects altered subsets, and produces account-weighted,
row-weighted, and support-band aggregates.
Authorized views parse amounts from the fingerprinted baseline response and
require an external authenticated access-control assertion bound to the tenant
and reproduced result. Manual overrides remain preference evidence only. A
calculated candidate is side by side with both baselines and cannot retrain,
promote, or apply itself.

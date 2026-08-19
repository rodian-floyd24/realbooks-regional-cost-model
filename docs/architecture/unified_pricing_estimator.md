# Unified source-aware pricing architecture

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

## Current population and limitation

The governed local build has 13,520 source records and 53,079 target-aware
evidence records:

| Source | Source records | Evidence records | Governed meaning |
|---|---:|---:|---|
| Insurance 2026 Q2 | 11,649 | 51,208 | Authorized costbook targets; not observed outcomes |
| Faster Freedom | 56 | 56 | CPI-adjusted native-namespace priors |
| K5 | 1,202 | 1,202 | Native historical billing totals; zero direct unit labels |
| RealBooks | 613 | 613 | Development reconstruction; system allowances; zero eligible |

The RealBooks cohort reproduces the 613-item/116-calculation count using a
development-database reconstruction. It cannot prove identical August 16
membership or a production point-in-time snapshot. Zero rows pass all graph,
reviewed mapping, unit, and quantity gates, so the current model makes no
RealBooks allowance-calibration claim.

## Serving boundary

Run the internal candidate with local, hash-matched artifacts:

```bash
streamlit run app/unified_pricing_calculator.py
```

The defaults are
`data/processed/pricing/canonical_pricing_evidence.v1.csv`,
`data/processed/pricing/unified_pricing_dispositions.v1.csv`,
`artifacts/unified_pricing_estimator.v1.json`, and the required tracked release
`data/manifests/unified_pricing_release.v1.json`. Override them with
`REALBOOKS_CANONICAL_PRICING_EVIDENCE`,
`REALBOOKS_UNIFIED_PRICING_DISPOSITIONS`,
`REALBOOKS_UNIFIED_PRICING_MODEL`, and
`REALBOOKS_UNIFIED_PRICING_RELEASE`. A release-path override additionally
requires its independently supplied expected digest in
`REALBOOKS_UNIFIED_PRICING_RELEASE_SHA256`. The state table defaults to
`data/reference/florida_rebased_state_multipliers.v1.csv` and may be overridden
with `REALBOOKS_STATE_MULTIPLIERS`. The calculator checks the local model,
evidence, disposition, and state-table hashes against their release records.
Missing files, hash drift,
unsupported heads,
unseen units, synthetic lineage, or geographic prediction fields produce an
explicit abstention/setup error. No older estimator is used as a fallback.

The app reads only the evidence columns needed to build choices, uses the
hash-pinned precomputed admitted/excluded ledger, and caches loaded assets by
their exact content-hash tuple. This improves cold start without weakening the
governance decision or trusting an unpinned cache.

The interaction is deliberately narrow: select one complete controlled scope
and state, enter quantity and a governed unit, and calculate. The estimator
first produces a geography-neutral base price. The
`florida-rebased-state-multipliers.v1` provisional benchmark is applied as a
separate post-model policy layer; it does not enter prediction features and
does not claim county/ZIP or observed-contractor precision. Four currency
outputs show state-adjusted unit price, extended price, fixed 10% contingency,
and final allowance. The
matched lookup cell carries its actual source-system list; hierarchy, artifact
version, and fallback are visible, while hashes and full lineage stay in one
optional expander. The input/artifact/state signature removes stale output before a
changed request can be mistaken for a current result.

The calculator is an internal candidate, not a customer quote engine or a
production accuracy claim. It performs no database write.

The model is local/private-derived even though it contains no raw source table.
Singleton-support lookup cells can reproduce exact source values. Keep the
serialized model ignored; only aggregate hashes, counts, controls, and metrics
in the release manifest/report are privacy-safe to track.

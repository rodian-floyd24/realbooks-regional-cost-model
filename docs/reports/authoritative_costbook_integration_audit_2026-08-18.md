# Authoritative Costbook and RealBooks Integration Audit

Date: 2026-08-18

Branch: `codex/authoritative-costbook-realbooks-integration`

Starting commit: `76c7c0fb0e64b98e1203c462205492638a30301c`

## Executive finding

The Insurance 2026 Q2 source is ready for its governed base-unit-cost training
lane and deterministic RealBooks-approved reporting calculations, with explicit
limitations. The candidate is not promoted into the active property estimator.
It does not establish contractor-bid, final-paid, geographic, or production
accuracy.

VPN connectivity was restored and the transport-neutral RealBooks rehab lane
was executed against the authorized development database in an asserted
read-only, repeatable-read transaction. The current cohort is 652 items across
124 active linked calculations. A reconstruction using an exclusive August 17
item-creation cutoff reproduces 613/116; it is not an immutable August 16
snapshot. Private source rows and development-database canonical UIDs remain
gitignored; production identity is not inferred from that environment.

All 613 development-database reconstruction records now have strict
dispositions: 607 rejected and 6 unmatched, with zero admitted. Canonical-UID
discovery produced review-only candidates for 474 items and left 139 unmatched;
no name-only candidate or production identity was approved. Production writes
remain outside this adapter's scope.

## Source verification

The exact Insurance workbook is pinned by SHA-256
`6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b`.
The adapter resolves OOXML shared strings and treats shared-string index `22`
as the source's empty string, not as a numeric cost.

| Check | Recomputed result |
|---|---:|
| Worksheet | `Costbook Export` |
| Data rows / source columns | 11,649 / 10 |
| Formula cells | 0 |
| Componentized rows reconciled within $0.01 | 11,619 / 11,619 |
| Parseable crew rows | 10,441 |
| Crew rows reproducing labor within 5% | 10,436 / 10,441 |
| Source units | 26 |
| Exact-duplicate groups / rows | 19 / 40 |
| Conflicting natural-key groups / rows | 80 / 193 |
| Negative material values / negative lump totals | 5 / 4 |
| Component-blank soft-cost candidates | 30 |

The binding roles are `authoritative_costbook_training_truth` and
`authoritative_reporting_costbook`, under authority `RealBooks_Aaron`. The
workbook is not an observed transaction, contractor bid, invoice, or final-paid
outcome. Its geography precision is `unknown`.

## Adapter dispositions

Every source row is preserved with a deterministic identifier and either an
eligible or quarantined disposition.

| Result | Rows | Share |
|---|---:|---:|
| All source rows | 11,649 | 100.00% |
| Training/reporting eligible | 3,950 | 33.91% |
| Quarantined | 7,699 | 66.09% |
| Resolved approved unit | 11,007 | 94.49% |
| Approved controlled scope/reporting category | 6,478 | 55.61% |

Quarantine reasons can overlap. They include 5,171 taxonomy mappings requiring
review, 3,689 unresolved work actions, 642 unapproved units, 193 rows in
conflicting natural-key groups, 21 redundant exact-duplicate rows, and one
missing category. Negative amounts are retained only with an explicit
deduction/credit semantic. The positive base-cost target excludes non-positive
adjustments, while reporting preserves eligible deductions with lineage.

Generated private tables remain ignored and local-only:

| Table | Rows | SHA-256 |
|---|---:|---|
| Canonical all rows | 11,649 | `9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989` |
| Training/reporting eligible | 3,950 | `86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d` |
| Quarantine | 7,699 | `7fafc1c0e1cf239c05635c023673af246d584718f7a618c1cce548a27b994461` |

## Training evaluation

Target A uses `lump_sum_cost` per normalized source unit. Synthetic rows,
geographic features, reporting outputs, and evaluation-partition rows are
excluded. The deterministic `insurance-item-family.v1` split keeps related
variants together: 2,723 training rows, 413 calibration rows, and 813
evaluation rows, with zero family overlap. Source/family weighting gives a
family one effective unit of source mass.

| Candidate | n | MAE | Median AE | Weighted MAE | Underestimate rate | P90 AE | P95 AE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deterministic hierarchy | 813 | 277.7440 | 19.0900 | 252.0992 | 49.57% | 470.3800 | 958.1400 |
| Interpretable Ridge | 813 | 535.9109 | 31.0197 | 435.6438 | 52.52% | 994.7489 | 1932.1261 |

The existing catalog lacks unit-consistent exact matches for this evaluation.
RealBooks allowance calibration remains blocked after live extraction because
the strict adapter admits zero rows, the candidate taxonomy bridge is
unreviewed, all 6 mapping-reachable historical items have null quantity, and 38
of 56 fixed RehabProperties have no source unit. The frozen positive-billing
estimator has an incompatible billing-event target. No candidate is promoted.
These are internal grouped-split diagnostics, not production accuracy claims.

## Reporting validation

The reporting path uses `Decimal` currency arithmetic and
`ROUND_HALF_UP` at one cent. It pins costbook version
`insurance-2026-q2.v1`, calculation version
`insurance-costbook-reporting.v1`, and rounding policy
`usd-cent-half-up.v1`. Period selection is exact; there is no synthetic
fallback and no geographic adjustment.

All 3,950 eligible rows carry source lineage. All are componentized; 17 require
an explicit cent-rounding/source adjustment and zero fail one-cent
reconciliation. Repeating the governed sample yields identical serialized
output hash
`f842f51ac945f3450545ddd4d2c441d4384296727f42b627e1d1eca3080d61b5`.
This is implementation of the approved methodology, not legal or tax advice.

## RealBooks production-schema alignment

Aaron's reference is encoded as a separate canonical contract covering
`Project`, `Asset`, `RehabRegion`, `RehabCategory`, `RehabProperty`,
`RehabCalculation`, and `RehabCalculationItem`. Physical foreign keys and
logical application relationships are distinct. In particular,
`RehabCalculationItem` has no physical property/category identifier; the
item-to-property identity is governed crosswalk evidence.

The adapter enforces positive integer production IDs, active-row predicates,
tenant equality, project/asset/calculation/item links, region and category
existence, crosswalk source hash, approved production UID evidence, and
`RehabProperty.unit` derivation. It does not manufacture IDs or missing zeros.
Historical `typical_cost` is always `system_allowance`; other financial stages
require separate evidence.

The committed crosswalk and export template intentionally contain headers only;
private development-database canonical UIDs are not committed. The read-only exporter generated an
owner-readable private transport with explicit projections of all seven
canonical tables. Its source digest is recomputed independently from its
transport digest, and a JSON round-trip test prevents temporal hash drift.

| Private development cohort | Items / calculations | Source snapshot SHA-256 | Taxonomy SHA-256 | Transport SHA-256 |
|---|---:|---|---|---|
| Reconstructed historical | 613 / 116 | `e6e572a2a546ce3e91d245d0bc5a90a9f7b14658d8be2941930ae27f4efb6eda` | `abdd93f69b64f858ddb2c1a5e93fd3dcfc27c1788985f55ff412c0e75b846178` | `9ab1c861a8496dead1cf43c03f285b2e582ba322a9763fc06df757708ae99100` |
| Current active linked | 652 / 124 | `0eaae36abd15b2dda6ce441addcc081611bdf8cd2997306eb6d81ceea3a685ec` | `abdd93f69b64f858ddb2c1a5e93fd3dcfc27c1788985f55ff412c0e75b846178` | `2c5e196673d0a7b3a9981db52e7285a67726fa051f1a5b52c183484b4fec8018` |

The full source digest identifies a cohort snapshot, the stable taxonomy digest
governs reviewed crosswalk identity, and the transport digest identifies the
serialized private bytes. The final-code reconciliation and review artifacts
are separately hash-pinned in the ingestion manifest and remain mode `0600`.

For the development reconstruction reproducing the 613/116 count gate, the adapter emitted 107
`project_inactive`, 55 `asset_inactive`, 445 `missing_region_link`, and 6
`no_governed_scope_mapping` dispositions. Candidate discovery against the 56
active canonical category/property pairs in development found 51 unique name-only scope
candidates and 5 unmatched catalog scopes. At item grain, 474 rows have a
review-only canonical UID candidate from development and 139 are unmatched. These are not
admissions, do not establish production identity, and do not supersede the
older 551/25/37 aggregate pair review.

The configured database principal is not least-privilege read-only. Every
export nevertheless asserted `@@tx_read_only=1`, repeatable-read isolation, and
UTC before source reads, then rolled back and closed. A dedicated SELECT-only
principal is still required before broader staging use.

## Governance and reproducibility verdict

| Area | Evidence-based grade | Basis |
|---|---|---|
| Data governance | A | Explicit roles and stages, row gates, quarantine, lineage, private-data exclusion, no invented geography, synthetic default exclusion |
| Clean-clone reproducibility | A | Generated snapshots/manifests, deterministic `--check` modes, offline tests, clear missing-private-input errors, committed-archive verification |
| Production-model alignment | Not yet grade A end to end | Canonical contract and live read-only execution align, but development identity is not production-verified; source graph defects, missing quantity, and unreviewed item/property mappings yield zero admitted rows |

The active property product contract remains unchanged. The costbook lane is a
versioned, non-promoted candidate recorded in the
[version-lineage manifest](../../data/manifests/authoritative_costbook_version_lineage.v1.json).
The generated [data snapshot](../../data/manifests/data_snapshot.v2.json)
distinguishes tracked, generated, private-required, local-only, missing,
deprecated, and research-only inputs.

## Acceptance ledger

The workbook adapter, row roles, approved base-cost lane, deterministic
reporting, geography exclusion, schema contract, canonical relationship
validation, synthetic firewall, `system_allowance` semantics, generated data
snapshot, clean-clone checks, version lineage, full tests, artifact/hash checks,
documentation links, and private-artifact governance are implemented.

The following acceptance items remain open:

1. Review the 51 scope-level and 474 item-level name-only candidates; approve or
   reject them with reviewer identity, timestamp, method, unit, and source hash.
2. Repair or explicitly govern the 607 reconstructed source-graph failures,
   especially null regions and inactive Project/Asset parents; do not filter
   them away.
3. Establish a governed, unit-compatible bridge from the granular RealBooks
   scopes to the Insurance reporting taxonomy before comparing system
   allowances with costbook unit prices, and obtain or govern missing quantity
   for the 6 historical records that reached the mapping gate.
4. Provision a dedicated SELECT-only database principal. Separately authorize
   any production-write mechanism; this implementation performs none.
5. Collect compatible observed outcomes and governed geographic evidence before
   making accuracy or geographic-calibration claims.

Supporting contracts and methods are documented in the
[RealBooks integration architecture](../architecture/realbooks_rehab_integration.md),
[training methodology](../methodology/insurance_costbook_training.md), and
[reporting methodology](../methodology/insurance_costbook_reporting.md).

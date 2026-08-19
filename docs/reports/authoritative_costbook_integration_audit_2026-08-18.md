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

The transport-neutral RealBooks rehab contract and adapter are ready for an
authorized staging export. End-to-end RealBooks staging acceptance, the
613-item record-level reconciliation, and a production-UID crosswalk remain
blocked because no authorized row-level export is locally available and the
configured MariaDB endpoint was unreachable with error 2003. Production writes
are outside this adapter's read-only scope.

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

The existing catalog lacks unit-consistent exact matches for this evaluation,
the RealBooks allowance calibration is blocked by the missing canonical export,
and the frozen positive-billing estimator has an incompatible billing-event
target. No candidate is promoted. These are internal grouped-split diagnostics,
not production accuracy claims.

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

The crosswalk and export template intentionally contain headers only: there are
no authorized production UIDs to populate. The current row-level counts are
therefore null, not inferred. Historical aggregate evidence covers 613 items
across 116 calculations and reports 551 admitted, 25 pending review, and 37
rejected at pair level, but it is not a record-level disposition or UID audit.

## Governance and reproducibility verdict

| Area | Evidence-based grade | Basis |
|---|---|---|
| Data governance | A | Explicit roles and stages, row gates, quarantine, lineage, private-data exclusion, no invented geography, synthetic default exclusion |
| Clean-clone reproducibility | A | Generated snapshots/manifests, deterministic `--check` modes, offline tests, clear missing-private-input errors, committed-archive verification |
| Production-model alignment | Not yet grade A end to end | Canonical static contract/adapter is aligned; live UID/crosswalk and 613-item execution evidence are unavailable |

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

1. Obtain an authorized canonical row-level export containing the 613 active
   items and the referenced production records.
2. Populate and review the scope-to-`RehabProperty` crosswalk with actual
   production UIDs and the exact export hash.
3. Recompute all 613 record-level admitted, quarantined, unmatched, and rejected
   dispositions.
4. Run staging integration against that export and separately authorize any
   production-write mechanism.
5. Collect compatible observed outcomes and governed geographic evidence before
   making accuracy or geographic-calibration claims.

Supporting contracts and methods are documented in the
[RealBooks integration architecture](../architecture/realbooks_rehab_integration.md),
[training methodology](../methodology/insurance_costbook_training.md), and
[reporting methodology](../methodology/insurance_costbook_reporting.md).

# Data Snapshot Manifest

Generated from `data/manifests/data_snapshot.v2.json` by `scripts/build_data_snapshot.py` (`data-snapshot-builder.v2`) at `2026-08-18T20:36:15Z` for repository commit `76c7c0fb0e64b98e1203c462205492638a30301c`. Do not hand-edit this file.

## Availability semantics

- `tracked_and_immediately_available` — Tracked and immediately available.
- `generated_from_tracked_inputs` — Generated from tracked inputs.
- `requires_authorized_private_input` — Requires authorized private input.
- `local_only_artifact` — Local-only artifact.
- `missing` — Missing.
- `deprecated` — Deprecated.
- `research_only` — Research-only.

## Inventory

| Dataset | Availability | Rows × columns | Source role | Train / eval / report / geo | Clean clone | Private input |
|---|---|---:|---|---|---:|---:|
| `data/reference/realbooks_data_role_registry.v1.csv` | `tracked_and_immediately_available` | 12 × 14 | `governance_registry` | no / no / no / no | yes | no |
| `data/reference/faster_freedom_scope_catalog.csv` | `tracked_and_immediately_available` | 56 × 34 | `static_catalog_prior` | no / no / no / no | yes | no |
| `data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz` | `generated_from_tracked_inputs` | 18,480 × 45 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/synthetic/synthetic_transactions_v2.csv` | `research_only` | 1,648 × 22 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/synthetic/florida_synthetic_rehab_v3.csv` | `research_only` | 1,146 × 22 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/private/insurance-2026-q2.xlsx` | `requires_authorized_private_input` | 11,649 × 10 | `authoritative_costbook_training_truth` | yes / yes / yes / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_all_rows.v1.csv` | `local_only_artifact` | 11,649 × 99 | `authoritative_costbook_training_truth_mixed_dispositions` | no / no / no / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_training.v1.csv` | `local_only_artifact` | 3,950 × 99 | `authoritative_costbook_training_truth` | yes / yes / yes / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_quarantine.v1.csv` | `local_only_artifact` | 7,699 × 99 | `authoritative_costbook_quarantine` | no / no / no / no | no | yes |
| `data/private/realbooks_rehab_export.v1.json` | `missing` | — | `system_allowance` | no / no / no / no | no | yes |
| `data/processed/k5_2023_historical_transactions_cleaned.csv` | `local_only_artifact` | 1,169 × 23 | `first_party_historical_billing_record` | yes / yes / no / no | no | yes |
| `outputs/canonical_expenses/transactions.csv` | `local_only_artifact` | 1,202 × 50 | `first_party_historical_billing_record` | yes / yes / no / no | no | yes |
| `data/processed/modeling_dataset.csv` | `deprecated` | 1,400 × 18 | `deprecated_legacy_project_task_frame` | no / no / no / no | no | yes |

## Authoritative private inputs

- `insurance_2026_q2_costbook`: `requires_authorized_private_input`; expected SHA-256 `6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b`. Aaron-authorized RealBooks costbook for approved training and reporting. Not an observed bid, invoice, transaction, or final-paid outcome. Geography is unknown and no geographic effect is eligible.
- `insurance_2026_q2_all_rows_v1`: `local_only_artifact`; expected SHA-256 `9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989`. All 11,649 preserved source rows with mixed training/quarantine dispositions; consumers must use the explicit partition artifacts.
- `insurance_2026_q2_training_v1`: `local_only_artifact`; expected SHA-256 `86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d`. Row-gated costbook truth; not an observed bid, invoice, transaction, final-paid outcome, or geographic observation.
- `insurance_2026_q2_quarantine_v1`: `local_only_artifact`; expected SHA-256 `7fafc1c0e1cf239c05635c023673af246d584718f7a618c1cce548a27b994461`. Preserved ineligible rows with deterministic reason codes; no row is silently discarded or used by default.
- `realbooks_rehab_production_export_v1`: `missing`; expected SHA-256 `not approved / unavailable`. No authorized row-level canonical export is present. Prior aggregate audit facts report 613 active items across 116 calculations, but do not supply production identifiers or export-row lineage. Historical typical_cost must remain system_allowance.
- `k5_2023_historical_transactions_cleaned`: `local_only_artifact`; expected SHA-256 `55968aae34d69efa887a77a7bf7fda903e04f9f01247ec6ede1c2e7299e1edb9`. Local derivative of an authorized private workbook; unavailable in a clean clone and never silently replaced with synthetic data.
- `canonical_expense_transactions_local`: `local_only_artifact`; expected SHA-256 `fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4`. Local canonical billing-event store. Its 1,202 rows are not the same target or grain as RealBooks rehab system allowances.
- `legacy_modeling_dataset`: `deprecated`; expected SHA-256 `3ccb17b0e85f4bf2530902c3bb6d647506e62cbf3193fc29df35930a30a424a3`. Deprecated 1,400-row project/task frame retained for historical reproducibility; not pooled with current costbook or allowance targets.

## Reproducibility contract

A clean clone can validate every tracked entry and all committed snapshot representations without any private file:

```bash
python scripts/build_data_snapshot.py --check
```

The check validates tracked row counts, column counts, sizes, and SHA-256 hashes. Private/local-only declarations use pinned metadata; their incidental presence cannot change committed outputs. An explicit private rebuild requires `--source-path` and fails closed if the input is absent, has an unapproved hash, or has no approved hash contract.

Synthetic data is excluded from default training, evaluation, reporting, and geographic validation. The Insurance costbook is authorized costbook truth for approved base-cost training and reporting, but is not transaction or final-paid truth and supplies no geographic evidence. The absent RealBooks rehab export is never silently replaced by local or synthetic data.

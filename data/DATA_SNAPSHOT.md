# Data Snapshot Manifest

Generated from `data/manifests/data_snapshot.v2.json` by `scripts/build_data_snapshot.py` (`data-snapshot-builder.v2`) at `2026-08-19T12:57:57Z` for repository commit `318d0ce613f8a9a4c955b5e12f03fd21fca5bc22`. Do not hand-edit this file.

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
| `data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv` | `generated_from_tracked_inputs` | 56 × 78 | `static_catalog_prior` | no / no / no / no | yes | no |
| `data/manifests/unified_pricing_source_inputs.v1.json` | `tracked_and_immediately_available` | — | `governed_source_input_contract` | no / no / no / no | yes | no |
| `data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz` | `generated_from_tracked_inputs` | 18,480 × 45 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/synthetic/synthetic_transactions_v2.csv` | `research_only` | 1,648 × 22 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/synthetic/florida_synthetic_rehab_v3.csv` | `research_only` | 1,146 × 22 | `synthetic_scenario_prior` | no / no / no / no | yes | no |
| `data/private/insurance-2026-q2.xlsx` | `requires_authorized_private_input` | 11,649 × 10 | `authoritative_costbook_training_truth` | yes / yes / yes / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_all_rows.v1.csv` | `local_only_artifact` | 11,649 × 99 | `authoritative_costbook_training_truth_mixed_dispositions` | no / no / no / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_training.v1.csv` | `local_only_artifact` | 3,950 × 99 | `authoritative_costbook_training_truth` | yes / yes / yes / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_costbook_quarantine.v1.csv` | `local_only_artifact` | 7,699 × 99 | `authoritative_costbook_quarantine` | no / no / no / no | no | yes |
| `data/private/realbooks_rehab_development_current_652_2026-08-18.v2.json` | `requires_authorized_private_input` | 652 × — | `system_allowance` | no / no / no / no | no | yes |
| `data/private/realbooks_rehab_development_reconstructed_613_2026-08-18.v2.json` | `requires_authorized_private_input` | 613 × — | `system_allowance` | no / no / no / no | no | yes |
| `data/private/realbooks_rehab_reviewed_item_mapping_sidecar.v1.csv` | `missing` | — | `realbooks_item_scope_mapping_review` | no / no / no / no | no | yes |
| `data/processed/realbooks_dev/rehab_category_benchmark_summary.csv` | `local_only_artifact` | 35 × 13 | `system_allowance_aggregate_evidence` | no / no / no / no | no | yes |
| `data/processed/realbooks_dev/rehab_field_coverage.json` | `local_only_artifact` | — | `system_allowance_aggregate_evidence` | no / no / no / no | no | yes |
| `data/processed/realbooks_dev/rehab_migration_audit.json` | `local_only_artifact` | — | `system_allowance_aggregate_evidence` | no / no / no / no | no | yes |
| `docs/reports/realbooks_rehab_taxonomy_review_log_2026-08-16.json` | `local_only_artifact` | — | `system_allowance_pair_review_evidence` | no / no / no / no | no | yes |
| `data/processed/k5_2023_historical_transactions_cleaned.csv` | `local_only_artifact` | 1,169 × 23 | `first_party_historical_billing_record` | yes / yes / no / no | no | yes |
| `outputs/canonical_expenses/transactions.csv` | `local_only_artifact` | 1,202 × 50 | `first_party_historical_billing_record` | yes / yes / no / no | no | yes |
| `data/processed/pricing/canonical_pricing_evidence.v1.csv` | `local_only_artifact` | 53,079 × 70 | `canonical_pricing_evidence_mixed_dispositions` | no / no / no / no | no | yes |
| `data/processed/pricing/canonical_pricing_evidence_summary.v1.json` | `local_only_artifact` | — | `canonical_pricing_evidence_aggregate` | no / no / no / no | no | yes |
| `artifacts/unified_pricing_estimator.v1.json` | `local_only_artifact` | — | `unified_pricing_estimator_artifact` | no / no / no / no | no | yes |
| `data/processed/pricing/unified_pricing_evaluation.v1.json` | `local_only_artifact` | — | `unified_pricing_evaluation_aggregate` | no / no / no / no | no | yes |
| `data/processed/pricing/unified_pricing_dispositions.v1.csv` | `local_only_artifact` | 53,079 × 9 | `unified_pricing_row_dispositions` | no / no / no / no | no | yes |
| `data/manifests/unified_pricing_release.v1.json` | `tracked_and_immediately_available` | — | `unified_pricing_release_aggregate` | no / no / no / no | yes | no |
| `data/processed/modeling_dataset.csv` | `deprecated` | 1,400 × 18 | `deprecated_legacy_project_task_frame` | no / no / no / no | no | yes |

## Authoritative private inputs

- `insurance_2026_q2_costbook`: `requires_authorized_private_input`; expected SHA-256 `6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b`. Aaron-authorized RealBooks costbook for approved training and reporting. Not an observed bid, invoice, transaction, or final-paid outcome. Geography is unknown and no geographic effect is eligible.
- `insurance_2026_q2_all_rows_v1`: `local_only_artifact`; expected SHA-256 `9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989`. All 11,649 preserved source rows with mixed training/quarantine dispositions; consumers must use the explicit partition artifacts.
- `insurance_2026_q2_training_v1`: `local_only_artifact`; expected SHA-256 `86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d`. Row-gated costbook truth; not an observed bid, invoice, transaction, final-paid outcome, or geographic observation.
- `insurance_2026_q2_quarantine_v1`: `local_only_artifact`; expected SHA-256 `7fafc1c0e1cf239c05635c023673af246d584718f7a618c1cce548a27b994461`. Preserved ineligible rows with deterministic reason codes; no row is silently discarded or used by default.
- `realbooks_rehab_development_current_export_v1`: `requires_authorized_private_input`; expected SHA-256 `2c5e196673d0a7b3a9981db52e7285a67726fa051f1a5b52c183484b4fec8018`. Authorized current read-only development-database audit export: 652 active items linked to 124 active calculations. It is not verified as a production snapshot. Private bytes and canonical identifiers remain untracked; safe reconciliation results live in the RealBooks ingestion manifest. typical_cost remains system_allowance.
- `realbooks_rehab_reconstructed_613_v1`: `requires_authorized_private_input`; expected SHA-256 `9ab1c861a8496dead1cf43c03f285b2e582ba322a9763fc06df757708ae99100`. Authorized development-database reconstruction reproducing the 613-item/116-calculation count gate using current active item/calculation state plus item.create_timestamp before 2026-08-17. It cannot prove identical August 16 membership and is not a production point-in-time snapshot. Private rows remain untracked and typical_cost remains system_allowance.
- `realbooks_rehab_reviewed_item_mapping_sidecar_v1`: `missing`; expected SHA-256 `not approved / unavailable`. No authorized reviewed item-to-scope sidecar exists. Name-only UID candidates cannot substitute for reviewer identity, timestamp, method, unit decision, and explicit approve/reject disposition.
- `realbooks_rehab_historical_category_aggregate_local`: `local_only_artifact`; expected SHA-256 `ea118c136f34c60fda2c677c3fbcca11ef75c5033cdfee12cb95b1d07f138e85`. Ignored local aggregate supporting the historical 613/116 claim; it contains 35 category rows, not the 613 canonical item records or UIDs, and is unavailable in a clean clone.
- `realbooks_rehab_historical_field_coverage_local`: `local_only_artifact`; expected SHA-256 `97758cc9343bcc720c1e4fcf42ed81a8010d54e62142107148e45566dd18f508`. Ignored local aggregate reporting 613 items across 116 calculations; it has no row-level canonical identifiers and is unavailable in a clean clone.
- `realbooks_rehab_historical_migration_audit_local`: `local_only_artifact`; expected SHA-256 `d364865616d008424f9ac6d6ee85b0a90746bd83bedc0ee0a9b91b82a98d030f`. Ignored local aggregate migration audit; it is evidence about the historical population, not a canonical row export, and is unavailable in a clean clone.
- `realbooks_rehab_historical_pair_review_log_local`: `local_only_artifact`; expected SHA-256 `840a460a2c1271aae7d5563c821a607080f8660db8778188b7e64bec45286596`. Untracked 164-label-pair review log whose pair counts sum to 613. It contains no direct identifiers, is not a 613-row export, and is unavailable in a clean clone.
- `k5_2023_historical_transactions_cleaned`: `local_only_artifact`; expected SHA-256 `55968aae34d69efa887a77a7bf7fda903e04f9f01247ec6ede1c2e7299e1edb9`. Local derivative of an authorized private workbook; unavailable in a clean clone and never silently replaced with synthetic data.
- `canonical_expense_transactions_local`: `local_only_artifact`; expected SHA-256 `fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4`. Local canonical billing-event store. Its 1,202 rows are not the same target or grain as RealBooks rehab system allowances.
- `canonical_pricing_evidence_v1`: `local_only_artifact`; expected SHA-256 `042df06db44989c6bc8f39bdd94d956d51f5579ac72636c5b1bedc0231faf351`. All 53,079 target-aware evidence rows with mixed compatibility and eligibility dispositions. The table is private; consumers must apply the governed estimator firewall rather than treating every row as truth.
- `canonical_pricing_evidence_summary_v1`: `local_only_artifact`; expected SHA-256 `d364690a68f7b7013bb5c38fed899aa31188abe67aab6166b2b6e3a6578cd1e2`. Privacy-safe local aggregate of the canonical table; no row values.
- `unified_pricing_estimator_v1`: `local_only_artifact`; expected SHA-256 `685a5fe43285173d22b8e7b774e2b111e21473c3b2547f2b4b130db4f888c18e`. One target-aware estimator artifact. Singleton-support lookup cells may reproduce exact source values; the model is private-derived, ignored, and not safe to publish.
- `unified_pricing_evaluation_v1`: `local_only_artifact`; expected SHA-256 `d9bb3fcf3e3df9a1bf89ad58d2bb1e45d8d7171771656bfe1ad8d0ad1ccc1a68`. Aggregate grouped-holdout diagnostics and source-specific overlap audit; not a contractor-bid, final-paid, geographic, or production-accuracy validation.
- `unified_pricing_dispositions_v1`: `local_only_artifact`; expected SHA-256 `34215810588f0959a0914c7fe753cba4ac78d4a5ee505c82ddd2a142a52954bf`. Private row-level admitted/excluded ledger covering every canonical evidence row with deterministic reason codes.
- `legacy_modeling_dataset`: `deprecated`; expected SHA-256 `3ccb17b0e85f4bf2530902c3bb6d647506e62cbf3193fc29df35930a30a424a3`. Deprecated 1,400-row project/task frame retained for historical reproducibility; not pooled with current costbook or allowance targets.

## Reproducibility contract

A clean clone can validate every tracked entry and all committed snapshot representations without any private file:

```bash
python scripts/build_data_snapshot.py --check
```

The check validates tracked row counts, column counts, sizes, and SHA-256 hashes. Private/local-only declarations use pinned metadata; their incidental presence cannot change committed outputs. An explicit private rebuild requires `--source-path` and fails closed if the input is absent, has an unapproved hash, or has no approved hash contract.

Synthetic data is excluded from default training, evaluation, reporting, and geographic validation. The Insurance costbook is authorized costbook truth for approved base-cost training and reporting, but is not transaction or final-paid truth and supplies no geographic evidence. Private RealBooks rehab exports are never committed or silently replaced by synthetic data.

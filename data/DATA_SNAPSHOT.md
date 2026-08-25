# Data Snapshot Manifest

Generated from `data/manifests/data_snapshot.v2.json` by `scripts/build_data_snapshot.py` (`data-snapshot-builder.v2`) at `2026-08-25T16:05:25Z` from tracked workspace content based on commit `79a51b420f0815ea3808623144a30c01e0744928` and bound by SHA-256 `6beadf7fff5a5e1e87e379d4563923d86bf22b733ce002211aa589af0aafbfbc`. This is base-plus-worktree provenance, not a claim that the base commit contains the generated artifacts. Do not hand-edit this file.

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
| `data/contracts/governance/scope_mapping_governance.v2.json` | `tracked_and_immediately_available` | — | `scope_mapping_decision_governance` | no / no / no / no | yes | no |
| `data/reference/calculator_presentation_taxonomy.v2.json` | `tracked_and_immediately_available` | — | `display_only_calculator_taxonomy` | no / no / no / no | yes | no |
| `data/reference/pricing_evidence_quorum_policy.v1.json` | `tracked_and_immediately_available` | — | `pricing_evidence_independence_quorum_policy` | no / no / no / no | yes | no |
| `data/manifests/scope_mapping_governance_state.v2.json` | `tracked_and_immediately_available` | — | `scope_mapping_release_binding_state` | no / no / yes / no | no | yes |
| `reports/scope_mapping_governance.v2.json` | `tracked_and_immediately_available` | — | `scope_mapping_governance_progress` | no / no / yes / no | no | yes |
| `reports/scope_mapping_governance.md` | `tracked_and_immediately_available` | 72 × 1 | `scope_mapping_governance_progress_summary` | no / no / yes / no | no | yes |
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
| `data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv` | `local_only_artifact` | 11,518 × 59 | `governed_item_family_scope_crosswalk` | no / no / no / no | no | yes |
| `data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping_summary.v1.json` | `local_only_artifact` | — | `governed_item_family_scope_crosswalk_summary` | no / no / no / no | no | yes |
| `data/processed/pricing/canonical_pricing_evidence.v1.csv` | `local_only_artifact` | 53,191 × 76 | `canonical_pricing_evidence_mixed_dispositions` | no / no / no / no | no | yes |
| `data/processed/pricing/canonical_pricing_evidence_summary.v1.json` | `local_only_artifact` | — | `canonical_pricing_evidence_aggregate` | no / no / no / no | no | yes |
| `artifacts/unified_pricing_estimator.v1.json` | `local_only_artifact` | — | `unified_pricing_estimator_artifact` | no / no / no / no | no | yes |
| `data/processed/pricing/unified_pricing_evaluation.v1.json` | `local_only_artifact` | — | `unified_pricing_evaluation_aggregate` | no / no / no / no | no | yes |
| `data/processed/pricing/unified_pricing_dispositions.v1.csv` | `local_only_artifact` | 53,191 × 9 | `unified_pricing_row_dispositions` | no / no / no / no | no | yes |
| `data/processed/pricing/unified_pricing_head_evaluation.v1.csv` | `local_only_artifact` | 11 × 49 | `unified_pricing_head_evaluation_summary` | no / no / yes / no | no | yes |
| `reports/unified_pricing_head_evaluation.v1.md` | `tracked_and_immediately_available` | 150 × 1 | `unified_pricing_head_evaluation_report` | no / no / yes / no | no | yes |
| `data/manifests/unified_pricing_release.v1.json` | `deprecated` | — | `historical_unified_pricing_release_aggregate` | no / no / no / no | yes | no |
| `data/manifests/unified_pricing_release.v2.json` | `tracked_and_immediately_available` | — | `unified_pricing_release_aggregate` | no / no / no / no | yes | no |
| `artifacts/public/unified_pricing_calculator_bundle.v1.json` | `local_only_artifact` | — | `public_pricing_calculator_serving_bundle` | no / no / no / no | no | yes |
| `artifacts/public/unified_pricing_calculator_bundle.v1.manifest.json` | `local_only_artifact` | — | `public_pricing_calculator_bundle_manifest` | no / no / no / no | no | yes |
| `artifacts/public/unified_pricing_calculator_bundle.v2.json` | `missing` | — | `public_pricing_calculator_serving_bundle` | no / no / no / no | no | yes |
| `artifacts/public/unified_pricing_calculator_bundle.v2.manifest.json` | `missing` | — | `public_pricing_calculator_bundle_manifest` | no / no / no / no | no | yes |
| `data/processed/modeling_dataset.csv` | `deprecated` | 1,400 × 18 | `deprecated_legacy_project_task_frame` | no / no / no / no | no | yes |

## Authoritative private inputs

- `scope_mapping_governance_state_v2`: `tracked_and_immediately_available`; expected SHA-256 `2620fd01c26aef4d28fe32968cdb31fc2697a86e869cee41cb62f75b93194508`. Aggregate append-only decision and queue binding state consumed by canonical and release builders; no private rows or reviewer IDs.
- `scope_mapping_governance_report_v2`: `tracked_and_immediately_available`; expected SHA-256 `2d91f4fcfbcb33a3b71b1986de85755a1c8077ea39e1383bf2fad0669ccf9504`. Deterministic aggregate counts bound to authorized local mapping hashes; contains no row examples or reviewer identifiers.
- `scope_mapping_governance_markdown_v2`: `tracked_and_immediately_available`; expected SHA-256 `a17556dfc2e6398e4917ef9d6c2e6ebf0675694a71c56aff3f3698cafee06f4b`. Human-readable aggregate companion; proposals remain explicitly separate from human-reviewed and active production states.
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
- `insurance_2026_q2_job_scope_mapping_v1`: `local_only_artifact`; expected SHA-256 `295d6ae672db31ae99a0eb418deb2491e654879743c54eaa02d78e1ac8b48f67`. One governed row per Insurance duplicate_family_id. All 11,649 source rows reconcile through 11,518 families; only 3 exact direct-unit soffit mappings are approved and all unseen keys fail closed to review.
- `insurance_2026_q2_job_scope_mapping_summary_v1`: `local_only_artifact`; expected SHA-256 `812380a96db36da054a1a7a15da6a229c93cdcc04e74fac16e305189f21383f8`. Aggregate mapping coverage, dispositions, target-scope coverage, and artifact hashes; no row-level source labels.
- `canonical_pricing_evidence_v1`: `local_only_artifact`; expected SHA-256 `f7c16ea08be4f7270da49f8b10a652723f1b186b88d9724fb39ce5ae689979e7`. All 53,191 target-aware evidence rows with mixed compatibility and eligibility dispositions, including separately governed exact, component, assembly, reject, and defer scope relationships. The table is private; consumers must apply the governed estimator firewall rather than treating every row as truth.
- `canonical_pricing_evidence_summary_v1`: `local_only_artifact`; expected SHA-256 `70fd9d3a51d901526c41258bad612e9290eda230fe9f232710e2017e278499a7`. Privacy-safe local aggregate of the canonical table with mapping-effect, component-reconciliation, weighting-family, and disposition audits; no row values.
- `unified_pricing_estimator_v1`: `local_only_artifact`; expected SHA-256 `a2a5179b159ee5ac59509831c0a9e1a5eb4299888356179821b5cb2dc1880c4e`. One target-aware estimator artifact. Singleton-support lookup cells may reproduce exact source values; the model is private-derived, ignored, and not safe to publish.
- `unified_pricing_evaluation_v1`: `local_only_artifact`; expected SHA-256 `bac6c79ba587bc1513df91894cf4ec5500e0fd78e09008ff57c50607b03e7857`. Aggregate grouped-holdout diagnostics and source-specific overlap audit; not a contractor-bid, final-paid, geographic, or production-accuracy validation.
- `unified_pricing_dispositions_v1`: `local_only_artifact`; expected SHA-256 `1fa514457366e79174b807f48167403e57173914f1bdb7229b329558990410b1`. Private row-level admitted/excluded ledger covering every canonical evidence row with deterministic reason codes.
- `unified_pricing_head_evaluation_v1`: `local_only_artifact`; expected SHA-256 `0af9080fe8ce6fec225788a78ccd008e29d83dec0f114cc93367ef23a91aa9b5`. One privacy-safe aggregate row per financial head with support, holdout, error, stability, dominance, derivative, and readiness fields.
- `unified_pricing_head_evaluation_report_v1`: `tracked_and_immediately_available`; expected SHA-256 `25d04633b103b9c472f7a0d0474d4072e6ba24996bfde636badc0a889ee6604d`. Human-readable aggregate report; classifications govern internal candidate use only and cannot promote a production release.
- `public_pricing_calculator_bundle_v1`: `local_only_artifact`; expected SHA-256 `123af86641e435fc3df8aa59c8680f25ef016e3b1961358cebd25dda92e5fe55`. Explicitly authorized public derived lookup bundle with 4,005 controlled choices, all 56 governed prototype scopes, component heads, aggregate support, and no canonical row records.
- `public_pricing_calculator_bundle_manifest_v1`: `local_only_artifact`; expected SHA-256 `bf6dabf1d0e32011915e12786f8e69776afaa38d27a5a160069efdb91f84633c`. Public-bundle hash, size, authorization, state-adjustment lineage, and explicit private-artifact exclusions.
- `public_pricing_calculator_bundle_v2`: `missing`; expected SHA-256 `not approved / unavailable`. Not regenerated by Prompt 1. Publication remains blocked until an authorized v2 bundle and independently trusted manifest are authored.
- `public_pricing_calculator_bundle_manifest_v2`: `missing`; expected SHA-256 `not approved / unavailable`. Missing publication trust prerequisite; no v1 manifest is accepted under v2 serving semantics.
- `legacy_modeling_dataset`: `deprecated`; expected SHA-256 `3ccb17b0e85f4bf2530902c3bb6d647506e62cbf3193fc29df35930a30a424a3`. Deprecated 1,400-row project/task frame retained for historical reproducibility; not pooled with current costbook or allowance targets.

## Reproducibility contract

A clean clone can validate every tracked entry and all committed snapshot representations without any private file:

```bash
python scripts/build_data_snapshot.py --check
```

The check validates tracked row counts, column counts, sizes, and SHA-256 hashes. Private/local-only declarations use pinned metadata; their incidental presence cannot change committed outputs. An explicit private rebuild requires `--source-path` and fails closed if the input is absent, has an unapproved hash, or has no approved hash contract.

Synthetic data is excluded from default training, evaluation, reporting, and geographic validation. The Insurance costbook is authorized costbook truth for approved base-cost training and reporting, but is not transaction or final-paid truth and supplies no geographic evidence. Private RealBooks rehab exports are never committed or silently replaced by synthetic data.

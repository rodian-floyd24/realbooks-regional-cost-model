"""Build and verify the declaration-driven data snapshot inventory (v2).

The snapshot deliberately does not discover arbitrary local files. A clean
clone and a working copy containing private inputs therefore produce the same
inventory. Tracked declarations are inspected for current shape and hash;
private/local declarations are only inspected during an explicit preflight.

Build artifacts::

    python scripts/build_data_snapshot.py

Verify artifacts without private inputs::

    python scripts/build_data_snapshot.py --check

Fail-closed private-rebuild preflight::

    python scripts/build_data_snapshot.py \
        --private-rebuild insurance_2026_q2_costbook \
        --source-path /authorized/path/insurance-2026-q2.xlsx
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final, Iterable, Mapping


REPO: Final = Path(__file__).resolve().parents[1]
GENERATOR_VERSION: Final = "data-snapshot-builder.v2"
MANIFEST_SCHEMA_VERSION: Final = "realbooks-data-snapshot.v2"
MANIFEST_PATH: Final = Path("data/manifests/data_snapshot.v2.json")
LEGACY_PATH: Final = Path("data/data_snapshot.json")
MARKDOWN_PATH: Final = Path("data/DATA_SNAPSHOT.md")
SNAPSHOT_OUTPUT_PATHS: Final = frozenset(
    {MANIFEST_PATH.as_posix(), LEGACY_PATH.as_posix(), MARKDOWN_PATH.as_posix()}
)
REPOSITORY_STATE: Final = "base_commit_plus_content_bound_tracked_worktree"
TRACKED_ADDITIONS_PATH: Final = Path(
    "data/manifests/data_snapshot_tracked_additions.v1.json"
)
UNIFIED_PRICING_RELEASE_PATH: Final = Path(
    "data/manifests/unified_pricing_release.v2.json"
)
UNIFIED_PRICING_RELEASE_DATASETS: Final = {
    "canonical_evidence": "canonical_pricing_evidence_v1",
    "model": "unified_pricing_estimator_v1",
    "evaluation": "unified_pricing_evaluation_v1",
    "dispositions": "unified_pricing_dispositions_v1",
}
UNIFIED_PRICING_IDENTITY_FIELDS: Final = (
    "row_count",
    "column_count",
    "file_size",
    "sha256",
    "privacy_classification",
    "required_private_input",
    "schema_version",
    "tracked_in_git",
)

AVAILABILITY: Final = (
    "tracked_and_immediately_available",
    "generated_from_tracked_inputs",
    "requires_authorized_private_input",
    "local_only_artifact",
    "missing",
    "deprecated",
    "research_only",
)

REQUIRED_ENTRY_FIELDS: Final = (
    "generated_at",
    "repository_base_commit",
    "repository_state",
    "tracked_worktree_sha256",
    "generator_version",
    "dataset_path",
    "availability",
    "privacy_classification",
    "source_role",
    "authority",
    "row_count",
    "column_count",
    "file_size",
    "sha256",
    "tracked_in_git",
    "reconstructable_from_clean_clone",
    "required_private_input",
    "generator_command",
    "schema_version",
    "eligible_for_training",
    "eligible_for_evaluation",
    "eligible_for_reporting",
    "eligible_for_geographic_validation",
    "notes",
)


class SnapshotError(RuntimeError):
    """Base error for deterministic snapshot generation or validation."""


class PrivateInputRequiredError(SnapshotError):
    """Raised when a requested private rebuild lacks an approved input."""


@dataclass(frozen=True)
class DatasetDeclaration:
    """Governed declaration for one source or derived dataset."""

    dataset_id: str
    dataset_path: str
    availability: str
    privacy_classification: str
    source_role: str
    authority: str
    schema_version: str
    eligible_for_training: bool
    eligible_for_evaluation: bool
    eligible_for_reporting: bool
    eligible_for_geographic_validation: bool
    tracked_in_git: bool
    reconstructable_from_clean_clone: bool
    required_private_input: bool
    generator_command: str | None
    notes: str
    inspect_tracked: bool = False
    expected_row_count: int | None = None
    expected_column_count: int | None = None
    expected_file_size: int | None = None
    expected_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.availability not in AVAILABILITY:
            raise ValueError(f"unsupported availability: {self.availability}")
        path = PurePosixPath(self.dataset_path)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"dataset path must be repository-relative: {path}")
        if self.inspect_tracked and not self.tracked_in_git:
            raise ValueError("inspect_tracked declarations must be tracked_in_git")


DECLARATIONS: Final[tuple[DatasetDeclaration, ...]] = (
    DatasetDeclaration(
        dataset_id="scope_mapping_governance_contract_v2",
        dataset_path=(
            "data/contracts/governance/scope_mapping_governance.v2.json"
        ),
        availability="tracked_and_immediately_available",
        privacy_classification="approved_governance_contract",
        source_role="scope_mapping_decision_governance",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="scope-mapping-governance-contract.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes=(
            "Append-only decision ownership, exact binding, relationship, "
            "invalidation, privacy, and no-auto-promotion contract."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="calculator_presentation_taxonomy_v2",
        dataset_path=(
            "data/reference/calculator_presentation_taxonomy.v2.json"
        ),
        availability="tracked_and_immediately_available",
        privacy_classification="approved_governance_reference",
        source_role="display_only_calculator_taxonomy",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="calculator-presentation-taxonomy.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes=(
            "Validated labels, ordering, homeowner baskets, known overlap pairs, "
            "stable-scope presentation rules, and allowlisted display metadata; "
            "never pricing semantics."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="pricing_evidence_quorum_policy_v1",
        dataset_path="data/reference/pricing_evidence_quorum_policy.v1.json",
        availability="tracked_and_immediately_available",
        privacy_classification="approved_governance_reference",
        source_role="pricing_evidence_independence_quorum_policy",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="pricing-evidence-quorum-policy.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes=(
            "Separate display, planning, internal, and production-review "
            "thresholds based on independent identifiers; never auto-approval."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="scope_mapping_governance_state_v2",
        dataset_path="data/manifests/scope_mapping_governance_state.v2.json",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_aggregate_governance_state",
        source_role="scope_mapping_release_binding_state",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="scope-mapping-governance-state.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_scope_mapping_governance_v2_report.py --check"
        ),
        notes=(
            "Aggregate append-only decision and queue binding state consumed by "
            "canonical and release builders; no private rows or reviewer IDs."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="scope_mapping_governance_report_v2",
        dataset_path="reports/scope_mapping_governance.v2.json",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_aggregate_governance_report",
        source_role="scope_mapping_governance_progress",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="scope-mapping-governance-report.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_scope_mapping_governance_v2_report.py --check"
        ),
        notes=(
            "Deterministic aggregate counts bound to authorized local mapping "
            "hashes; contains no row examples or reviewer identifiers."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="scope_mapping_governance_markdown_v2",
        dataset_path="reports/scope_mapping_governance.md",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_aggregate_governance_report",
        source_role="scope_mapping_governance_progress_summary",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="scope-mapping-governance-report.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_scope_mapping_governance_v2_report.py --check"
        ),
        notes=(
            "Human-readable aggregate companion; proposals remain explicitly "
            "separate from human-reviewed and active production states."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="realbooks_data_role_registry_v1",
        dataset_path="data/reference/realbooks_data_role_registry.v1.csv",
        availability="tracked_and_immediately_available",
        privacy_classification="approved_governance_reference",
        source_role="governance_registry",
        authority="RealBooks_Aaron",
        schema_version="realbooks-data-role-registry.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes="Policy registry; metadata only and never a model observation.",
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="faster_freedom_scope_catalog_v2",
        dataset_path="data/reference/faster_freedom_scope_catalog.csv",
        availability="tracked_and_immediately_available",
        privacy_classification="approved_derived_reference",
        source_role="static_catalog_prior",
        authority="RealBooks",
        schema_version="faster-freedom-scope-catalog.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/build_faster_freedom_scope_catalog.py --check",
        notes=(
            "Tracked static investor-planning prior; not an observed transaction, "
            "invoice, or final-paid outcome."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="faster_freedom_scope_catalog_cpi_2026_06_v1",
        dataset_path=(
            "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv"
        ),
        availability="generated_from_tracked_inputs",
        privacy_classification="approved_derived_reference",
        source_role="static_catalog_prior",
        authority="RealBooks",
        schema_version="faster-freedom-cpi-catalog.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/build_faster_freedom_cpi_catalog.py --check",
        notes=(
            "Approved June 2026 CPI restatement for bounded native-namespace "
            "estimator prior use; not supervised truth, an observed outcome, a "
            "cross-source scope identity, or geographic evidence."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_source_inputs_v1",
        dataset_path="data/manifests/unified_pricing_source_inputs.v1.json",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_governance_manifest",
        source_role="governed_source_input_contract",
        authority="RealBooks",
        schema_version="unified-pricing-source-inputs.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/build_unified_pricing_release.py --check",
        notes=(
            "Pins required four-source artifact hashes, row counts, schemas, and "
            "upstream lineage before canonicalization; metadata only."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="faster_freedom_scope_synthetic_v1",
        dataset_path="data/synthetic/faster_freedom_scope_synthetic_v1.csv.gz",
        availability="generated_from_tracked_inputs",
        privacy_classification="synthetic_no_client_data",
        source_role="synthetic_scenario_prior",
        authority="RealBooks_research_pipeline",
        schema_version="faster-freedom-scope-synthetic.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/build_scope_evidence_products.py --skip-realbooks",
        notes=(
            "Generated entirely from tracked reference inputs with a fixed seed; "
            "excluded from default training, evaluation, and reporting."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="synthetic_transactions_v2",
        dataset_path="data/synthetic/synthetic_transactions_v2.csv",
        availability="research_only",
        privacy_classification="synthetic_no_client_data",
        source_role="synthetic_scenario_prior",
        authority="RealBooks_research_pipeline",
        schema_version="synthetic-transactions.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/generate_synthetic_training_data.py",
        notes=(
            "Research scenarios only. Synthetic rows are not observations and are "
            "excluded from production defaults."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="florida_synthetic_rehab_v3",
        dataset_path="data/synthetic/florida_synthetic_rehab_v3.csv",
        availability="research_only",
        privacy_classification="synthetic_no_client_data",
        source_role="synthetic_scenario_prior",
        authority="RealBooks_research_pipeline",
        schema_version="florida-synthetic-rehab.v3",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/generate_florida_synthetic_rehab_dataset.py",
        notes=(
            "Research scenarios only. Synthetic rows cannot establish RealBooks "
            "accuracy or geographic validation."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_costbook",
        dataset_path="data/private/insurance-2026-q2.xlsx",
        availability="requires_authorized_private_input",
        privacy_classification="authorized_private_costbook",
        source_role="authoritative_costbook_training_truth",
        authority="RealBooks_Aaron",
        schema_version="insurance-2026-q2.source.v1",
        eligible_for_training=True,
        eligible_for_evaluation=True,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_insurance_costbook_training.py "
            "--input <authorized-path>/insurance-2026-q2.xlsx"
        ),
        notes=(
            "Aaron-authorized RealBooks costbook for approved training and "
            "reporting. Not an observed bid, invoice, transaction, or final-paid "
            "outcome. Geography is unknown and no geographic effect is eligible."
        ),
        expected_row_count=11_649,
        expected_column_count=10,
        expected_file_size=513_568,
        expected_sha256=(
            "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
        ),
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_all_rows_v1",
        dataset_path=(
            "data/processed/insurance_costbook/"
            "insurance_2026_q2_costbook_all_rows.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="authorized_private_costbook_derivative",
        source_role="authoritative_costbook_training_truth_mixed_dispositions",
        authority="RealBooks_Aaron",
        schema_version="insurance-costbook-training-table.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_insurance_costbook_training.py "
            "--input <authorized-path>/insurance-2026-q2.xlsx"
        ),
        notes=(
            "All 11,649 preserved source rows with mixed training/quarantine "
            "dispositions; consumers must use the explicit partition artifacts."
        ),
        expected_row_count=11_649,
        expected_column_count=99,
        expected_file_size=16_014_655,
        expected_sha256=(
            "9e9d2a8bfb098f4d1109ac40ef2ff197217310fabc0aca780d68c54a168be989"
        ),
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_training_v1",
        dataset_path=(
            "data/processed/insurance_costbook/"
            "insurance_2026_q2_costbook_training.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="authorized_private_costbook_derivative",
        source_role="authoritative_costbook_training_truth",
        authority="RealBooks_Aaron",
        schema_version="insurance-costbook-training-table.v1",
        eligible_for_training=True,
        eligible_for_evaluation=True,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_insurance_costbook_training.py "
            "--input <authorized-path>/insurance-2026-q2.xlsx"
        ),
        notes=(
            "Row-gated costbook truth; not an observed bid, invoice, transaction, "
            "final-paid outcome, or geographic observation."
        ),
        expected_row_count=3_950,
        expected_column_count=99,
        expected_file_size=5_452_909,
        expected_sha256=(
            "86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d"
        ),
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_quarantine_v1",
        dataset_path=(
            "data/processed/insurance_costbook/"
            "insurance_2026_q2_costbook_quarantine.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="authorized_private_costbook_derivative",
        source_role="authoritative_costbook_quarantine",
        authority="RealBooks_Aaron",
        schema_version="insurance-costbook-training-table.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_insurance_costbook_training.py "
            "--input <authorized-path>/insurance-2026-q2.xlsx"
        ),
        notes=(
            "Preserved ineligible rows with deterministic reason codes; no row is "
            "silently discarded or used by default."
        ),
        expected_row_count=7_699,
        expected_column_count=99,
        expected_file_size=10_563_708,
        expected_sha256=(
            "7fafc1c0e1cf239c05635c023673af246d584718f7a618c1cce548a27b994461"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_development_current_export_v1",
        dataset_path=(
            "data/private/"
            "realbooks_rehab_development_current_652_2026-08-18.v2.json"
        ),
        availability="requires_authorized_private_input",
        privacy_classification="authorized_private_development_export",
        source_role="system_allowance",
        authority="RealBooks_development_database",
        schema_version="realbooks-rehab-export.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/export_realbooks_rehab.py --cohort "
            "current_active_linked_cohort_2026-08-18 --output "
            "data/private/realbooks_rehab_development_current_652_2026-08-18.v2.json"
        ),
        notes=(
            "Authorized current read-only development-database audit export: 652 "
            "active items linked to 124 active calculations. It is not verified as "
            "a production snapshot. Private bytes and canonical identifiers remain "
            "untracked; safe reconciliation results live in the RealBooks ingestion "
            "manifest. typical_cost remains system_allowance."
        ),
        expected_row_count=652,
        expected_file_size=662_185,
        expected_sha256=(
            "2c5e196673d0a7b3a9981db52e7285a67726fa051f1a5b52c183484b4fec8018"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_reconstructed_613_v1",
        dataset_path=(
            "data/private/"
            "realbooks_rehab_development_reconstructed_613_2026-08-18.v2.json"
        ),
        availability="requires_authorized_private_input",
        privacy_classification="authorized_private_development_export",
        source_role="system_allowance",
        authority="RealBooks_development_database",
        schema_version="realbooks-rehab-export.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/export_realbooks_rehab.py --cohort "
            "reconstructed_historical_cohort_2026-08-16 --output "
            "data/private/"
            "realbooks_rehab_development_reconstructed_613_2026-08-18.v2.json"
        ),
        notes=(
            "Authorized development-database reconstruction reproducing the "
            "613-item/116-calculation count gate using current active item/calculation "
            "state plus item.create_timestamp before 2026-08-17. It cannot prove "
            "identical August 16 membership and is not a production point-in-time "
            "snapshot. Private rows remain untracked and typical_cost remains "
            "system_allowance."
        ),
        expected_row_count=613,
        expected_file_size=626_751,
        expected_sha256=(
            "9ab1c861a8496dead1cf43c03f285b2e582ba322a9763fc06df757708ae99100"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_reviewed_item_mapping_sidecar_v1",
        dataset_path=(
            "data/private/realbooks_rehab_reviewed_item_mapping_sidecar.v1.csv"
        ),
        availability="missing",
        privacy_classification="authorized_private_governed_mapping_evidence",
        source_role="realbooks_item_scope_mapping_review",
        authority="RealBooks_authorized_reviewer",
        schema_version="realbooks-item-scope-reviewed-sidecar.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=None,
        notes=(
            "No authorized reviewed item-to-scope sidecar exists. Name-only UID "
            "candidates cannot substitute for reviewer identity, timestamp, method, "
            "unit decision, and explicit approve/reject disposition."
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_historical_category_aggregate_local",
        dataset_path=(
            "data/processed/realbooks_dev/rehab_category_benchmark_summary.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_first_party_aggregate",
        source_role="system_allowance_aggregate_evidence",
        authority="RealBooks_production_database",
        schema_version="legacy-realbooks-rehab-category-aggregate.local-v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=None,
        notes=(
            "Ignored local aggregate supporting the historical 613/116 claim; it "
            "contains 35 category rows, not the 613 canonical item records or UIDs, "
            "and is unavailable in a clean clone."
        ),
        expected_row_count=35,
        expected_column_count=13,
        expected_file_size=7_734,
        expected_sha256=(
            "ea118c136f34c60fda2c677c3fbcca11ef75c5033cdfee12cb95b1d07f138e85"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_historical_field_coverage_local",
        dataset_path="data/processed/realbooks_dev/rehab_field_coverage.json",
        availability="local_only_artifact",
        privacy_classification="privacy_safe_first_party_aggregate",
        source_role="system_allowance_aggregate_evidence",
        authority="RealBooks_production_database",
        schema_version="legacy-realbooks-rehab-field-coverage.local-v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=None,
        notes=(
            "Ignored local aggregate reporting 613 items across 116 calculations; "
            "it has no row-level canonical identifiers and is unavailable in a "
            "clean clone."
        ),
        expected_file_size=727,
        expected_sha256=(
            "97758cc9343bcc720c1e4fcf42ed81a8010d54e62142107148e45566dd18f508"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_historical_migration_audit_local",
        dataset_path="data/processed/realbooks_dev/rehab_migration_audit.json",
        availability="local_only_artifact",
        privacy_classification="privacy_safe_first_party_aggregate",
        source_role="system_allowance_aggregate_evidence",
        authority="RealBooks_production_database",
        schema_version="legacy-realbooks-rehab-migration-audit.local-v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=None,
        notes=(
            "Ignored local aggregate migration audit; it is evidence about the "
            "historical population, not a canonical row export, and is unavailable "
            "in a clean clone."
        ),
        expected_file_size=3_812,
        expected_sha256=(
            "d364865616d008424f9ac6d6ee85b0a90746bd83bedc0ee0a9b91b82a98d030f"
        ),
    ),
    DatasetDeclaration(
        dataset_id="realbooks_rehab_historical_pair_review_log_local",
        dataset_path=(
            "docs/reports/realbooks_rehab_taxonomy_review_log_2026-08-16.json"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_first_party_aggregate",
        source_role="system_allowance_pair_review_evidence",
        authority="RealBooks_production_database",
        schema_version="legacy-realbooks-rehab-pair-review-log.local-v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=None,
        notes=(
            "Untracked 164-label-pair review log whose pair counts sum to 613. It "
            "contains no direct identifiers, is not a 613-row export, and is "
            "unavailable in a clean clone."
        ),
        expected_file_size=75_189,
        expected_sha256=(
            "840a460a2c1271aae7d5563c821a607080f8660db8778188b7e64bec45286596"
        ),
    ),
    DatasetDeclaration(
        dataset_id="k5_2023_historical_transactions_cleaned",
        dataset_path="data/processed/k5_2023_historical_transactions_cleaned.csv",
        availability="local_only_artifact",
        privacy_classification="internal_confidential_derived",
        source_role="first_party_historical_billing_record",
        authority="RealBooks",
        schema_version="k5-cleaned-transactions.local-v1",
        eligible_for_training=True,
        eligible_for_evaluation=True,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python scripts/prepare_k5_historical_transactions.py",
        notes=(
            "Local derivative of an authorized private workbook; unavailable in a "
            "clean clone and never silently replaced with synthetic data."
        ),
        expected_row_count=1_169,
        expected_column_count=23,
        expected_file_size=363_804,
        expected_sha256=(
            "55968aae34d69efa887a77a7bf7fda903e04f9f01247ec6ede1c2e7299e1edb9"
        ),
    ),
    DatasetDeclaration(
        dataset_id="canonical_expense_transactions_local",
        dataset_path="outputs/canonical_expenses/transactions.csv",
        availability="local_only_artifact",
        privacy_classification="internal_confidential_derived",
        source_role="first_party_historical_billing_record",
        authority="RealBooks",
        schema_version="canonical-expense-transactions.local-v1",
        eligible_for_training=True,
        eligible_for_evaluation=True,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python -m reconciliation.pipeline",
        notes=(
            "Local canonical billing-event store. Its 1,202 rows are not the same "
            "target or grain as RealBooks rehab system allowances."
        ),
        expected_row_count=1_202,
        expected_column_count=50,
        expected_file_size=619_129,
        expected_sha256=(
            "fbff105186bba3db75dc14d3d98e5b1aa96c12d57657bc7af1b34ac8a5536be4"
        ),
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_job_scope_mapping_v1",
        dataset_path=(
            "data/processed/insurance_costbook/"
            "insurance_2026_q2_job_scope_mapping.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="authorized_private_row_level_derivative",
        source_role="governed_item_family_scope_crosswalk",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="insurance-job-scope-crosswalk.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python scripts/build_insurance_scope_mapping.py",
        notes=(
            "One governed row per Insurance duplicate_family_id. All 11,649 "
            "source rows reconcile through 11,518 families; only 3 exact "
            "direct-unit soffit mappings are approved and all unseen keys fail "
            "closed to review."
        ),
        expected_row_count=11_518,
        expected_column_count=59,
        expected_file_size=17_170_297,
        expected_sha256=(
            "295d6ae672db31ae99a0eb418deb2491e654879743c54eaa02d78e1ac8b48f67"
        ),
    ),
    DatasetDeclaration(
        dataset_id="insurance_2026_q2_job_scope_mapping_summary_v1",
        dataset_path=(
            "data/processed/insurance_costbook/"
            "insurance_2026_q2_job_scope_mapping_summary.v1.json"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_aggregate_local_artifact",
        source_role="governed_item_family_scope_crosswalk_summary",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="insurance-job-scope-mapping-summary.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python scripts/build_insurance_scope_mapping.py --check",
        notes=(
            "Aggregate mapping coverage, dispositions, target-scope coverage, and "
            "artifact hashes; no row-level source labels."
        ),
        expected_file_size=17_655,
        expected_sha256=(
            "812380a96db36da054a1a7a15da6a229c93cdcc04e74fac16e305189f21383f8"
        ),
    ),
    DatasetDeclaration(
        dataset_id="canonical_pricing_evidence_v1",
        dataset_path="data/processed/pricing/canonical_pricing_evidence.v1.csv",
        availability="local_only_artifact",
        privacy_classification="authorized_private_row_level_derivative",
        source_role="canonical_pricing_evidence_mixed_dispositions",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="canonical-pricing-evidence.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_canonical_pricing_evidence.py "
            "--require-source insurance_2026_q2 --require-source faster_freedom "
            "--require-source k5 --require-source realbooks"
        ),
        notes=(
            "All 53,191 target-aware evidence rows with mixed compatibility and "
            "eligibility dispositions, including separately governed exact, "
            "component, assembly, reject, and defer scope relationships. The table "
            "is private; consumers must apply the governed estimator firewall rather "
            "than treating every row as truth."
        ),
        expected_row_count=53_191,
        expected_column_count=76,
        expected_file_size=74_568_404,
        expected_sha256=(
            "f7c16ea08be4f7270da49f8b10a652723f1b186b88d9724fb39ce5ae689979e7"
        ),
    ),
    DatasetDeclaration(
        dataset_id="canonical_pricing_evidence_summary_v1",
        dataset_path=(
            "data/processed/pricing/canonical_pricing_evidence_summary.v1.json"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_aggregate_local_artifact",
        source_role="canonical_pricing_evidence_aggregate",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="canonical-pricing-evidence-summary.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python scripts/build_canonical_pricing_evidence.py",
        notes=(
            "Privacy-safe local aggregate of the canonical table with mapping-effect, "
            "component-reconciliation, weighting-family, and disposition audits; no "
            "row values."
        ),
        expected_file_size=5_616,
        expected_sha256=(
            "70fd9d3a51d901526c41258bad612e9290eda230fe9f232710e2017e278499a7"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_estimator_v1",
        dataset_path="artifacts/unified_pricing_estimator.v1.json",
        availability="local_only_artifact",
        privacy_classification=(
            "authorized_private_derived_model_may_reproduce_source_values"
        ),
        source_role="unified_pricing_estimator_artifact",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-estimator-artifact.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/train_unified_pricing_estimator.py --input "
            "data/processed/pricing/canonical_pricing_evidence.v1.csv "
            "--model-output artifacts/unified_pricing_estimator.v1.json "
            "--evaluation-output "
            "data/processed/pricing/unified_pricing_evaluation.v1.json "
            "--dispositions-output "
            "data/processed/pricing/unified_pricing_dispositions.v1.csv "
            "--head-summary-output "
            "data/processed/pricing/unified_pricing_head_evaluation.v1.csv "
            "--head-report-output reports/unified_pricing_head_evaluation.v1.md"
        ),
        notes=(
            "One target-aware estimator artifact. Singleton-support lookup cells "
            "may reproduce exact source values; the model is private-derived, "
            "ignored, and not safe to publish."
        ),
        expected_file_size=10_511_060,
        expected_sha256=(
            "a2a5179b159ee5ac59509831c0a9e1a5eb4299888356179821b5cb2dc1880c4e"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_evaluation_v1",
        dataset_path=(
            "data/processed/pricing/unified_pricing_evaluation.v1.json"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_aggregate_local_artifact",
        source_role="unified_pricing_evaluation_aggregate",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-evaluation-artifact.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/train_unified_pricing_estimator.py --check --input "
            "data/processed/pricing/canonical_pricing_evidence.v1.csv "
            "--model-output artifacts/unified_pricing_estimator.v1.json "
            "--evaluation-output "
            "data/processed/pricing/unified_pricing_evaluation.v1.json "
            "--dispositions-output "
            "data/processed/pricing/unified_pricing_dispositions.v1.csv "
            "--head-summary-output "
            "data/processed/pricing/unified_pricing_head_evaluation.v1.csv "
            "--head-report-output reports/unified_pricing_head_evaluation.v1.md"
        ),
        notes=(
            "Aggregate grouped-holdout diagnostics and source-specific overlap "
            "audit; not a contractor-bid, final-paid, geographic, or production-"
            "accuracy validation."
        ),
        expected_file_size=446_827,
        expected_sha256=(
            "bac6c79ba587bc1513df91894cf4ec5500e0fd78e09008ff57c50607b03e7857"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_dispositions_v1",
        dataset_path=(
            "data/processed/pricing/unified_pricing_dispositions.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="authorized_private_row_level_derivative",
        source_role="unified_pricing_row_dispositions",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-dispositions.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python scripts/train_unified_pricing_estimator.py --help",
        notes=(
            "Private row-level admitted/excluded ledger covering every canonical "
            "evidence row with deterministic reason codes."
        ),
        expected_row_count=53_191,
        expected_column_count=9,
        expected_file_size=13_250_853,
        expected_sha256=(
            "1fa514457366e79174b807f48167403e57173914f1bdb7229b329558990410b1"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_head_evaluation_v1",
        dataset_path=(
            "data/processed/pricing/unified_pricing_head_evaluation.v1.csv"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_aggregate_local_artifact",
        source_role="unified_pricing_head_evaluation_summary",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-head-evaluation.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/train_unified_pricing_estimator.py --check --input "
            "data/processed/pricing/canonical_pricing_evidence.v1.csv "
            "--model-output artifacts/unified_pricing_estimator.v1.json "
            "--evaluation-output "
            "data/processed/pricing/unified_pricing_evaluation.v1.json "
            "--dispositions-output "
            "data/processed/pricing/unified_pricing_dispositions.v1.csv "
            "--head-summary-output "
            "data/processed/pricing/unified_pricing_head_evaluation.v1.csv "
            "--head-report-output reports/unified_pricing_head_evaluation.v1.md"
        ),
        notes=(
            "One privacy-safe aggregate row per financial head with support, "
            "holdout, error, stability, dominance, derivative, and readiness fields."
        ),
        expected_row_count=11,
        expected_column_count=49,
        expected_file_size=10_387,
        expected_sha256=(
            "0af9080fe8ce6fec225788a78ccd008e29d83dec0f114cc93367ef23a91aa9b5"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_head_evaluation_report_v1",
        dataset_path="reports/unified_pricing_head_evaluation.v1.md",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_aggregate_governance_report",
        source_role="unified_pricing_head_evaluation_report",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-head-evaluation.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=True,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/train_unified_pricing_estimator.py --check --input "
            "data/processed/pricing/canonical_pricing_evidence.v1.csv "
            "--model-output artifacts/unified_pricing_estimator.v1.json "
            "--evaluation-output "
            "data/processed/pricing/unified_pricing_evaluation.v1.json "
            "--dispositions-output "
            "data/processed/pricing/unified_pricing_dispositions.v1.csv "
            "--head-summary-output "
            "data/processed/pricing/unified_pricing_head_evaluation.v1.csv "
            "--head-report-output reports/unified_pricing_head_evaluation.v1.md"
        ),
        notes=(
            "Human-readable aggregate report; classifications govern internal "
            "candidate use only and cannot promote a production release."
        ),
        inspect_tracked=True,
        expected_file_size=13_325,
        expected_sha256=(
            "25d04633b103b9c472f7a0d0474d4072e6ba24996bfde636badc0a889ee6604d"
        ),
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_release_v1",
        dataset_path="data/manifests/unified_pricing_release.v1.json",
        availability="deprecated",
        privacy_classification="privacy_safe_governance_manifest",
        source_role="historical_unified_pricing_release_aggregate",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-release-manifest.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes=(
            "Deprecated historical v1 record retained for lineage only. It is not "
            "the current release, and the v2 builder does not reproduce or check it."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="unified_pricing_release_v2",
        dataset_path="data/manifests/unified_pricing_release.v2.json",
        availability="tracked_and_immediately_available",
        privacy_classification="privacy_safe_governance_manifest",
        source_role="unified_pricing_release_aggregate",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="unified-pricing-release-manifest.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command="python scripts/build_unified_pricing_release.py --check",
        notes=(
            "Prompt 1 serving-policy release that fails closed and validates any "
            "future separately reviewer-approved, versioned, hash-bound production "
            "decision. No production-promotion record currently exists."
        ),
        inspect_tracked=True,
    ),
    DatasetDeclaration(
        dataset_id="public_pricing_calculator_bundle_v1",
        dataset_path=(
            "artifacts/public/unified_pricing_calculator_bundle.v1.json"
        ),
        availability="local_only_artifact",
        privacy_classification="public_authorized_derived_model",
        source_role="public_pricing_calculator_serving_bundle",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="public-pricing-calculator-bundle.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_public_pricing_calculator_bundle.py --check"
        ),
        notes=(
            "Explicitly authorized public derived lookup bundle with 4,005 "
            "controlled choices, all 56 governed prototype scopes, component "
            "heads, aggregate support, and no canonical row records."
        ),
        expected_file_size=9_109_038,
        expected_sha256=(
            "123af86641e435fc3df8aa59c8680f25ef016e3b1961358cebd25dda92e5fe55"
        ),
    ),
    DatasetDeclaration(
        dataset_id="public_pricing_calculator_bundle_manifest_v1",
        dataset_path=(
            "artifacts/public/"
            "unified_pricing_calculator_bundle.v1.manifest.json"
        ),
        availability="local_only_artifact",
        privacy_classification="privacy_safe_public_governance_manifest",
        source_role="public_pricing_calculator_bundle_manifest",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="public-pricing-calculator-bundle-manifest.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_public_pricing_calculator_bundle.py --check"
        ),
        notes=(
            "Public-bundle hash, size, authorization, state-adjustment lineage, "
            "and explicit private-artifact exclusions."
        ),
        expected_file_size=1_646,
        expected_sha256=(
            "bf6dabf1d0e32011915e12786f8e69776afaa38d27a5a160069efdb91f84633c"
        ),
    ),
    DatasetDeclaration(
        dataset_id="public_pricing_calculator_bundle_v2",
        dataset_path="artifacts/public/unified_pricing_calculator_bundle.v2.json",
        availability="missing",
        privacy_classification="public_authorized_derived_model",
        source_role="public_pricing_calculator_serving_bundle",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="public-pricing-calculator-bundle.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_public_pricing_calculator_bundle.py --check"
        ),
        notes=(
            "Not regenerated by Prompt 1. Publication remains blocked until an "
            "authorized v2 bundle and independently trusted manifest are authored."
        ),
    ),
    DatasetDeclaration(
        dataset_id="public_pricing_calculator_bundle_manifest_v2",
        dataset_path=(
            "artifacts/public/"
            "unified_pricing_calculator_bundle.v2.manifest.json"
        ),
        availability="missing",
        privacy_classification="privacy_safe_public_governance_manifest",
        source_role="public_pricing_calculator_bundle_manifest",
        authority="RealBooks_governed_multi_source_pipeline",
        schema_version="public-pricing-calculator-bundle-manifest.v2",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command=(
            "python scripts/build_public_pricing_calculator_bundle.py --check"
        ),
        notes=(
            "Missing publication trust prerequisite; no v1 manifest is accepted "
            "under v2 serving semantics."
        ),
    ),
    DatasetDeclaration(
        dataset_id="legacy_modeling_dataset",
        dataset_path="data/processed/modeling_dataset.csv",
        availability="deprecated",
        privacy_classification="internal_confidential_derived",
        source_role="deprecated_legacy_project_task_frame",
        authority="RealBooks",
        schema_version="legacy-modeling-dataset.local-v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=False,
        reconstructable_from_clean_clone=False,
        required_private_input=True,
        generator_command="python pipelines/build_modeling_dataset.py",
        notes=(
            "Deprecated 1,400-row project/task frame retained for historical "
            "reproducibility; not pooled with current costbook or allowance targets."
        ),
        expected_row_count=1_400,
        expected_column_count=18,
        expected_file_size=179_930,
        expected_sha256=(
            "3ccb17b0e85f4bf2530902c3bb6d647506e62cbf3193fc29df35930a30a424a3"
        ),
    ),
)


def sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest for ``path``."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tabular_shape(path: Path) -> tuple[int | None, int | None]:
    """Count tabular rows/columns, or return no shape for structured JSON."""

    if path.suffix.casefold() == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SnapshotError(f"tracked JSON file is invalid: {path}") from exc
        return None, None

    if path.suffix == ".gz":
        stream_context = gzip.open(
            path, "rt", encoding="utf-8-sig", newline=""
        )
    else:
        stream_context = path.open("r", encoding="utf-8-sig", newline="")
    with stream_context as stream:
        reader = csv.reader(stream)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise SnapshotError(f"tracked tabular file is empty: {path}") from exc
        rows = sum(1 for _ in reader)
    return rows, len(header)


def git_head(repo_root: Path = REPO) -> str:
    """Return the full commit identifier used to stamp a new snapshot."""

    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SnapshotError("cannot resolve repository commit") from exc
    commit = result.stdout.strip()
    if len(commit) != 40:
        raise SnapshotError(f"unexpected repository commit: {commit!r}")
    return commit


def is_git_worktree(repo_root: Path = REPO) -> bool:
    """Return whether Git can resolve ``repo_root`` as an ordinary worktree."""

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=repo_root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def tracked_repository_fingerprint(repo_root: Path = REPO) -> str:
    """Hash tracked files plus declared checkpoint additions.

    New files cannot enter Git's tracked set until checkpoint staging, which is
    intentionally after independent review. The additions manifest makes those
    exact intended paths content-bound before staging; after commit, set union
    preserves the same fingerprint.
    """

    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--cached"],
            cwd=repo_root,
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SnapshotError("cannot enumerate tracked repository files") from exc
    raw_paths = {item for item in result.stdout.split(b"\0") if item}
    additions_path = repo_root / TRACKED_ADDITIONS_PATH
    if additions_path.is_file():
        try:
            additions = json.loads(additions_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SnapshotError("tracked-additions manifest is unreadable") from exc
        if (
            not isinstance(additions, Mapping)
            or additions.get("schema_version")
            != "data-snapshot-tracked-additions.v1"
            or not isinstance(additions.get("paths"), list)
        ):
            raise SnapshotError("tracked-additions manifest is malformed")
        for value in additions["paths"]:
            if not isinstance(value, str) or not value:
                raise SnapshotError("tracked-additions manifest contains an invalid path")
            raw_paths.add(value.encode("utf-8"))
    digest = hashlib.sha256()
    for raw_path in sorted(raw_paths):
        try:
            relative = raw_path.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SnapshotError("tracked repository path is not UTF-8") from exc
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts:
            raise SnapshotError(f"unsafe tracked repository path: {relative!r}")
        if relative in SNAPSHOT_OUTPUT_PATHS:
            continue
        absolute = repo_root / path
        if not absolute.is_file():
            raise SnapshotError(f"tracked repository file is missing: {relative}")
        digest.update(len(raw_path).to_bytes(8, "big"))
        digest.update(raw_path)
        digest.update(bytes.fromhex(sha256_file(absolute)))
    return digest.hexdigest()


def validate_repository_provenance(
    manifest: Mapping[str, Any], *, repo_root: Path = REPO
) -> None:
    """Verify base ancestry and the exact tracked worktree content fingerprint."""

    base_commit = manifest.get("repository_base_commit")
    repository_state = manifest.get("repository_state")
    expected_fingerprint = manifest.get("tracked_worktree_sha256")
    if (
        not isinstance(base_commit, str)
        or len(base_commit) != 40
        or repository_state != REPOSITORY_STATE
        or not isinstance(expected_fingerprint, str)
        or len(expected_fingerprint) != 64
    ):
        raise SnapshotError("snapshot repository provenance is malformed")
    try:
        commit_check = subprocess.run(
            ["git", "cat-file", "-e", f"{base_commit}^{{commit}}"],
            cwd=repo_root,
            check=False,
            capture_output=True,
        )
        ancestor_check = subprocess.run(
            ["git", "merge-base", "--is-ancestor", base_commit, "HEAD"],
            cwd=repo_root,
            check=False,
            capture_output=True,
        )
    except OSError as exc:
        raise SnapshotError("cannot validate repository base commit") from exc
    if commit_check.returncode != 0 or ancestor_check.returncode != 0:
        raise SnapshotError(
            "snapshot repository base commit is unavailable or not an ancestor"
        )
    actual_fingerprint = tracked_repository_fingerprint(repo_root)
    if actual_fingerprint != expected_fingerprint:
        raise SnapshotError(
            "snapshot tracked-worktree fingerprint is stale: "
            f"recorded={expected_fingerprint}, actual={actual_fingerprint}"
        )


def utc_timestamp() -> str:
    """Return a seconds-precision UTC timestamp for a newly generated snapshot."""

    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def _declared_metadata(declaration: DatasetDeclaration) -> dict[str, Any]:
    return {
        "row_count": declaration.expected_row_count,
        "column_count": declaration.expected_column_count,
        "file_size": declaration.expected_file_size,
        "sha256": declaration.expected_sha256,
    }


def _tracked_metadata(declaration: DatasetDeclaration, repo_root: Path) -> dict[str, Any]:
    path = repo_root / declaration.dataset_path
    if not path.is_file():
        raise SnapshotError(
            f"tracked snapshot input is missing: {declaration.dataset_path}"
        )
    row_count, column_count = tabular_shape(path)
    return {
        "row_count": row_count,
        "column_count": column_count,
        "file_size": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def build_snapshot(
    *,
    repo_root: Path = REPO,
    generated_at: str | None = None,
    repository_base_commit: str | None = None,
    tracked_worktree_sha256: str | None = None,
    declarations: Iterable[DatasetDeclaration] = DECLARATIONS,
) -> dict[str, Any]:
    """Build a snapshot without reading any private or local-only artifact."""

    timestamp = generated_at or utc_timestamp()
    base_commit = repository_base_commit or git_head(repo_root)
    worktree_fingerprint = (
        tracked_worktree_sha256 or tracked_repository_fingerprint(repo_root)
    )
    datasets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for declaration in declarations:
        if declaration.dataset_id in seen_ids:
            raise SnapshotError(f"duplicate dataset id: {declaration.dataset_id}")
        if declaration.dataset_path in seen_paths:
            raise SnapshotError(f"duplicate dataset path: {declaration.dataset_path}")
        seen_ids.add(declaration.dataset_id)
        seen_paths.add(declaration.dataset_path)

        metadata = (
            _tracked_metadata(declaration, repo_root)
            if declaration.inspect_tracked
            else _declared_metadata(declaration)
        )
        raw = asdict(declaration)
        entry = {
            "dataset_id": raw["dataset_id"],
            "generated_at": timestamp,
            "repository_base_commit": base_commit,
            "repository_state": REPOSITORY_STATE,
            "tracked_worktree_sha256": worktree_fingerprint,
            "generator_version": GENERATOR_VERSION,
            "dataset_path": raw["dataset_path"],
            "availability": raw["availability"],
            "privacy_classification": raw["privacy_classification"],
            "source_role": raw["source_role"],
            "authority": raw["authority"],
            **metadata,
            "tracked_in_git": raw["tracked_in_git"],
            "reconstructable_from_clean_clone": raw[
                "reconstructable_from_clean_clone"
            ],
            "required_private_input": raw["required_private_input"],
            "generator_command": raw["generator_command"],
            "schema_version": raw["schema_version"],
            "eligible_for_training": raw["eligible_for_training"],
            "eligible_for_evaluation": raw["eligible_for_evaluation"],
            "eligible_for_reporting": raw["eligible_for_reporting"],
            "eligible_for_geographic_validation": raw[
                "eligible_for_geographic_validation"
            ],
            "notes": raw["notes"],
        }
        missing = set(REQUIRED_ENTRY_FIELDS) - set(entry)
        if missing:
            raise SnapshotError(
                f"{declaration.dataset_id} missing fields: {sorted(missing)}"
            )
        datasets.append(entry)

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generator_version": GENERATOR_VERSION,
        "generated_at": timestamp,
        "repository_base_commit": base_commit,
        "repository_state": REPOSITORY_STATE,
        "tracked_worktree_sha256": worktree_fingerprint,
        "generated": timestamp[:10],
        "commit": base_commit[:7],
        "availability_values": list(AVAILABILITY),
        "datasets": datasets,
    }


def render_manifest(manifest: Mapping[str, Any]) -> str:
    """Serialize the canonical JSON manifest."""

    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def build_legacy_snapshot(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Build the legacy-compatible path-to-row-count view."""

    return {
        "schema_version": "data-snapshot-compat.v2",
        "manifest_path": MANIFEST_PATH.as_posix(),
        "generator_version": manifest["generator_version"],
        "generated": manifest["generated"],
        "commit": manifest["commit"],
        "commit_semantic": "repository_base_commit",
        "repository_state": manifest["repository_state"],
        "tracked_worktree_sha256": manifest["tracked_worktree_sha256"],
        "datasets": {
            entry["dataset_path"]: entry["row_count"]
            for entry in manifest["datasets"]
        },
    }


def render_legacy_snapshot(manifest: Mapping[str, Any]) -> str:
    """Serialize the backwards-compatible snapshot view."""

    return json.dumps(build_legacy_snapshot(manifest), indent=2) + "\n"


def _md(value: object) -> str:
    if value is None:
        return "—"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _flag(value: bool) -> str:
    return "yes" if value else "no"


def render_markdown(manifest: Mapping[str, Any]) -> str:
    """Render the human snapshot directly from canonical manifest data."""

    labels = {
        "tracked_and_immediately_available": "Tracked and immediately available",
        "generated_from_tracked_inputs": "Generated from tracked inputs",
        "requires_authorized_private_input": "Requires authorized private input",
        "local_only_artifact": "Local-only artifact",
        "missing": "Missing",
        "deprecated": "Deprecated",
        "research_only": "Research-only",
    }
    lines = [
        "# Data Snapshot Manifest",
        "",
        (
            f"Generated from `{MANIFEST_PATH.as_posix()}` by "
            f"`scripts/build_data_snapshot.py` (`{manifest['generator_version']}`) "
            f"at `{manifest['generated_at']}` from tracked workspace content based "
            f"on commit `{manifest['repository_base_commit']}` and bound by "
            f"SHA-256 `{manifest['tracked_worktree_sha256']}`. "
            "This is base-plus-worktree provenance, not a claim that the base "
            "commit contains the generated artifacts. Do not hand-edit this file."
        ),
        "",
        "## Availability semantics",
        "",
    ]
    for value in manifest["availability_values"]:
        lines.append(f"- `{value}` — {labels[value]}.")
    lines.extend(
        [
            "",
            "## Inventory",
            "",
            (
                "| Dataset | Availability | Rows × columns | Source role | "
                "Train / eval / report / geo | Clean clone | Private input |"
            ),
            "|---|---|---:|---|---|---:|---:|",
        ]
    )
    for entry in manifest["datasets"]:
        shape = (
            "—"
            if entry["row_count"] is None
            else f"{entry['row_count']:,} × {_md(entry['column_count'])}"
        )
        eligibility = " / ".join(
            _flag(entry[field])
            for field in (
                "eligible_for_training",
                "eligible_for_evaluation",
                "eligible_for_reporting",
                "eligible_for_geographic_validation",
            )
        )
        lines.append(
            "| "
            f"`{_md(entry['dataset_path'])}` | "
            f"`{_md(entry['availability'])}` | {shape} | "
            f"`{_md(entry['source_role'])}` | {eligibility} | "
            f"{_flag(entry['reconstructable_from_clean_clone'])} | "
            f"{_flag(entry['required_private_input'])} |"
        )

    lines.extend(["", "## Authoritative private inputs", ""])
    for entry in manifest["datasets"]:
        if not entry["required_private_input"]:
            continue
        digest = entry["sha256"] or "not approved / unavailable"
        lines.append(
            f"- `{entry['dataset_id']}`: `{entry['availability']}`; expected "
            f"SHA-256 `{digest}`. {_md(entry['notes'])}"
        )

    lines.extend(
        [
            "",
            "## Reproducibility contract",
            "",
            "A clean clone can validate every tracked entry and all committed "
            "snapshot representations without any private file:",
            "",
            "```bash",
            "python scripts/build_data_snapshot.py --check",
            "```",
            "",
            "The check validates tracked row counts, column counts, sizes, and "
            "SHA-256 hashes. Private/local-only declarations use pinned metadata; "
            "their incidental presence cannot change committed outputs. An explicit "
            "private rebuild requires `--source-path` and fails closed if the input "
            "is absent, has an unapproved hash, or has no approved hash contract.",
            "",
            "Synthetic data is excluded from default training, evaluation, "
            "reporting, and geographic validation. The Insurance costbook is "
            "authorized costbook truth for approved base-cost training and "
            "reporting, but is not transaction or final-paid truth and supplies no "
            "geographic evidence. Private RealBooks rehab exports are never "
            "committed or silently replaced by synthetic data.",
            "",
        ]
    )
    return "\n".join(lines)


def validate_manifest_files(
    manifest: Mapping[str, Any], *, repo_root: Path = REPO
) -> None:
    """Validate every manifest entry declared as tracked."""

    for entry in manifest["datasets"]:
        missing = set(REQUIRED_ENTRY_FIELDS) - set(entry)
        if missing:
            raise SnapshotError(
                f"{entry.get('dataset_id', '<unknown>')} missing fields: "
                f"{sorted(missing)}"
            )
        if entry["availability"] not in AVAILABILITY:
            raise SnapshotError(
                f"unsupported availability for {entry['dataset_id']}: "
                f"{entry['availability']}"
            )
        path = repo_root / entry["dataset_path"]
        if entry["availability"] == "missing":
            if path.exists() or path.is_symlink():
                raise SnapshotError(
                    "artifact declared missing is present: "
                    f"{entry['dataset_path']}"
                )
            continue
        if not entry["tracked_in_git"]:
            continue
        if not path.is_file():
            raise SnapshotError(f"tracked manifest file is missing: {path}")
        actual_rows, actual_columns = tabular_shape(path)
        expected = {
            "row_count": actual_rows,
            "column_count": actual_columns,
            "file_size": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for field, actual in expected.items():
            if entry[field] != actual:
                raise SnapshotError(
                    f"manifest mismatch for {entry['dataset_path']} {field}: "
                    f"recorded={entry[field]!r}, actual={actual!r}"
                )


def validate_unified_pricing_release_alignment(
    manifest: Mapping[str, Any], release: Mapping[str, Any]
) -> None:
    """Bind canonical pricing declarations to the tracked release identities.

    This comparison uses metadata only, so a clean clone or source archive can
    reject contradictory model lineage without reading any private artifact.
    """

    datasets = manifest.get("datasets")
    artifacts = release.get("artifacts")
    if not isinstance(datasets, list) or not isinstance(artifacts, Mapping):
        raise SnapshotError("unified pricing release alignment input is malformed")
    by_id = {
        entry.get("dataset_id"): entry
        for entry in datasets
        if isinstance(entry, Mapping)
        and isinstance(entry.get("dataset_id"), str)
    }
    for artifact_id, dataset_id in UNIFIED_PRICING_RELEASE_DATASETS.items():
        entry = by_id.get(dataset_id)
        artifact = artifacts.get(artifact_id)
        if not isinstance(entry, Mapping) or not isinstance(artifact, Mapping):
            raise SnapshotError(
                "unified pricing release alignment is missing "
                f"dataset={dataset_id!r} or artifact={artifact_id!r}"
            )
        comparisons = {"dataset_path": "path"}
        comparisons.update(
            {field: field for field in UNIFIED_PRICING_IDENTITY_FIELDS}
        )
        for dataset_field, artifact_field in comparisons.items():
            declared = entry.get(dataset_field)
            released = artifact.get(artifact_field)
            if declared != released:
                raise SnapshotError(
                    "unified pricing release mismatch for "
                    f"{dataset_id} {dataset_field}: "
                    f"snapshot={declared!r}, release={released!r}"
                )


def _unified_pricing_release(repo_root: Path) -> dict[str, Any]:
    path = repo_root / UNIFIED_PRICING_RELEASE_PATH
    if not path.is_file():
        raise SnapshotError(
            "unified pricing release manifest is missing: "
            f"{UNIFIED_PRICING_RELEASE_PATH}"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"cannot read unified pricing release manifest: {path}") from exc
    if not isinstance(payload, dict):
        raise SnapshotError("unified pricing release manifest must be a JSON object")
    return payload


def require_private_source(
    dataset_id: str,
    source_path: Path | None,
    *,
    declarations: Iterable[DatasetDeclaration] = DECLARATIONS,
) -> DatasetDeclaration:
    """Fail closed unless an explicit private source satisfies its hash contract."""

    by_id = {item.dataset_id: item for item in declarations}
    declaration = by_id.get(dataset_id)
    if declaration is None or not declaration.required_private_input:
        raise PrivateInputRequiredError(
            f"{dataset_id!r} is not a declared private-input dataset"
        )
    if source_path is None:
        expected = declaration.expected_sha256 or "no approved hash recorded"
        raise PrivateInputRequiredError(
            f"private rebuild for {dataset_id!r} requires an explicit "
            f"--source-path to an authorized input (expected SHA-256: {expected}); "
            "no private source is bundled in a clean clone"
        )
    if not source_path.is_file():
        raise PrivateInputRequiredError(
            f"private rebuild source does not exist or is not a file: {source_path}"
        )
    if declaration.expected_sha256 is None:
        raise PrivateInputRequiredError(
            f"private rebuild for {dataset_id!r} is blocked: no approved source "
            "SHA-256 is recorded in the snapshot declaration"
        )
    actual_hash = sha256_file(source_path)
    if actual_hash != declaration.expected_sha256:
        raise PrivateInputRequiredError(
            f"private rebuild source hash mismatch for {dataset_id!r}: expected "
            f"{declaration.expected_sha256}, got {actual_hash}"
        )
    return declaration


def _existing_manifest(repo_root: Path) -> dict[str, Any]:
    path = repo_root / MANIFEST_PATH
    if not path.is_file():
        raise SnapshotError(f"snapshot manifest is missing: {MANIFEST_PATH}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"cannot read snapshot manifest: {path}") from exc


def expected_outputs(manifest: Mapping[str, Any]) -> dict[Path, str]:
    """Return all generated representations for comparison or writing."""

    return {
        MANIFEST_PATH: render_manifest(manifest),
        LEGACY_PATH: render_legacy_snapshot(manifest),
        MARKDOWN_PATH: render_markdown(manifest),
    }


def check_outputs(
    *, repo_root: Path = REPO, source_archive: bool = False
) -> None:
    """Compare committed representations, with an explicit Git-less mode.

    A source archive cannot prove commit ancestry or enumerate Git's tracked-file
    set. ``source_archive=True`` skips only that repository-provenance assertion;
    pinned dataset hashes, shapes, declarations, and all generated
    representations remain mandatory.
    """

    if source_archive and is_git_worktree(repo_root):
        raise SnapshotError(
            "source archive check requires a Git-less directory; use --check "
            "inside a Git worktree"
        )

    existing = _existing_manifest(repo_root)
    generated_at = existing.get("generated_at")
    repository_base_commit = existing.get("repository_base_commit")
    tracked_worktree_sha256 = existing.get("tracked_worktree_sha256")
    if (
        not isinstance(generated_at, str)
        or not isinstance(repository_base_commit, str)
        or not isinstance(tracked_worktree_sha256, str)
    ):
        raise SnapshotError(
            "snapshot manifest lacks pinned workspace-provenance metadata"
        )
    if not source_archive:
        validate_repository_provenance(existing, repo_root=repo_root)
    candidate = build_snapshot(
        repo_root=repo_root,
        generated_at=generated_at,
        repository_base_commit=repository_base_commit,
        tracked_worktree_sha256=tracked_worktree_sha256,
    )
    validate_manifest_files(candidate, repo_root=repo_root)
    validate_unified_pricing_release_alignment(
        candidate, _unified_pricing_release(repo_root)
    )
    for relative_path, expected in expected_outputs(candidate).items():
        path = repo_root / relative_path
        if not path.is_file():
            raise SnapshotError(f"generated snapshot artifact is missing: {relative_path}")
        actual = path.read_text(encoding="utf-8")
        if actual != expected:
            raise SnapshotError(
                f"generated snapshot artifact is stale: {relative_path}; run "
                "python scripts/build_data_snapshot.py"
            )


def write_outputs(manifest: Mapping[str, Any], *, repo_root: Path = REPO) -> None:
    """Write all generated representations from one in-memory manifest."""

    validate_manifest_files(manifest, repo_root=repo_root)
    validate_unified_pricing_release_alignment(
        manifest, _unified_pricing_release(repo_root)
    )
    for relative_path, payload in expected_outputs(manifest).items():
        path = repo_root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
        print(f"wrote {relative_path}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify committed snapshot outputs without reading private inputs",
    )
    parser.add_argument(
        "--source-archive-check",
        action="store_true",
        help=(
            "validate a documented Git-less source archive while explicitly "
            "skipping only Git ancestry/tracked-file enumeration"
        ),
    )
    parser.add_argument(
        "--private-rebuild",
        metavar="DATASET_ID",
        help="run fail-closed preflight for an explicitly supplied private input",
    )
    parser.add_argument(
        "--source-path",
        type=Path,
        help="authorized source path used only with --private-rebuild",
    )
    args = parser.parse_args(argv)
    selected = sum(
        bool(value)
        for value in (args.check, args.source_archive_check, args.private_rebuild)
    )
    if selected > 1:
        parser.error(
            "--check, --source-archive-check, and --private-rebuild are mutually exclusive"
        )
    if args.source_path and not args.private_rebuild:
        parser.error("--source-path requires --private-rebuild")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.private_rebuild:
            declaration = require_private_source(args.private_rebuild, args.source_path)
            print(
                f"private source preflight passed for {declaration.dataset_id}; "
                f"approved generator: {declaration.generator_command or 'none'}"
            )
            return 0
        if args.check or args.source_archive_check:
            check_outputs(source_archive=args.source_archive_check)
            suffix = " for a Git-less source archive" if args.source_archive_check else ""
            print(f"data snapshot v2 is current{suffix}")
            return 0
        manifest = build_snapshot()
        write_outputs(manifest)
        return 0
    except SnapshotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

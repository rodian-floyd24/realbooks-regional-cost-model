"""Focused governance and clean-clone tests for data snapshot v2."""

from __future__ import annotations

import copy
import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/build_data_snapshot.py"
MANIFEST = REPO / "data/manifests/data_snapshot.v2.json"
LEGACY = REPO / "data/data_snapshot.json"
MARKDOWN = REPO / "data/DATA_SNAPSHOT.md"
RELEASE = REPO / "data/manifests/unified_pricing_release.v2.json"
EXPECTED_INSURANCE_HASH = (
    "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
)


def _is_git_worktree() -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_data_snapshot", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = _load_builder()


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _by_id(manifest: dict) -> dict[str, dict]:
    return {entry["dataset_id"]: entry for entry in manifest["datasets"]}


def test_source_archive_check_preserves_non_git_integrity_validation(
    tmp_path: Path,
) -> None:
    """Git-less archives skip ancestry only, not manifest/file validation."""

    manifest = _manifest()
    archive = tmp_path / "source-archive"
    archive.mkdir()
    for relative_path in builder.expected_outputs(manifest):
        source = REPO / relative_path
        destination = archive / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
    for entry in manifest["datasets"]:
        if not entry["tracked_in_git"]:
            continue
        source = REPO / entry["dataset_path"]
        destination = archive / entry["dataset_path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())

    builder.check_outputs(repo_root=archive, source_archive=True)


@pytest.mark.skipif(not _is_git_worktree(), reason="requires a Git worktree")
def test_source_archive_mode_rejects_normal_git_worktree() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--source-archive-check"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "requires a Git-less directory" in result.stderr


def test_manifest_entries_have_every_v2_field_and_availability() -> None:
    manifest = _manifest()
    required = set(builder.REQUIRED_ENTRY_FIELDS)
    assert manifest["schema_version"] == "realbooks-data-snapshot.v2"
    assert manifest["generator_version"] == "data-snapshot-builder.v2"
    assert len(manifest["repository_base_commit"]) == 40
    assert manifest["repository_state"] == builder.REPOSITORY_STATE
    assert len(manifest["tracked_worktree_sha256"]) == 64
    assert set(manifest["availability_values"]) == set(builder.AVAILABILITY)
    assert {entry["availability"] for entry in manifest["datasets"]} == set(
        builder.AVAILABILITY
    )
    for entry in manifest["datasets"]:
        assert required <= set(entry)
        assert entry["generated_at"] == manifest["generated_at"]
        assert entry["repository_base_commit"] == manifest["repository_base_commit"]
        assert entry["repository_state"] == manifest["repository_state"]
        assert (
            entry["tracked_worktree_sha256"]
            == manifest["tracked_worktree_sha256"]
        )
        assert entry["generator_version"] == manifest["generator_version"]


def test_insurance_authority_hash_and_geography_exclusion_are_pinned() -> None:
    insurance = _by_id(_manifest())["insurance_2026_q2_costbook"]
    assert insurance["availability"] == "requires_authorized_private_input"
    assert insurance["sha256"] == EXPECTED_INSURANCE_HASH
    assert insurance["row_count"] == 11_649
    assert insurance["column_count"] == 10
    assert insurance["source_role"] == "authoritative_costbook_training_truth"
    assert insurance["authority"] == "RealBooks_Aaron"
    assert insurance["eligible_for_training"] is True
    assert insurance["eligible_for_reporting"] is True
    assert insurance["eligible_for_geographic_validation"] is False
    assert insurance["tracked_in_git"] is False
    assert insurance["required_private_input"] is True
    assert "Not an observed bid" in insurance["notes"]

    datasets = _by_id(_manifest())
    training = datasets["insurance_2026_q2_training_v1"]
    quarantine = datasets["insurance_2026_q2_quarantine_v1"]
    all_rows = datasets["insurance_2026_q2_all_rows_v1"]
    assert training["row_count"] == 3_950
    assert training["sha256"] == (
        "86eaed4b55da864a55629dd4936b4f64c4af905b5ecc3d0360743422ff4d785d"
    )
    assert training["eligible_for_training"] is True
    assert training["eligible_for_reporting"] is True
    assert training["eligible_for_geographic_validation"] is False
    assert quarantine["row_count"] == 7_699
    assert quarantine["eligible_for_training"] is False
    assert all_rows["row_count"] == training["row_count"] + quarantine["row_count"]
    assert all_rows["eligible_for_training"] is False


def test_unified_source_manifest_and_cpi_prior_are_clean_clone_inputs() -> None:
    datasets = _by_id(_manifest())
    source_manifest = datasets["unified_pricing_source_inputs_v1"]
    assert source_manifest["tracked_in_git"] is True
    assert source_manifest["reconstructable_from_clean_clone"] is True
    assert source_manifest["required_private_input"] is False
    assert source_manifest["row_count"] is None
    assert source_manifest["eligible_for_training"] is False

    prior = datasets["faster_freedom_scope_catalog_cpi_2026_06_v1"]
    assert prior["row_count"] == 56
    assert prior["column_count"] == 78
    assert prior["source_role"] == "static_catalog_prior"
    assert prior["eligible_for_training"] is False
    assert prior["eligible_for_geographic_validation"] is False
    assert "native-namespace" in prior["notes"]


def test_realbooks_private_exports_and_system_allowance_are_explicit() -> None:
    export = _by_id(_manifest())["realbooks_rehab_development_current_export_v1"]
    assert export["availability"] == "requires_authorized_private_input"
    assert export["required_private_input"] is True
    assert export["reconstructable_from_clean_clone"] is False
    assert export["source_role"] == "system_allowance"
    assert export["authority"] == "RealBooks_development_database"
    assert export["row_count"] == 652
    assert export["sha256"] == (
        "2c5e196673d0a7b3a9981db52e7285a67726fa051f1a5b52c183484b4fec8018"
    )
    assert "not verified as a production snapshot" in export["notes"]
    assert "typical_cost remains system_allowance" in export["notes"]

    historical = _by_id(_manifest())["realbooks_rehab_reconstructed_613_v1"]
    assert historical["availability"] == "requires_authorized_private_input"
    assert historical["authority"] == "RealBooks_development_database"
    assert historical["row_count"] == 613
    assert historical["sha256"] == (
        "9ab1c861a8496dead1cf43c03f285b2e582ba322a9763fc06df757708ae99100"
    )
    assert "cannot prove identical August 16 membership" in historical["notes"]

    sidecar = _by_id(_manifest())[
        "realbooks_rehab_reviewed_item_mapping_sidecar_v1"
    ]
    assert sidecar["availability"] == "missing"
    assert sidecar["row_count"] is None
    assert "Name-only UID candidates cannot substitute" in sidecar["notes"]


def test_historical_613_evidence_is_declared_as_local_aggregate_only() -> None:
    datasets = _by_id(_manifest())
    category = datasets["realbooks_rehab_historical_category_aggregate_local"]
    coverage = datasets["realbooks_rehab_historical_field_coverage_local"]
    migration = datasets["realbooks_rehab_historical_migration_audit_local"]
    pair_log = datasets["realbooks_rehab_historical_pair_review_log_local"]

    assert category["availability"] == "local_only_artifact"
    assert category["row_count"] == 35
    assert category["tracked_in_git"] is False
    assert "not the 613 canonical item records" in category["notes"]
    assert coverage["sha256"] == (
        "97758cc9343bcc720c1e4fcf42ed81a8010d54e62142107148e45566dd18f508"
    )
    assert migration["eligible_for_training"] is False
    assert pair_log["file_size"] == 75_189
    assert "164-label-pair" in pair_log["notes"]


def test_tracked_manifest_hash_shape_and_size_consistency() -> None:
    builder.validate_manifest_files(_manifest(), repo_root=REPO)


def test_unified_pricing_artifact_identities_match_release_manifest() -> None:
    release = json.loads(RELEASE.read_text(encoding="utf-8"))

    builder.validate_unified_pricing_release_alignment(_manifest(), release)


def test_unified_pricing_release_alignment_rejects_snapshot_mismatch() -> None:
    manifest = copy.deepcopy(_manifest())
    release = json.loads(RELEASE.read_text(encoding="utf-8"))
    _by_id(manifest)["unified_pricing_estimator_v1"]["sha256"] = "0" * 64

    with pytest.raises(builder.SnapshotError, match="release mismatch.*sha256"):
        builder.validate_unified_pricing_release_alignment(manifest, release)


def test_check_is_deterministic_without_private_inputs() -> None:
    flag = "--check" if _is_git_worktree() else "--source-archive-check"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), flag],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "data snapshot v2 is current" in result.stdout


@pytest.mark.skipif(
    not _is_git_worktree(),
    reason="tracked-worktree fingerprint assertion requires Git metadata",
)
def test_repository_provenance_binds_the_tracked_worktree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _manifest()
    assert manifest["tracked_worktree_sha256"] == (
        builder.tracked_repository_fingerprint(REPO)
    )
    builder.validate_repository_provenance(manifest, repo_root=REPO)

    monkeypatch.setattr(
        builder,
        "tracked_repository_fingerprint",
        lambda repo_root: "0" * 64,
    )
    with pytest.raises(builder.SnapshotError, match="fingerprint is stale"):
        builder.validate_repository_provenance(manifest, repo_root=REPO)


def test_markdown_and_legacy_views_are_generated_from_v2() -> None:
    manifest = _manifest()
    assert MARKDOWN.read_text(encoding="utf-8") == builder.render_markdown(manifest)
    assert LEGACY.read_text(encoding="utf-8") == builder.render_legacy_snapshot(
        manifest
    )
    legacy = json.loads(LEGACY.read_text(encoding="utf-8"))
    assert legacy["generated"] == manifest["generated"]
    assert legacy["commit"] == manifest["commit"]
    assert legacy["commit_semantic"] == "repository_base_commit"
    assert legacy["repository_state"] == manifest["repository_state"]
    assert (
        legacy["tracked_worktree_sha256"]
        == manifest["tracked_worktree_sha256"]
    )
    assert legacy["datasets"] == {
        entry["dataset_path"]: entry["row_count"]
        for entry in manifest["datasets"]
    }


def test_prompt1_snapshot_does_not_claim_a_governance_decision() -> None:
    datasets = _by_id(_manifest())
    historical_release = datasets["unified_pricing_release_v1"]
    release_entry = datasets["unified_pricing_release_v2"]
    public_entry = datasets["public_pricing_calculator_bundle_v2"]
    release = json.loads(
        (
            REPO / "data/manifests/unified_pricing_release.v2.json"
        ).read_text(encoding="utf-8")
    )

    assert all(
        policy["production_promotion"] is None
        for policy in release["head_serving_policies"].values()
    )
    assert historical_release["availability"] == "deprecated"
    assert historical_release["generator_command"] is None
    assert "historical v1" in historical_release["notes"]
    assert release_entry["availability"] == "tracked_and_immediately_available"
    assert release_entry["generator_command"] == (
        "python scripts/build_unified_pricing_release.py --check"
    )
    reference_readme = (REPO / "data/reference/README.md").read_text(
        encoding="utf-8"
    )
    assert "unified_pricing_release.v2.json` is the current" in reference_readme
    assert "unified_pricing_release.v1.json` is deprecated historical" in (
        reference_readme
    )
    assert (
        "No production-promotion record currently exists."
        in release_entry["notes"]
    )
    assert (
        "per-head reviewer-approved production decisions"
        not in release_entry["notes"]
    )
    assert public_entry["availability"] == "missing"
    assert public_entry["tracked_in_git"] is False
    assert "Publication remains blocked" in public_entry["notes"]
    assert not (
        REPO / "artifacts/public/unified_pricing_calculator_bundle.v2.json"
    ).exists()
    assert not (
        REPO
        / "artifacts/public/unified_pricing_calculator_bundle.v2.manifest.json"
    ).exists()


def test_missing_declaration_fails_if_blocked_artifact_appears(
    tmp_path: Path,
) -> None:
    entry = dict(
        _by_id(_manifest())["public_pricing_calculator_bundle_manifest_v2"]
    )
    entry["dataset_path"] = "artifacts/public/blocked-v2.manifest.json"
    blocked_path = tmp_path / entry["dataset_path"]
    blocked_path.parent.mkdir(parents=True)
    blocked_path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(builder.SnapshotError, match="declared missing is present"):
        builder.validate_manifest_files({"datasets": [entry]}, repo_root=tmp_path)


def test_private_rebuild_without_source_fails_closed() -> None:
    with pytest.raises(builder.PrivateInputRequiredError, match="requires an explicit"):
        builder.require_private_source("insurance_2026_q2_costbook", None)

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--private-rebuild",
            "insurance_2026_q2_costbook",
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "no private source is bundled in a clean clone" in result.stderr
    assert EXPECTED_INSURANCE_HASH in result.stderr


def test_private_rebuild_rejects_wrong_hash(tmp_path: Path) -> None:
    source = tmp_path / "insurance-2026-q2.xlsx"
    source.write_bytes(b"not the authorized workbook")
    with pytest.raises(builder.PrivateInputRequiredError, match="hash mismatch"):
        builder.require_private_source("insurance_2026_q2_costbook", source)


def test_data_role_registry_enforces_authority_and_financial_stages() -> None:
    path = REPO / "data/reference/realbooks_data_role_registry.v1.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_role = {row["source_role"]: row for row in rows}
    costbook = by_role["authoritative_costbook_training_truth"]
    assert costbook["authority"] == "RealBooks_Aaron"
    assert costbook["eligible_for_training"] == "true"
    assert costbook["eligible_for_reporting"] == "true"
    assert costbook["eligible_for_internal_costbook_validation"] == "true"
    assert costbook["eligible_for_geographic_validation"] == "false"
    assert costbook["financial_semantic"] != "benchmark_prior"

    expected_stages = {
        "system_allowance",
        "user_override",
        "contractor_bid",
        "approved_contract",
        "final_invoice",
        "final_paid",
    }
    assert expected_stages <= {row["financial_semantic"] for row in rows}
    assert by_role["synthetic_scenario_prior"]["default_partition"] == "excluded"
    for field in (
        "eligible_for_training",
        "eligible_for_evaluation",
        "eligible_for_reporting",
        "eligible_for_geographic_validation",
    ):
        assert by_role["synthetic_scenario_prior"][field] == "false"


def test_manifest_validation_detects_tracked_file_tamper(tmp_path: Path) -> None:
    tracked = tmp_path / "tracked.csv"
    tracked.write_text("a,b\n1,2\n", encoding="utf-8")
    declaration = builder.DatasetDeclaration(
        dataset_id="tracked",
        dataset_path="tracked.csv",
        availability="tracked_and_immediately_available",
        privacy_classification="public",
        source_role="reference",
        authority="test",
        schema_version="test.v1",
        eligible_for_training=False,
        eligible_for_evaluation=False,
        eligible_for_reporting=False,
        eligible_for_geographic_validation=False,
        tracked_in_git=True,
        reconstructable_from_clean_clone=True,
        required_private_input=False,
        generator_command=None,
        notes="fixture",
        inspect_tracked=True,
    )
    manifest = builder.build_snapshot(
        repo_root=tmp_path,
        generated_at="2026-08-18T00:00:00Z",
        repository_base_commit="a" * 40,
        tracked_worktree_sha256="b" * 64,
        declarations=(declaration,),
    )
    tracked.write_text("a,b\n9,9\n", encoding="utf-8")
    with pytest.raises(builder.SnapshotError, match="manifest mismatch"):
        builder.validate_manifest_files(manifest, repo_root=tmp_path)

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
import stat

import pytest

import realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates as candidate_module

from realbooks_cost_model.integration.realbooks_rehab import (
    COHORT_QUERY_VERSION,
    CROSSWALK_COLUMNS,
    SNAPSHOT_CANONICALIZATION_VERSION,
    CanonicalRealBooksRehabExport,
    SourceSnapshotIntegrityError,
    compute_source_snapshot_sha256,
    compute_taxonomy_snapshot_sha256,
)
from realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates import (
    ITEM_REVIEW_COLUMNS,
    CandidateBuildError,
    build_candidate_artifacts,
    normalize_label,
    sha256_file,
    write_candidate_artifacts,
)


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts/build_realbooks_uid_crosswalk_candidates.py"
SPEC = importlib.util.spec_from_file_location("uid_candidate_cli", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)

STAMP = "2026-08-16T12:00:00Z"
CATALOG_VERSION = "faster-freedom-scope-catalog.test.v1"


def _soft_delete_fields(*, active: bool = True) -> dict[str, object]:
    return {
        "create_timestamp": STAMP,
        "update_timestamp": STAMP,
        "delete_timestamp": None if active else STAMP,
        "is_archived": not active,
    }


def _property(
    *,
    uid: int,
    name: str,
    display_name: str | None = None,
    unit: str | None = "job",
    category_id: int = 400,
    active: bool = True,
) -> dict[str, object]:
    return {
        **_soft_delete_fields(active=active),
        "uid": uid,
        "category_id": category_id,
        "name": name,
        "display_name": display_name,
        "cost_type": "fixed",
        "unit": unit,
        "typical_cost": "10000.00",
    }


def _export(
    *,
    properties: list[dict[str, object]] | None = None,
    item_category: str | None = "KITCHEN",
    item_property: str | None = "Full replacement",
    item_display: str | None = "Full Replacement",
    item_active: bool = True,
    catalog_version: str = CATALOG_VERSION,
) -> CanonicalRealBooksRehabExport:
    payload = {
            "schema_version": "realbooks-rehab-export.v1",
            "catalog_version": catalog_version,
            "source_system": "Synthetic RealBooks contract fixture",
            "source_snapshot_sha256": "0" * 64,
            "snapshot_canonicalization_version": SNAPSHOT_CANONICALIZATION_VERSION,
            "cohort_name": "synthetic-active-rehab-items",
            "cohort_query_version": COHORT_QUERY_VERSION,
            "cohort_cutoff_exclusive": "2026-08-17T00:00:00Z",
            "snapshot_as_of": STAMP,
            "exported_at": STAMP,
            "projects": [],
            "assets": [],
            "rehab_regions": [],
            "rehab_categories": [
                {
                    **_soft_delete_fields(),
                    "uid": 400,
                    "name": "Kitchen",
                    "display_name": "Kitchen",
                    "description": "Synthetic fixture category",
                }
            ],
            "rehab_properties": properties
            or [_property(uid=500, name="Full-Replacement", display_name="Full Replacement")],
            "rehab_calculations": [],
            "rehab_calculation_items": [
                {
                    **_soft_delete_fields(active=item_active),
                    "uid": 700,
                    "calculation_id": 600,
                    "category_name": item_category,
                    "property_name": item_property,
                    "property_display_name": item_display,
                    "typical_cost": "10000.00",
                    "quantity": "1",
                    "notes": "Synthetic review-queue fixture",
                }
            ],
            "source_identities": [
                {
                    "rehab_calculation_item_uid": 700,
                    "source_record_id": "rehab-items:700",
                    "source_row": 2,
                    "governed_scope_id": None,
                    "scope_mapping_method": None,
                    "scope_mapping_reviewed_by": None,
                    "scope_mapping_reviewed_at": None,
                }
            ],
            "item_unit_assertions": [],
        }
    unhashed = CanonicalRealBooksRehabExport.model_validate(payload)
    payload["source_snapshot_sha256"] = compute_source_snapshot_sha256(unhashed)
    return CanonicalRealBooksRehabExport.model_validate(payload)


def _write_catalog(
    path: Path,
    *,
    category: str = "Kitchen",
    scope_name: str = "Full Replacement",
    scope_id: str = "kitchen__full_replacement",
    catalog_version: str = CATALOG_VERSION,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "catalog_version",
                "effective_date",
                "scope_id",
                "category",
                "scope_name",
                "unit",
                "active",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "catalog_version": catalog_version,
                "effective_date": "2026-07-28",
                "scope_id": scope_id,
                "category": category,
                "scope_name": scope_name,
                "unit": "job",
                "active": "true",
            }
        )
    return path


def _artifacts(tmp_path: Path, export: CanonicalRealBooksRehabExport):
    catalog = _write_catalog(tmp_path / "catalog.csv")
    return build_candidate_artifacts(
        export=export,
        catalog_path=catalog,
        source_transport_sha256="b" * 64,
    )


def test_normalization_is_conservative_and_punctuation_insensitive() -> None:
    assert normalize_label("  Basement/Foundation  ") == "basement foundation"
    assert normalize_label("VANITY & LIGHT") == "vanity and light"
    assert normalize_label("Asphalt") != normalize_label("Ashphalt")


def test_unique_name_match_uses_actual_uids_but_never_approves(
    tmp_path: Path,
) -> None:
    export = _export()
    source_identity_before = export.source_identities[0].model_dump(mode="json")

    artifacts = _artifacts(tmp_path, export)

    assert len(artifacts.crosswalk_rows) == 1
    candidate = artifacts.crosswalk_rows[0]
    assert candidate["rehab_category_uid"] == "400"
    assert candidate["rehab_category_name"] == "Kitchen"
    assert candidate["rehab_property_uid"] == "500"
    assert candidate["rehab_property_name"] == "Full-Replacement"
    assert candidate["rehab_property_display_name"] == "Full Replacement"
    assert candidate["rehab_property_unit"] == "job"
    assert candidate["mapping_status"] == "quarantined"
    assert candidate["mapping_confidence"] == ""
    assert "name_only" in candidate["mapping_method"]
    assert candidate["manual_review_required"] == "true"
    assert candidate["reviewed_by"] == ""
    assert candidate["reviewed_at"] == ""
    assert candidate["source_hash"] == compute_taxonomy_snapshot_sha256(export)
    assert artifacts.summary["taxonomy_snapshot_sha256"] == candidate["source_hash"]
    assert artifacts.summary["approval_status"] == (
        "review_required_no_candidates_approved"
    )
    assert export.source_identities[0].model_dump(mode="json") == source_identity_before


def test_item_queue_is_keyed_and_ready_for_later_review_sidecar(
    tmp_path: Path,
) -> None:
    artifacts = _artifacts(tmp_path, _export())

    assert len(artifacts.item_review_rows) == 1
    row = artifacts.item_review_rows[0]
    assert row["rehab_calculation_item_uid"] == "700"
    assert row["source_record_id"] == "rehab-items:700"
    assert row["source_row"] == "2"
    assert row["raw_category_name"] == "KITCHEN"
    assert row["raw_property_name"] == "Full replacement"
    assert row["raw_property_display_name"] == "Full Replacement"
    assert row["candidate_scope_id"] == "kitchen__full_replacement"
    assert row["candidate_rehab_property_uid"] == "500"
    assert row["candidate_rehab_property_unit"] == "job"
    assert row["mapping_status"] == "quarantined"
    assert row["reason_code"] == "unique_name_only_scope_property_candidate"
    assert row["manual_review_required"] == "true"
    for field in (
        "review_decision",
        "reviewed_scope_id",
        "reviewed_rehab_category_uid",
        "reviewed_rehab_property_uid",
        "reviewed_unit",
        "review_mapping_method",
        "reviewed_by",
        "reviewed_at",
        "review_notes",
    ):
        assert row[field] == ""
    item_summary = artifacts.summary["item_review"]
    assert item_summary["total_items"] == 1
    assert item_summary["items_with_scope_candidate"] == 1
    assert item_summary["items_with_scope_and_property_uid_candidate"] == 1
    assert item_summary["scope_and_property_uid_candidate_coverage"] == 1.0
    review_contract = artifacts.summary["review_contract"]
    assert review_contract["queue_row_key"] == [
        "rehab_calculation_item_uid",
        "source_record_id",
        "candidate_rank",
    ]
    assert review_contract["later_reviewed_sidecar_item_key"] == [
        "rehab_calculation_item_uid",
        "source_record_id",
    ]


def test_null_production_unit_stays_blank_and_review_only(tmp_path: Path) -> None:
    export = _export(properties=[_property(uid=500, name="Full Replacement", unit=None)])

    artifacts = _artifacts(tmp_path, export)

    assert artifacts.crosswalk_rows[0]["rehab_property_unit"] == ""
    assert artifacts.crosswalk_rows[0]["mapping_status"] == "quarantined"
    assert artifacts.item_review_rows[0]["candidate_rehab_property_unit"] == ""


def test_ambiguous_production_labels_preserve_every_actual_uid(
    tmp_path: Path,
) -> None:
    export = _export(
        properties=[
            _property(uid=500, name="Full-Replacement", display_name="Full Replacement"),
            _property(uid=501, name="Full Replacement", display_name="Alternate"),
        ]
    )

    artifacts = _artifacts(tmp_path, export)

    assert [row["rehab_property_uid"] for row in artifacts.crosswalk_rows] == [
        "500",
        "501",
    ]
    assert {row["mapping_status"] for row in artifacts.crosswalk_rows} == {
        "quarantined"
    }
    assert all(
        "ambiguous_candidate" in row["mapping_method"]
        for row in artifacts.crosswalk_rows
    )
    assert artifacts.summary["crosswalk_review"]["scope_disposition_counts"] == {
        "ambiguous_candidate": 1
    }
    assert [row["candidate_rehab_property_uid"] for row in artifacts.item_review_rows] == [
        "500",
        "501",
    ]
    assert {row["candidate_count"] for row in artifacts.item_review_rows} == {"2"}
    assert {
        row["reason_code"] for row in artifacts.item_review_rows
    } == {"ambiguous_name_only_scope_or_property_candidates"}
    queue_keys = {
        (
            row["rehab_calculation_item_uid"],
            row["source_record_id"],
            row["candidate_rank"],
        )
        for row in artifacts.item_review_rows
    }
    assert len(queue_keys) == 2


def test_candidate_artifacts_are_byte_deterministic_across_export_row_order(
    tmp_path: Path,
) -> None:
    property_500 = _property(
        uid=500,
        name="Full-Replacement",
        display_name="Full Replacement",
    )
    property_501 = _property(
        uid=501,
        name="Full Replacement",
        display_name="Alternate",
    )
    first_export = _export(properties=[property_501, property_500])
    second_export = _export(properties=[property_500, property_501])
    assert first_export.source_snapshot_sha256 == second_export.source_snapshot_sha256
    catalog = _write_catalog(tmp_path / "catalog.csv")

    first = build_candidate_artifacts(
        export=first_export,
        catalog_path=catalog,
        source_transport_sha256="b" * 64,
    )
    second = build_candidate_artifacts(
        export=second_export,
        catalog_path=catalog,
        source_transport_sha256="b" * 64,
    )

    assert first.crosswalk_csv == second.crosswalk_csv
    assert first.item_review_csv == second.item_review_csv
    assert first.summary_json == second.summary_json


def test_unmatched_scope_and_item_remain_explicit(tmp_path: Path) -> None:
    catalog = _write_catalog(
        tmp_path / "catalog.csv",
        category="Bathroom",
        scope_name="Vanity",
        scope_id="bathroom__vanity",
    )

    artifacts = build_candidate_artifacts(
        export=_export(),
        catalog_path=catalog,
        source_transport_sha256="b" * 64,
    )

    crosswalk = artifacts.crosswalk_rows[0]
    assert crosswalk["mapping_status"] == "unmatched"
    assert crosswalk["rehab_category_uid"] == ""
    assert crosswalk["rehab_property_uid"] == ""
    item = artifacts.item_review_rows[0]
    assert item["mapping_status"] == "unmatched"
    assert item["reason_code"] == "no_normalized_catalog_scope_candidate"
    assert item["candidate_scope_id"] == ""
    assert artifacts.summary["item_review"]["mapping_status_item_counts"] == {
        "unmatched": 1
    }


def test_catalog_version_mismatch_fails_closed(tmp_path: Path) -> None:
    catalog = _write_catalog(
        tmp_path / "catalog.csv",
        catalog_version="different-catalog.v1",
    )

    with pytest.raises(CandidateBuildError, match="catalog_version"):
        build_candidate_artifacts(
            export=_export(),
            catalog_path=catalog,
            source_transport_sha256="b" * 64,
        )


def test_tampered_canonical_snapshot_fails_before_candidate_generation(
    tmp_path: Path,
) -> None:
    export = _export()
    changed_property = export.rehab_properties[0].model_copy(
        update={"name": "Tampered property label"}
    )
    tampered = export.model_copy(update={"rehab_properties": [changed_property]})
    catalog = _write_catalog(tmp_path / "catalog.csv")

    with pytest.raises(SourceSnapshotIntegrityError, match="snapshot SHA-256 mismatch"):
        build_candidate_artifacts(
            export=tampered,
            catalog_path=catalog,
            source_transport_sha256="b" * 64,
        )


def test_orphan_production_property_fails_closed(tmp_path: Path) -> None:
    export = _export(
        properties=[_property(uid=500, name="Full Replacement", category_id=999)]
    )

    with pytest.raises(CandidateBuildError, match="no RehabCategory"):
        _artifacts(tmp_path, export)


def test_artifact_writer_refuses_existing_output_without_changing_set(
    tmp_path: Path,
) -> None:
    artifacts = _artifacts(tmp_path, _export())
    output_dir = tmp_path / "private-output"
    output_dir.mkdir()
    crosswalk = output_dir / "crosswalk.csv"
    item_queue = output_dir / "item-review.csv"
    summary = output_dir / "summary.json"
    crosswalk.write_text("sentinel\n", encoding="utf-8")

    with pytest.raises(CandidateBuildError, match="refusing to overwrite"):
        write_candidate_artifacts(
            artifacts,
            crosswalk_output=crosswalk,
            item_review_output=item_queue,
            summary_output=summary,
        )

    assert crosswalk.read_text(encoding="utf-8") == "sentinel\n"
    assert not item_queue.exists()
    assert not summary.exists()
    assert list(output_dir.glob(".*.tmp")) == []


def test_artifact_writer_rolls_back_partial_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifacts = _artifacts(tmp_path, _export())
    output_dir = tmp_path / "private-output"
    output_dir.mkdir()
    outputs = (
        output_dir / "crosswalk.csv",
        output_dir / "item-review.csv",
        output_dir / "summary.json",
    )
    real_link = candidate_module.os.link
    calls = 0

    def fail_second_link(source: Path, destination: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic publication failure")
        real_link(source, destination)

    monkeypatch.setattr(candidate_module.os, "link", fail_second_link)

    with pytest.raises(CandidateBuildError, match="partial outputs were rolled back"):
        write_candidate_artifacts(
            artifacts,
            crosswalk_output=outputs[0],
            item_review_output=outputs[1],
            summary_output=outputs[2],
        )

    assert all(not path.exists() for path in outputs)
    assert list(output_dir.glob(".*.tmp")) == []


def test_cli_writes_only_private_processed_outputs_and_safe_stdout(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = tmp_path / "repository"
    catalog = _write_catalog(
        repository / "data/reference/faster_freedom_scope_catalog.csv"
    )
    source = repository / "data/private/realbooks-export.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        json.dumps(_export().model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    crosswalk = repository / "data/processed/realbooks/candidates.v1.csv"
    item_queue = repository / "data/private/realbooks/item-review.v1.csv"
    summary = repository / "data/processed/realbooks/review-summary.v1.json"

    result = CLI.main(
        [
            "--input",
            str(source),
            "--crosswalk-output",
            str(crosswalk),
            "--item-review-output",
            str(item_queue),
            "--summary-output",
            str(summary),
            "--expected-input-sha256",
            sha256_file(source),
        ],
        repository_root=repository,
        catalog_path=catalog,
    )

    assert result == 0
    output = capsys.readouterr().out
    assert "scopes=1, items=1, queue_rows=1; approved=0" in output
    assert "Kitchen" not in output
    assert "Full-Replacement" not in output
    assert "rehab-items:700" not in output
    with crosswalk.open(newline="", encoding="utf-8") as stream:
        assert tuple(csv.DictReader(stream).fieldnames or ()) == CROSSWALK_COLUMNS
    with item_queue.open(newline="", encoding="utf-8") as stream:
        assert tuple(csv.DictReader(stream).fieldnames or ()) == ITEM_REVIEW_COLUMNS
    summary_payload = json.loads(summary.read_text(encoding="utf-8"))
    assert summary_payload["contains_row_level_data"] is False
    assert "Kitchen" not in summary.read_text(encoding="utf-8")
    assert summary_payload["artifacts"]["crosswalk_candidate"]["sha256"] == (
        sha256_file(crosswalk)
    )
    assert summary_payload["artifacts"]["item_scope_review_queue"]["sha256"] == (
        sha256_file(item_queue)
    )
    assert stat.S_IMODE(crosswalk.stat().st_mode) == 0o600
    assert stat.S_IMODE(item_queue.stat().st_mode) == 0o600
    assert stat.S_IMODE(summary.stat().st_mode) == 0o600


def test_cli_rejects_output_outside_private_processed_boundary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = tmp_path / "repository"
    catalog = _write_catalog(
        repository / "data/reference/faster_freedom_scope_catalog.csv"
    )
    source = repository / "data/private/realbooks-export.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        json.dumps(_export().model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(SystemExit) as exc:
        CLI.main(
            [
                "--input",
                str(source),
                "--crosswalk-output",
                str(repository / "public-candidates.csv"),
                "--item-review-output",
                str(repository / "data/private/item-review.csv"),
                "--summary-output",
                str(repository / "data/processed/summary.json"),
            ],
            repository_root=repository,
            catalog_path=catalog,
        )

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "must stay under data/private or data/processed" in error
    assert "rehab-items:700" not in error


def test_cli_never_overwrites_authorized_private_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = tmp_path / "repository"
    catalog = _write_catalog(
        repository / "data/reference/faster_freedom_scope_catalog.csv"
    )
    source = repository / "data/private/realbooks-export.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        json.dumps(_export().model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    original_hash = sha256_file(source)

    with pytest.raises(SystemExit) as exc:
        CLI.main(
            [
                "--input",
                str(source),
                "--crosswalk-output",
                str(repository / "data/processed/candidates.csv"),
                "--item-review-output",
                str(repository / "data/private/item-review.csv"),
                "--summary-output",
                str(source),
            ],
            repository_root=repository,
            catalog_path=catalog,
        )

    assert exc.value.code == 2
    assert sha256_file(source) == original_hash
    error = capsys.readouterr().err
    assert "must not overwrite the authorized private input" in error
    assert "rehab-items:700" not in error

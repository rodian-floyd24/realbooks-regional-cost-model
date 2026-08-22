from __future__ import annotations

import csv
import importlib.util
import io
import json
import stat
from pathlib import Path

import pytest

from realbooks_cost_model.integration.realbooks_rehab import (
    COHORT_QUERY_VERSION,
    SNAPSHOT_CANONICALIZATION_VERSION,
    CanonicalRealBooksRehabExport,
    compute_source_snapshot_sha256,
    load_scope_property_crosswalk,
)
from realbooks_cost_model.integration.realbooks_reviewed_sidecar import (
    ReviewedSidecarError,
    SIDECAR_COLUMNS,
    SidecarDecision,
    compile_reviewed_mapping_artifacts,
    load_reviewed_item_sidecar,
    overlay_reviewed_item_sidecar,
    validate_review_output_path,
    write_reviewed_mapping_artifacts,
)
from realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates import (
    ITEM_REVIEW_COLUMNS,
    build_candidate_artifacts,
    render_csv,
    sha256_file,
)


ROOT = Path(__file__).resolve().parents[1]
COMPILER_SPEC = importlib.util.spec_from_file_location(
    "reviewed_sidecar_cli", ROOT / "scripts/compile_realbooks_reviewed_sidecar.py"
)
assert COMPILER_SPEC is not None and COMPILER_SPEC.loader is not None
COMPILER_CLI = importlib.util.module_from_spec(COMPILER_SPEC)
COMPILER_SPEC.loader.exec_module(COMPILER_CLI)
RECONCILE_SPEC = importlib.util.spec_from_file_location(
    "reviewed_sidecar_reconcile_cli",
    ROOT / "scripts/reconcile_realbooks_rehab_export.py",
)
assert RECONCILE_SPEC is not None and RECONCILE_SPEC.loader is not None
RECONCILE_CLI = importlib.util.module_from_spec(RECONCILE_SPEC)
RECONCILE_SPEC.loader.exec_module(RECONCILE_CLI)

STAMP = "2026-08-16T12:00:00Z"
CATALOG_VERSION = "faster-freedom-scope-catalog.test.v1"


def _soft_delete_fields() -> dict[str, object]:
    return {
        "create_timestamp": STAMP,
        "update_timestamp": STAMP,
        "delete_timestamp": None,
        "is_archived": False,
    }


def _export(*, ambiguous: bool = False) -> CanonicalRealBooksRehabExport:
    properties = [
        {
            **_soft_delete_fields(),
            "uid": 500,
            "category_id": 400,
            "name": "Full Replacement",
            "display_name": "Full Replacement",
            "cost_type": "fixed",
            "unit": "job",
            "typical_cost": "10000.00",
        }
    ]
    if ambiguous:
        properties.append({**properties[0], "uid": 501})
    payload = {
        "schema_version": "realbooks-rehab-export.v1",
        "catalog_version": CATALOG_VERSION,
        "source_system": "Synthetic RealBooks reviewed-sidecar fixture",
        "source_snapshot_sha256": "0" * 64,
        "snapshot_canonicalization_version": SNAPSHOT_CANONICALIZATION_VERSION,
        "cohort_name": "synthetic-reviewed-sidecar-fixture",
        "cohort_query_version": COHORT_QUERY_VERSION,
        "cohort_cutoff_exclusive": None,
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
        "rehab_properties": properties,
        "rehab_calculations": [],
        "rehab_calculation_items": [
            {
                **_soft_delete_fields(),
                "uid": 700,
                "calculation_id": 600,
                "category_name": "Kitchen",
                "property_name": "Full Replacement",
                "property_display_name": "Full Replacement",
                "typical_cost": "10000.00",
                "quantity": "1",
                "notes": "Synthetic fixture item",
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
    draft = CanonicalRealBooksRehabExport.model_validate(payload)
    return draft.model_copy(
        update={"source_snapshot_sha256": compute_source_snapshot_sha256(draft)}
    )


def _write_catalog(path: Path, *, unit: str = "job") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=(
                "catalog_version",
                "effective_date",
                "scope_id",
                "category",
                "scope_name",
                "unit",
                "active",
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                "catalog_version": CATALOG_VERSION,
                "effective_date": "2026-07-28",
                "scope_id": "kitchen__full_replacement",
                "category": "Kitchen",
                "scope_name": "Full Replacement",
                "unit": unit,
                "active": "true",
            }
        )
    return path


def _candidate_queue(
    tmp_path: Path,
    *,
    review_updates: dict[str, str] | None = None,
    ambiguous: bool = False,
) -> tuple[CanonicalRealBooksRehabExport, Path, Path]:
    export = _export(ambiguous=ambiguous)
    catalog = _write_catalog(tmp_path / "catalog.csv")
    candidates = build_candidate_artifacts(
        export=export,
        catalog_path=catalog,
        source_transport_sha256="b" * 64,
    )
    rows = [dict(row) for row in candidates.item_review_rows]
    if review_updates:
        rows[0].update(review_updates)
    queue = tmp_path / "review-queue.csv"
    queue.write_text(render_csv(rows, ITEM_REVIEW_COLUMNS), encoding="utf-8")
    return export, catalog, queue


def _approved_updates(**overrides: str) -> dict[str, str]:
    values = {
        "review_decision": "approve",
        "reviewed_scope_id": "kitchen__full_replacement",
        "reviewed_rehab_category_uid": "400",
        "reviewed_rehab_property_uid": "500",
        "reviewed_unit": "job",
        "review_mapping_method": "authorized_item_uid_scope_review",
        "reviewed_by": "Fixture authorized reviewer",
        "reviewed_at": "2026-08-19T09:30:00-04:00",
        "review_notes": "Verified against the canonical export and active catalog.",
    }
    values.update(overrides)
    return values


def _write_compiled(
    tmp_path: Path,
    *,
    export: CanonicalRealBooksRehabExport,
    catalog: Path,
    queue: Path,
):
    artifacts = compile_reviewed_mapping_artifacts(
        export=export,
        review_queue_path=queue,
        catalog_path=catalog,
    )
    sidecar = tmp_path / "reviewed-sidecar.csv"
    crosswalk = tmp_path / "reviewed-crosswalk.csv"
    summary = tmp_path / "review-summary.json"
    write_reviewed_mapping_artifacts(
        artifacts,
        sidecar_output=sidecar,
        crosswalk_output=crosswalk,
        summary_output=summary,
    )
    return artifacts, sidecar, crosswalk, summary


def test_blank_queue_emits_pending_sidecar_and_no_approvals(tmp_path: Path) -> None:
    export, catalog, queue = _candidate_queue(tmp_path)

    artifacts = compile_reviewed_mapping_artifacts(
        export=export,
        review_queue_path=queue,
        catalog_path=catalog,
    )

    assert len(artifacts.sidecar_rows) == 1
    assert artifacts.sidecar_rows[0]["review_decision"] == "pending_review"
    assert artifacts.crosswalk_rows == ()
    assert artifacts.summary["approval_status"] == "no_reviewed_approvals"
    assert artifacts.summary["review_decision_counts"] == {
        "approve": 0,
        "reject": 0,
        "unmatched": 0,
        "pending_review": 1,
    }
    assert "10000" not in artifacts.summary_json


def test_approved_review_compiles_exact_lineage_and_preserves_source(
    tmp_path: Path,
) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path, review_updates=_approved_updates()
    )
    before = export.model_dump(mode="json")

    artifacts = compile_reviewed_mapping_artifacts(
        export=export,
        review_queue_path=queue,
        catalog_path=catalog,
    )

    assert export.model_dump(mode="json") == before
    assert len(artifacts.sidecar_rows) == 1
    sidecar = artifacts.sidecar_rows[0]
    assert sidecar["review_decision"] == "approve"
    assert sidecar["source_snapshot_sha256"] == export.source_snapshot_sha256
    assert sidecar["reviewed_at"] == "2026-08-19T13:30:00Z"
    assert sidecar["governed_scope_id"] == "kitchen__full_replacement"
    assert sidecar["rehab_category_uid"] == "400"
    assert sidecar["rehab_property_uid"] == "500"
    crosswalk = artifacts.crosswalk_rows[0]
    assert crosswalk["mapping_status"] == "approved"
    assert crosswalk["mapping_confidence"] == "1"
    assert crosswalk["source_hash"] == sidecar["taxonomy_snapshot_sha256"]
    assert crosswalk["effective_from"] == "2026-08-16"
    assert artifacts.summary["financial_semantics"] == {
        "historical_typical_cost": "system_allowance_only",
        "quantity_policy": "preserve_source_value_never_invent",
    }


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        (
            _approved_updates(review_mapping_method="normalized_name_only"),
            "name-only",
        ),
        (
            _approved_updates(
                review_mapping_method="  AuToMaTiOn:uid_matcher  "
            ),
            "automation",
        ),
        (
            _approved_updates(reviewed_by="  AuToMaTiOn:review_worker  "),
            "automation",
        ),
        (_approved_updates(reviewed_by=""), "blank reviewed_by"),
        (_approved_updates(reviewed_at="2026-08-19T13:30:00"), "timezone-aware"),
        (_approved_updates(reviewed_rehab_property_uid="999"), "unknown production UID"),
        (_approved_updates(reviewed_unit="sqft"), "exactly match"),
    ],
)
def test_approval_fails_closed_on_incomplete_or_conflicting_review(
    tmp_path: Path,
    updates: dict[str, str],
    message: str,
) -> None:
    export, catalog, queue = _candidate_queue(tmp_path, review_updates=updates)

    with pytest.raises(ReviewedSidecarError, match=message):
        compile_reviewed_mapping_artifacts(
            export=export,
            review_queue_path=queue,
            catalog_path=catalog,
        )


def test_nonapproval_requires_rationale_and_cannot_carry_target(tmp_path: Path) -> None:
    base = {
        "review_decision": "reject",
        "review_mapping_method": "authorized_semantic_review",
        "reviewed_by": "Fixture authorized reviewer",
        "reviewed_at": "2026-08-19T13:30:00Z",
        "review_notes": "",
    }
    export, catalog, queue = _candidate_queue(tmp_path, review_updates=base)
    with pytest.raises(ReviewedSidecarError, match="review_notes"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )

    export, catalog, queue = _candidate_queue(
        tmp_path / "second",
        review_updates={
            **base,
            "review_notes": "Confirmed test record.",
            "reviewed_scope_id": "kitchen__full_replacement",
        },
    )
    with pytest.raises(ReviewedSidecarError, match="cannot carry a reviewed target"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )


@pytest.mark.parametrize("decision", ["reject", "unmatched"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("review_mapping_method", "  AuToMaTiOn:semantic_classifier  "),
        ("reviewed_by", "  AuToMaTiOn:review_worker  "),
    ],
)
def test_automation_identity_cannot_supply_explicit_nonapproval(
    tmp_path: Path,
    decision: str,
    field: str,
    value: str,
) -> None:
    updates = {
        "review_decision": decision,
        "review_mapping_method": "authorized_semantic_review",
        "reviewed_by": "Fixture authorized reviewer",
        "reviewed_at": "2026-08-19T13:30:00Z",
        "review_notes": "Human-reviewed nonapproval rationale.",
        field: value,
    }
    export, catalog, queue = _candidate_queue(tmp_path, review_updates=updates)

    with pytest.raises(ReviewedSidecarError, match="automation"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )


@pytest.mark.parametrize("field", ["mapping_method", "reviewed_by"])
def test_loaded_sidecar_rejects_automation_identity(
    tmp_path: Path,
    field: str,
) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path, review_updates=_approved_updates()
    )
    artifacts = compile_reviewed_mapping_artifacts(
        export=export, review_queue_path=queue, catalog_path=catalog
    )
    rows = [dict(row) for row in artifacts.sidecar_rows]
    rows[0][field] = "  AuToMaTiOn:tampered_reviewer  "
    sidecar = tmp_path / "automation-sidecar.csv"
    sidecar.write_text(render_csv(rows, SIDECAR_COLUMNS), encoding="utf-8")

    with pytest.raises(ReviewedSidecarError, match="invalid reviewed sidecar row"):
        load_reviewed_item_sidecar(sidecar)


def test_partial_and_duplicate_decisions_fail_closed(tmp_path: Path) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path / "partial", review_updates={"reviewed_by": "Partial reviewer"}
    )
    with pytest.raises(ReviewedSidecarError, match="partial review evidence"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )

    export, catalog, queue = _candidate_queue(
        tmp_path / "duplicate",
        review_updates=_approved_updates(),
        ambiguous=True,
    )
    rows = list(csv.DictReader(io.StringIO(queue.read_text(encoding="utf-8"))))
    rows[1].update(
        _approved_updates(reviewed_rehab_property_uid="501")
    )
    queue.write_text(render_csv(rows, ITEM_REVIEW_COLUMNS), encoding="utf-8")
    with pytest.raises(ReviewedSidecarError, match="more than one explicit"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )


def test_candidate_fields_are_immutable_review_inputs(tmp_path: Path) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path, review_updates=_approved_updates()
    )
    rows = list(csv.DictReader(io.StringIO(queue.read_text(encoding="utf-8"))))
    rows[0]["candidate_rehab_property_name"] = "Reviewer-edited candidate"
    queue.write_text(render_csv(rows, ITEM_REVIEW_COLUMNS), encoding="utf-8")

    with pytest.raises(ReviewedSidecarError, match="deterministic discovery"):
        compile_reviewed_mapping_artifacts(
            export=export, review_queue_path=queue, catalog_path=catalog
        )


def test_overlay_is_in_memory_and_requires_exact_sidecar_crosswalk_lineage(
    tmp_path: Path,
) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path, review_updates=_approved_updates()
    )
    artifacts, sidecar_path, crosswalk_path, _ = _write_compiled(
        tmp_path, export=export, catalog=catalog, queue=queue
    )
    sidecar = load_reviewed_item_sidecar(sidecar_path)
    crosswalk = load_scope_property_crosswalk(crosswalk_path)
    assert sidecar[0].review_decision is SidecarDecision.approve

    overlaid = overlay_reviewed_item_sidecar(
        export=export,
        sidecar_rows=sidecar,
        crosswalk=crosswalk,
        catalog_path=catalog,
    )

    assert export.source_identities[0].governed_scope_id is None
    assert overlaid.source_identities[0].governed_scope_id == "kitchen__full_replacement"
    assert overlaid.source_snapshot_sha256 == export.source_snapshot_sha256
    assert overlaid.rehab_calculation_items[0].typical_cost == 10000
    assert overlaid.rehab_calculation_items[0].quantity == 1

    tampered = sidecar[0].model_copy(update={"catalog_sha256": "0" * 64})
    with pytest.raises(ReviewedSidecarError, match="lineage does not match"):
        overlay_reviewed_item_sidecar(
            export=export,
            sidecar_rows=[tampered],
            crosswalk=crosswalk,
            catalog_path=catalog,
        )
    assert artifacts.summary["approved_scope_count"] == 1


def test_writer_is_deterministic_owner_only_and_refuses_overwrite(tmp_path: Path) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path / "inputs", review_updates=_approved_updates()
    )
    first = compile_reviewed_mapping_artifacts(
        export=export, review_queue_path=queue, catalog_path=catalog
    )
    second = compile_reviewed_mapping_artifacts(
        export=export, review_queue_path=queue, catalog_path=catalog
    )
    assert first.sidecar_csv == second.sidecar_csv
    assert first.crosswalk_csv == second.crosswalk_csv
    assert first.summary_json == second.summary_json

    output_dir = tmp_path / "outputs"
    sidecar = output_dir / "sidecar.csv"
    crosswalk = output_dir / "crosswalk.csv"
    summary = output_dir / "summary.json"
    write_reviewed_mapping_artifacts(
        first,
        sidecar_output=sidecar,
        crosswalk_output=crosswalk,
        summary_output=summary,
    )
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in (sidecar, crosswalk, summary))
    with pytest.raises(ReviewedSidecarError, match="refusing to overwrite"):
        write_reviewed_mapping_artifacts(
            first,
            sidecar_output=sidecar,
            crosswalk_output=crosswalk,
            summary_output=summary,
        )


def test_cli_writes_only_private_outputs_and_prints_aggregate_counts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = tmp_path / "repo"
    source_dir = repository / "data/private/realbooks"
    source_dir.mkdir(parents=True)
    export, catalog_source, queue_source = _candidate_queue(
        tmp_path / "fixtures", review_updates=_approved_updates()
    )
    catalog = _write_catalog(
        repository / "data/reference/faster_freedom_scope_catalog.csv"
    )
    source = source_dir / "export.json"
    source.write_text(
        json.dumps(export.model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    queue = source_dir / "filled-review.csv"
    queue.write_text(queue_source.read_text(encoding="utf-8"), encoding="utf-8")
    sidecar = source_dir / "reviewed-sidecar.csv"
    crosswalk = repository / "data/processed/realbooks/reviewed-crosswalk.csv"
    summary = repository / "data/processed/realbooks/review-summary.json"

    result = COMPILER_CLI.main(
        [
            "--input",
            str(source),
            "--review-queue",
            str(queue),
            "--catalog",
            str(catalog),
            "--item-sidecar-output",
            str(sidecar),
            "--crosswalk-output",
            str(crosswalk),
            "--summary-output",
            str(summary),
            "--expected-input-sha256",
            sha256_file(source),
        ],
        repository_root=repository,
    )

    assert result == 0
    stdout = capsys.readouterr().out
    assert "items=1, approved=1, rejected=0, unmatched=0, pending=0" in stdout
    assert "Kitchen" not in stdout
    assert "rehab-items:700" not in stdout
    assert validate_review_output_path(
        sidecar, repository_root=repository, required_suffix=".csv"
    ) == sidecar.resolve()
    assert json.loads(summary.read_text(encoding="utf-8"))["approved_scope_count"] == 1
    assert catalog_source.is_file()


def test_reconciliation_cli_overlays_sidecar_without_rewriting_export(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    export, catalog, queue = _candidate_queue(
        tmp_path / "inputs", review_updates=_approved_updates()
    )
    _, sidecar, crosswalk, _ = _write_compiled(
        tmp_path / "compiled", export=export, catalog=catalog, queue=queue
    )
    source = tmp_path / "authorized-export.json"
    source.write_text(
        json.dumps(export.model_dump(mode="json"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    source_hash = sha256_file(source)
    output = tmp_path / "reconciliation.json"

    result = RECONCILE_CLI.main(
        [
            "--input",
            str(source),
            "--crosswalk",
            str(crosswalk),
            "--reviewed-item-sidecar",
            str(sidecar),
            "--catalog",
            str(catalog),
            "--output",
            str(output),
            "--expected-input-sha256",
            source_hash,
        ]
    )

    assert result == 0
    assert sha256_file(source) == source_hash
    assert json.loads(capsys.readouterr().out) == {
        "admitted": 0,
        "quarantined": 0,
        "rejected": 1,
        "total": 1,
        "unmatched": 0,
    }
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["result"]["counts"]["admitted"] == 0
    assert payload["result"]["dispositions"][0]["reason_codes"] == [
        "missing_calculation_link"
    ]


def test_cli_rejects_public_output(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    with pytest.raises(ReviewedSidecarError, match="data/private or data/processed"):
        validate_review_output_path(
            repository / "public.csv",
            repository_root=repository,
            required_suffix=".csv",
        )

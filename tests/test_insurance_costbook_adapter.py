from __future__ import annotations

import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path
import zipfile

import pytest

from realbooks_cost_model.ingestion.insurance_costbook import (
    CANONICAL_COLUMNS,
    DEFAULT_CONTRACT_PATH,
    DEFAULT_PRIVATE_WORKBOOK_PATH,
    DEFAULT_UNIT_CROSSWALK_PATH,
    SOURCE_AUTHORITY,
    SOURCE_COLUMNS,
    SOURCE_ROLE,
    WorkbookIntegrityError,
    build_insurance_costbook_training,
    classify_adjustment_semantic,
    main,
    make_source_record_id,
    read_insurance_costbook_snapshot,
)


_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _fixture_rows(*, formula: bool = False) -> list[list[tuple[str, object]]]:
    formula_cell: object = ("formula", "10") if formula else "10"
    return [
        [
            ("s", 10), ("s", 11), ("s", 22), ("n", "10"), ("n", formula_cell),
            ("n", "0.125"), ("blank", None), ("s", 12), ("s", 13), ("s", 14),
        ],
        [
            ("s", 10), ("s", 11), ("s", 22), ("n", "10"), ("n", "10"),
            ("n", "0.125"), ("blank", None), ("s", 12), ("s", 13), ("s", 14),
        ],
        [
            ("s", 15), ("s", 16), ("n", "5"), ("n", "10"), ("n", "15"),
            ("n", "0.125"), ("blank", None), ("s", 17), ("s", 13), ("s", 14),
        ],
        [
            ("s", 15), ("s", 16), ("n", "7"), ("n", "10"), ("n", "17"),
            ("n", "0.125"), ("blank", None), ("s", 17), ("s", 13), ("s", 14),
        ],
        [
            ("s", 18), ("s", 11), ("n", "1"), ("blank", None), ("n", "0.99"),
            ("blank", None), ("blank", None), ("s", 19), ("blank", None), ("blank", None),
        ],
        [
            ("s", 22), ("s", 20), ("blank", None), ("blank", None), ("n", "51.2"),
            ("blank", None), ("n", "51.2"), ("s", 21), ("blank", None), ("blank", None),
        ],
    ]


def _write_ooxml_fixture(
    path: Path,
    *,
    formula: bool = False,
    first_header: str = "Category",
) -> dict[str, object]:
    shared = [
        first_header,
        *SOURCE_COLUMNS[1:],
        "Fixture item A",
        " (replace, standard grade)",
        "ea",
        "5D: [80.00] - (Drywall Installer)",
        "5D",
        "Fixture item B",
        " (repair, premium wood)",
        "sf",
        "Bad unit item",
        "ZZ",
        " (typical)",
        "day",
        "",
    ]
    assert len(shared) == 23 and shared[22] == ""
    shared_xml = "".join(f"<si><t>{value}</t></si>" for value in shared)

    header_cells = "".join(
        f'<c r="{_column_name(index)}1" t="s"><v>{index}</v></c>'
        for index in range(10)
    )
    row_xml = [f'<row r="1">{header_cells}</row>']
    for row_number, row in enumerate(_fixture_rows(formula=formula), start=2):
        cells: list[str] = []
        for index, (kind, value) in enumerate(row):
            reference = f"{_column_name(index)}{row_number}"
            if kind == "blank":
                continue
            if kind == "s":
                cells.append(f'<c r="{reference}" t="s"><v>{value}</v></c>')
            elif isinstance(value, tuple) and value[0] == "formula":
                cells.append(
                    f'<c r="{reference}"><f>5+5</f><v>{value[1]}</v></c>'
                )
            else:
                cells.append(f'<c r="{reference}"><v>{value}</v></c>')
        row_xml.append(f'<row r="{row_number}">{"".join(cells)}</row>')

    workbook_xml = (
        f'<workbook xmlns="{_NS}" xmlns:r="{_REL_NS}">'
        '<sheets><sheet name="Costbook Export" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    relationships_xml = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    worksheet_xml = (
        f'<worksheet xmlns="{_NS}"><dimension ref="A1:J7"/><sheetData>'
        f'{"".join(row_xml)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", relationships_xml)
        archive.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{_NS}" count="23" uniqueCount="23">{shared_xml}</sst>',
        )
        archive.writestr("xl/worksheets/sheet1.xml", worksheet_xml)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "manifest_version": "insurance-costbook-manifest.v1",
        "snapshot_id": "insurance_2026_q2",
        "source_authority": "RealBooks_Aaron",
        "source_role": "authoritative_costbook_training_truth",
        "reporting_source_role": "authoritative_reporting_costbook",
        "source_type": "authoritative_costbook",
        "training_truth_kind": "unit_costbook",
        "training_truth_eligible_after_row_gates": True,
        "reporting_eligible_after_row_gates": True,
        "internal_costbook_validation_eligible_after_row_gates": True,
        "effective_period": "2026-Q2",
        "costbook_version": "insurance-2026-q2.v1",
        "currency": "USD",
        "geography_precision": "unknown",
        "expected_artifact": {
            "file_name": path.name,
            "file_size_bytes": path.stat().st_size,
            "sha256": digest,
        },
        "workbook": {
            "sheet_names": ["Costbook Export"],
            "target_sheet": "Costbook Export",
            "header_row": 1,
            "expected_data_rows": 6,
            "expected_dimension": "A1:J7",
            "expected_headers": list(SOURCE_COLUMNS),
            "formula_cell_count": 0,
            "shared_empty_string_indexes": [22],
            "shared_empty_cell_count": 3,
            "shared_empty_cells_by_column": {"A": 1, "C": 2},
        },
        "unit_crosswalk": {
            "path": str(DEFAULT_UNIT_CROSSWALK_PATH),
            "version": "insurance-unit-crosswalk.v1",
        },
        "output_contract": {
            "path": str(DEFAULT_CONTRACT_PATH),
            "version": "insurance-costbook-training-table.v1",
        },
    }


def _write_manifest(path: Path, manifest: dict[str, object]) -> None:
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _column_name(index: int) -> str:
    return chr(ord("A") + index)


def test_ooxml_loader_resolves_shared_empty_index_22(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)

    snapshot = read_insurance_costbook_snapshot(workbook, manifest=manifest)

    assert len(snapshot.rows) == 6
    assert snapshot.shared_empty_string_indexes == (22,)
    assert snapshot.shared_empty_cell_count == 3
    assert snapshot.rows[0]["Material cost per unit"] == ""
    assert snapshot.rows[-1]["Category"] == ""
    assert snapshot.rows[0]["Material cost per unit"] != 22


def test_hash_schema_and_formula_gates_are_hard_failures(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)
    wrong_hash = json.loads(json.dumps(manifest))
    wrong_hash["expected_artifact"]["sha256"] = "0" * 64
    with pytest.raises(WorkbookIntegrityError, match="SHA-256 mismatch"):
        read_insurance_costbook_snapshot(workbook, manifest=wrong_hash)

    changed_schema = tmp_path / "changed-schema.xlsx"
    schema_manifest = _write_ooxml_fixture(changed_schema, first_header="Changed")
    with pytest.raises(WorkbookIntegrityError, match="schema changed"):
        read_insurance_costbook_snapshot(changed_schema, manifest=schema_manifest)

    formula_workbook = tmp_path / "formula.xlsx"
    formula_manifest = _write_ooxml_fixture(formula_workbook, formula=True)
    with pytest.raises(WorkbookIntegrityError, match="formula gate"):
        read_insurance_costbook_snapshot(formula_workbook, manifest=formula_manifest)


def test_adjustment_semantics_are_explicit_and_target_safe() -> None:
    assert (
        classify_adjustment_semantic(
            work_action="deduction_or_credit", has_any_component=True
        )
        == "deduction_or_credit"
    )
    assert (
        classify_adjustment_semantic(
            work_action="minimum_charge", has_any_component=True
        )
        == "minimum_charge"
    )
    assert (
        classify_adjustment_semantic(
            work_action="unspecified", has_any_component=False
        )
        == "lump_sum_soft_cost"
    )
    assert (
        classify_adjustment_semantic(
            work_action="replacement", has_any_component=True
        )
        == "none"
    )


def test_adapter_applies_decimal_duplicate_and_row_gates(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path, manifest)

    result = build_insurance_costbook_training(
        workbook,
        manifest_path=manifest_path,
        unit_crosswalk_path=DEFAULT_UNIT_CROSSWALK_PATH,
        contract_path=DEFAULT_CONTRACT_PATH,
        write_outputs=False,
    )
    rows = result.all_rows.set_index("source_excel_row")

    assert tuple(result.all_rows.columns) == CANONICAL_COLUMNS
    requested_columns = {
        "source_file_sha256",
        "authority",
        "reporting_source_role",
        "category_raw",
        "description_raw",
        "scope_id",
        "raw_unit",
        "normalized_unit",
        "embedded_hourly_rate",
        "adjustment_semantic",
        "component_reconciliation_difference",
        "labor_reproduction_relative_error",
        "duplicate_group_id",
        "identity_conflict_group_id",
        "taxonomy_mapping_status",
        "taxonomy_mapping_confidence",
        "training_eligible",
        "reporting_eligible",
        "eligible_for_internal_costbook_validation",
        "currency",
        "costbook_version",
    }
    assert requested_columns.issubset(result.all_rows.columns)
    assert len(result.all_rows) == 6
    assert result.summary["source_rows_preserved"]
    assert rows.loc[2, "source_authority"] == SOURCE_AUTHORITY
    assert rows.loc[2, "source_role"] == SOURCE_ROLE
    assert rows.loc[2, "reporting_source_role"] == "authoritative_reporting_costbook"
    assert rows.loc[2, "component_reconciliation_delta"] == 0
    assert rows.loc[6, "component_reconciliation_delta"] == Decimal("-0.01")
    assert rows.loc[6, "component_reconciles_within_one_cent"]
    assert rows.loc[2, "source_record_id"] == make_source_record_id(
        manifest["expected_artifact"]["sha256"], "Costbook Export", 2
    )

    assert rows.loc[2, "duplicate_status"] == "exact_duplicate_representative"
    assert rows.loc[3, "duplicate_status"] == "exact_duplicate_redundant"
    assert not rows.loc[3, "eligible_for_training_truth"]
    assert rows.loc[3, "training_mass"] == 0
    assert rows.loc[4, "duplicate_status"] == "conflicting_natural_key"
    assert rows.loc[5, "duplicate_status"] == "conflicting_natural_key"
    assert not rows.loc[[4, 5], "eligible_for_training_truth"].any()
    assert rows.loc[4, "duplicate_family_id"] == rows.loc[5, "duplicate_family_id"]
    assert rows.loc[2, "duplicate_group_id"] != ""
    assert rows.loc[6, "duplicate_group_id"] == ""

    assert rows.loc[4, "work_action"] == "repair"
    assert rows.loc[4, "finish_tier"] == "premium"
    assert rows.loc[4, "material_class"] == "wood"
    assert rows.loc[4, "reporting_category"] == rows.loc[4, "controlled_category"]
    assert rows.loc[4, "scope_id"] == rows.loc[4, "reporting_category"]
    assert rows.loc[4, "taxonomy_mapping_status"] == "approved_controlled_taxonomy_mapping"
    assert rows.loc[6, "scope_id"] == ""
    assert rows.loc[6, "taxonomy_mapping_status"] == "manual_review_required"
    assert "taxonomy_mapping_requires_review" in rows.loc[6, "reason_codes"]
    assert rows.loc[4, "identity_conflict_group_id"] == rows.loc[4, "duplicate_group_id"]
    assert "unit_not_in_crosswalk" in rows.loc[6, "reason_codes"]
    assert "missing_category" in rows.loc[7, "reason_codes"]
    assert not result.all_rows["eligible_for_geographic_evidence"].any()
    assert (
        result.all_rows["eligible_for_internal_costbook_validation"]
        == result.all_rows["training_eligible"]
    ).all()
    assert not result.all_rows[
        [
            "is_observed_transaction",
            "is_observed_bid",
            "is_observed_invoice",
            "is_observed_final_paid",
        ]
    ].any(axis=None)


def test_outputs_are_byte_deterministic_and_partition_every_row(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path, manifest)
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"

    first = build_insurance_costbook_training(
        workbook,
        output_dir=first_dir,
        manifest_path=manifest_path,
        unit_crosswalk_path=DEFAULT_UNIT_CROSSWALK_PATH,
        contract_path=DEFAULT_CONTRACT_PATH,
    )
    second = build_insurance_costbook_training(
        workbook,
        output_dir=second_dir,
        manifest_path=manifest_path,
        unit_crosswalk_path=DEFAULT_UNIT_CROSSWALK_PATH,
        contract_path=DEFAULT_CONTRACT_PATH,
    )

    assert len(first.training_rows) + len(first.quarantine_rows) == len(first.all_rows)
    for key in ("all_rows", "training", "quarantine", "manifest"):
        assert first.output_paths is not None and second.output_paths is not None
        assert first.output_paths[key].read_bytes() == second.output_paths[key].read_bytes()


def test_expected_numeric_audit_fails_closed(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)
    manifest["expected_audit"] = {"componentized_rows": 999}
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path, manifest)

    with pytest.raises(WorkbookIntegrityError, match="numeric/audit facts changed"):
        build_insurance_costbook_training(
            workbook,
            manifest_path=manifest_path,
            unit_crosswalk_path=DEFAULT_UNIT_CROSSWALK_PATH,
            contract_path=DEFAULT_CONTRACT_PATH,
            write_outputs=False,
        )


def test_expected_derived_artifact_hash_fails_closed(tmp_path: Path) -> None:
    workbook = tmp_path / "fixture.xlsx"
    manifest = _write_ooxml_fixture(workbook)
    manifest["validated_derived_artifacts"] = {
        "pipeline_version": "insurance-costbook-adapter.v1",
        "all_rows": {"file_name": "wrong.csv", "row_count": 6, "sha256": "0" * 64},
        "training": {"file_name": "wrong.csv", "row_count": 0, "sha256": "0" * 64},
        "quarantine": {"file_name": "wrong.csv", "row_count": 0, "sha256": "0" * 64},
    }
    manifest_path = tmp_path / "manifest.json"
    _write_manifest(manifest_path, manifest)

    with pytest.raises(WorkbookIntegrityError, match="derived costbook artifacts changed"):
        build_insurance_costbook_training(
            workbook,
            output_dir=tmp_path / "output",
            manifest_path=manifest_path,
            unit_crosswalk_path=DEFAULT_UNIT_CROSSWALK_PATH,
            contract_path=DEFAULT_CONTRACT_PATH,
        )


def test_cli_fails_clearly_when_private_workbook_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "private-missing.xlsx"
    assert main(["--input", str(missing), "--output-dir", str(tmp_path / "out")]) == 2
    error = capsys.readouterr().err
    assert "not found" in error
    assert "private workbook is not stored in git" in error


REAL_WORKBOOK = Path(
    os.environ.get("INSURANCE_COSTBOOK_XLSX", str(DEFAULT_PRIVATE_WORKBOOK_PATH))
)


@pytest.mark.skipif(not REAL_WORKBOOK.exists(), reason="private Insurance workbook not supplied")
def test_approved_real_workbook_integrity_contract() -> None:
    result = build_insurance_costbook_training(REAL_WORKBOOK, write_outputs=False)

    assert result.summary["source_rows"] == 11649
    assert result.summary["training_rows"] == 3950
    assert result.summary["quarantine_rows"] == 7699
    assert result.summary["exact_duplicate_groups"] == 19
    assert result.summary["exact_duplicate_rows"] == 40
    assert result.summary["redundant_exact_rows"] == 21
    assert result.summary["conflicting_natural_key_groups"] == 80
    assert result.summary["conflicting_natural_key_rows"] == 193
    assert result.summary["formula_cell_count"] == 0
    assert result.summary["shared_empty_cell_count"] == 6627
    assert result.summary["componentized_rows"] == 11619
    assert result.summary["componentized_reconciled_within_one_cent_rows"] == 11619
    assert result.summary["component_blank_soft_cost_candidate_rows"] == 30
    assert result.summary["parseable_crew_rows"] == 10441
    assert result.summary["labor_reproduction_within_five_percent_rows"] == 10436
    assert result.summary["source_unit_count"] == 26
    assert result.summary["negative_material_value_rows"] == 5
    assert result.summary["negative_lump_sum_rows"] == 4
    assert (
        result.all_rows["adjustment_semantic"].value_counts().to_dict()
        == {
            "none": 11482,
            "minimum_charge": 131,
            "lump_sum_soft_cost": 30,
            "deduction_or_credit": 6,
        }
    )
    assert result.summary["reason_counts"]["unresolved_work_action"] == 3689
    assert result.summary["reason_counts"]["taxonomy_mapping_requires_review"] == 5171
    assert result.all_rows["source_artifact_sha256"].nunique() == 1
    assert (
        result.all_rows["source_artifact_sha256"].iloc[0]
        == "6076ef5ac258d1cea816d93fc9f90a4b23cb6f441b5a507a7d0a6c19bde0f08b"
    )

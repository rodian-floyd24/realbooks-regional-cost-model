import zipfile

import pandas as pd

from realbooks_cost_model.analysis.insurance_costbook_eda import (
    SOURCE_COLUMNS,
    build_duplicate_key_summary,
    build_exception_rows,
    classify_action_patterns,
    count_workbook_formula_cells,
    parse_crew_detail,
    prepare_costbook,
    snapshot_slug_from_path,
    validate_snapshot_slug,
)


def _sample_costbook() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Category": "Drywall patch",
                "Description": " (replace, standard grade)",
                "Material cost per unit": 10.0,
                "Labor cost per unit": 20.0,
                "Lump sum cost": 30.0,
                "Manhours per unit": 0.25,
                "Equipment cost per unit": None,
                "Unit of measure": "sf",
                "Crew code and detail": "5D: [80.00] - (Drywall Installer)",
                "Crew Code": "5D",
            },
            {
                "Category": "Permit",
                "Description": " (minimum charge)",
                "Material cost per unit": None,
                "Labor cost per unit": None,
                "Lump sum cost": 125.0,
                "Manhours per unit": None,
                "Equipment cost per unit": None,
                "Unit of measure": "ea",
                "Crew code and detail": None,
                "Crew Code": None,
            },
            {
                "Category": "Drywall patch",
                "Description": " (replace, standard grade)",
                "Material cost per unit": 15.0,
                "Labor cost per unit": 20.0,
                "Lump sum cost": 35.0,
                "Manhours per unit": 0.25,
                "Equipment cost per unit": None,
                "Unit of measure": "sf",
                "Crew code and detail": "5D: [80.00] - (Drywall Installer)",
                "Crew Code": "5D",
            },
            {
                "Category": "Allowance deduction",
                "Description": " (deduct)",
                "Material cost per unit": -8.62,
                "Labor cost per unit": None,
                "Lump sum cost": -8.62,
                "Manhours per unit": None,
                "Equipment cost per unit": None,
                "Unit of measure": "ea",
                "Crew code and detail": None,
                "Crew Code": None,
            },
        ],
        columns=SOURCE_COLUMNS,
    )


def test_prepare_costbook_reconciles_components_and_preserves_lump_only_rows():
    prepared = prepare_costbook(_sample_costbook())

    assert prepared.loc[0, "reconciles_within_one_cent"]
    assert not prepared.loc[1, "has_any_component"]
    assert prepared.loc[1, "lump_sum_cost"] == 125.0
    assert prepared.loc[3, "lump_sum_cost"] == -8.62
    assert prepared.loc[3, "action_pattern"] == "deduction_or_credit"


def test_crew_parser_and_rate_arithmetic_are_exact_for_sample():
    parsed = parse_crew_detail("5D: [80.00] - (Drywall Installer)")
    prepared = prepare_costbook(_sample_costbook())

    assert parsed == ("5D", 80.0, "Drywall Installer")
    assert prepared.loc[0, "crew_code_matches_detail"]
    assert prepared.loc[0, "crew_rate_relative_delta"] == 0.0


def test_candidate_natural_key_flags_conflicting_prices():
    prepared = prepare_costbook(_sample_costbook())
    duplicate_summary = build_duplicate_key_summary(prepared)

    assert len(duplicate_summary) == 1
    assert duplicate_summary.loc[0, "row_count"] == 2
    assert duplicate_summary.loc[0, "conflicting_values"]
    assert duplicate_summary.loc[0, "min_lump_sum"] == 30.0
    assert duplicate_summary.loc[0, "max_lump_sum"] == 35.0
    assert duplicate_summary.loc[0, "absolute_lump_spread"] == 5.0


def test_action_classifier_keeps_removal_and_reinstall_distinct():
    labels = classify_action_patterns(
        pd.Series(
            [
                "remove only",
                "remove then reinstall",
                "remove and replace",
                "minimum charge",
            ]
        )
    )

    assert labels.tolist() == [
        "removal_or_demolition",
        "remove_then_reinstall",
        "removal_plus_replacement",
        "minimum_charge",
    ]


def test_formula_counter_reads_xlsx_worksheet_xml(tmp_path):
    workbook = tmp_path / "formula_fixture.xlsx"
    with zipfile.ZipFile(workbook, "w") as archive:
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet><sheetData><c r="A1"><f>1+1</f><v>2</v></c></sheetData></worksheet>',
        )
        archive.writestr("xl/workbook.xml", "<workbook />")

    assert count_workbook_formula_cells(workbook) == 1


def test_exception_rows_include_core_audit_failures():
    source = _sample_costbook()
    source.loc[0, "Lump sum cost"] = 31.0
    source.loc[0, "Crew code and detail"] = "not parseable"
    source.loc[2, "Crew Code"] = "WRONG"

    exceptions = build_exception_rows(prepare_costbook(source)).set_index("source_excel_row")

    assert "component_delta_gt_one_cent" in exceptions.loc[2, "review_reasons"]
    assert "unparseable_crew_detail" in exceptions.loc[2, "review_reasons"]
    assert "crew_code_mismatch" in exceptions.loc[4, "review_reasons"]


def test_snapshot_slug_is_derived_and_validated():
    assert snapshot_slug_from_path("Insurance-2026-Q2.xlsx") == "insurance_2026_q2"
    assert validate_snapshot_slug("insurance_2026_q2") == "insurance_2026_q2"

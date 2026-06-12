from __future__ import annotations

import re
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest
from realbooks_cost_model.data.loaders import load_transactions_csv
from realbooks_cost_model.data.schemas import RehabCostObservation
from realbooks_cost_model.data.validators import normalize_state_abbreviation


TEMPLATE_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "templates"
    / "realbooks_historical_transaction_template.xlsx"
)
MAIN_SHEET = "historical_transactions"
EXPECTED_SHEETS = [MAIN_SHEET, "data_dictionary", "instructions"]
REQUIRED_COLUMNS = {
    "observation_id",
    "amount",
    "service_category",
    "state",
    "county",
    "zip_code",
    "transaction_date",
}
OPTIONAL_COLUMNS = {
    "sub_category",
    "project_id",
    "property_id",
    "vendor_id",
    "source_type",
    "cost_unit",
    "property_type",
    "metro_area",
    "city",
    "notes",
}
FORBIDDEN_COLUMNS = {
    "customer_name",
    "tenant_name",
    "bank_account",
    "account_number",
    "routing_number",
    "full_street_address",
    "street_address",
    "address",
    "phone",
    "phone_number",
    "email",
    "password",
    "login",
    "credential",
    "private_note",
}

XLSX_NS = {
    "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def test_historical_transaction_template_workbook_structure_and_columns():
    workbook = _read_workbook(TEMPLATE_PATH)

    assert TEMPLATE_PATH.exists()
    assert list(workbook["sheets"]) == EXPECTED_SHEETS
    assert all(not hidden for hidden in workbook["hidden"].values())

    rows = _read_sheet_rows(TEMPLATE_PATH, workbook["sheet_paths"][MAIN_SHEET])
    headers = rows[0]

    assert len(headers) == len(set(headers))
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", header) for header in headers)
    assert REQUIRED_COLUMNS.issubset(headers)
    assert OPTIONAL_COLUMNS.issubset(headers)
    assert not (set(headers) & FORBIDDEN_COLUMNS)
    assert _populated_data_rows(rows) == []


def test_historical_transaction_template_data_dictionary_and_instructions():
    workbook = _read_workbook(TEMPLATE_PATH)
    main_headers = set(_read_sheet_rows(TEMPLATE_PATH, workbook["sheet_paths"][MAIN_SHEET])[0])
    dictionary_rows = _read_sheet_rows(TEMPLATE_PATH, workbook["sheet_paths"]["data_dictionary"])
    dictionary_headers = dictionary_rows[0]

    assert dictionary_headers == [
        "column_name",
        "required",
        "expected_type",
        "description",
        "example_value",
        "validation_rule",
    ]
    assert {row[0] for row in dictionary_rows[1:]} == main_headers
    dictionary = {row[0]: row for row in dictionary_rows[1:]}
    assert dictionary["sub_category"][1] == "no"
    assert "strongly preferred" in dictionary["sub_category"][5].lower()

    instruction_text = "\n".join(
        row[0] for row in _read_sheet_rows(TEMPLATE_PATH, workbook["sheet_paths"]["instructions"]) if row
    ).lower()
    assert "historical rehab/repair transaction data" in instruction_text
    assert "external data is not required" in instruction_text
    assert "zip codes must be entered as text" in instruction_text
    assert "nonnegative numeric values" in instruction_text
    assert "two-letter u.s. abbreviation" in instruction_text
    assert "yyyy-mm-dd" in instruction_text
    assert "anonymized" in instruction_text
    assert "bank account" in instruction_text
    assert "full street addresses" in instruction_text
    assert "empty except for headers" in instruction_text
    assert "sub_category is optional but strongly preferred" in instruction_text


def test_historical_transaction_template_formats_zip_amount_date_and_freezes_header():
    workbook = _read_workbook(TEMPLATE_PATH)
    sheet_path = workbook["sheet_paths"][MAIN_SHEET]
    sheet_xml = _read_xml(TEMPLATE_PATH, sheet_path)
    styles = _read_styles(TEMPLATE_PATH)

    pane = sheet_xml.find("x:sheetViews/x:sheetView/x:pane", XLSX_NS)
    assert pane is not None
    assert pane.attrib["state"] == "frozen"
    assert pane.attrib["ySplit"] == "1"

    column_styles = _column_styles(sheet_xml)
    assert styles[int(column_styles["G"])] == "@"
    assert styles[int(column_styles["B"])] == "$#,##0.00"
    assert styles[int(column_styles["H"])] == "yyyy-mm-dd"


def test_template_loader_compatibility_handles_blank_optional_text_and_state_validation(tmp_path):
    sample_path = tmp_path / "historical_transactions.csv"
    sample_path.write_text(
        "\n".join(
            [
                "observation_id,amount,service_category,sub_category,state,county,zip_code,transaction_date,source_type,cost_unit,notes",
                "obs_1,100,flooring,,fl,Sarasota,03301,2026-01-15,live_transaction,total_project,",
            ]
        )
    )

    loaded = load_transactions_csv(
        sample_path,
        canonicalize_columns=True,
        blank_text_to_none=True,
    )

    assert loaded.loc[0, "zip_code"] == "03301"
    assert loaded.loc[0, "cost_value"] == 100
    assert loaded.loc[0, "sub_category"] is None
    assert loaded.loc[0, "notes"] is None
    assert normalize_state_abbreviation(loaded.loc[0, "state"]) == "FL"
    assert RehabCostObservation(**loaded.loc[0].to_dict()).cost_unit == "total_project"

    with pytest.raises(ValueError):
        bad_record = loaded.loc[0].to_dict()
        bad_record["state"] = "ZZ"
        normalize_state_abbreviation(bad_record["state"])


def _read_workbook(path: Path) -> dict[str, object]:
    workbook_xml = _read_xml(path, "xl/workbook.xml")
    rels_xml = _read_xml(path, "xl/_rels/workbook.xml.rels")
    rels = {
        rel.attrib["Id"]: _normalize_xlsx_target(rel.attrib["Target"])
        for rel in rels_xml.findall("rel:Relationship", XLSX_NS)
    }
    sheets = {}
    hidden = {}

    for sheet in workbook_xml.find("x:sheets", XLSX_NS):
        sheet_name = sheet.attrib["name"]
        sheets[sheet_name] = rels[sheet.attrib[f"{{{XLSX_NS['r']}}}id"]]
        hidden[sheet_name] = sheet.attrib.get("state") == "hidden"

    return {"sheets": sheets.keys(), "sheet_paths": sheets, "hidden": hidden}


def _read_sheet_rows(path: Path, sheet_path: str) -> list[list[object]]:
    sheet_xml = _read_xml(path, sheet_path)
    rows = []
    for row in sheet_xml.findall("x:sheetData/x:row", XLSX_NS):
        values = []
        for cell in row.findall("x:c", XLSX_NS):
            values.append(_cell_value(cell))
        rows.append(values)
    return rows


def _populated_data_rows(rows: list[list[object]]) -> list[list[object]]:
    return [
        row
        for row in rows[1:]
        if any(value is not None and value != "" for value in row)
    ]


def _read_styles(path: Path) -> dict[int, str]:
    styles_xml = _read_xml(path, "xl/styles.xml")
    number_formats = {
        element.attrib["numFmtId"]: element.attrib["formatCode"]
        for element in styles_xml.findall("x:numFmts/x:numFmt", XLSX_NS)
    }
    return {
        index: number_formats.get(xf.attrib.get("numFmtId"), xf.attrib.get("numFmtId", ""))
        for index, xf in enumerate(styles_xml.findall("x:cellXfs/x:xf", XLSX_NS))
    }


def _read_xml(path: Path, member: str) -> ET.Element:
    with zipfile.ZipFile(path) as archive:
        return ET.fromstring(archive.read(member))


def _normalize_xlsx_target(target: str) -> str:
    normalized = target.lstrip("/")
    if normalized.startswith("xl/"):
        return normalized
    return f"xl/{normalized}"


def _cells_by_reference(sheet_xml: ET.Element) -> dict[str, ET.Element]:
    return {
        cell.attrib["r"]: cell
        for row in sheet_xml.findall("x:sheetData/x:row", XLSX_NS)
        for cell in row.findall("x:c", XLSX_NS)
    }


def _column_styles(sheet_xml: ET.Element) -> dict[str, str]:
    styles = {}
    for column in sheet_xml.findall("x:cols/x:col", XLSX_NS):
        style = column.attrib.get("style")
        if style is None:
            continue
        for index in range(int(column.attrib["min"]), int(column.attrib["max"]) + 1):
            styles[_column_name(index)] = style
    return styles


def _column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _cell_value(cell: ET.Element) -> object:
    value = cell.find("x:v", XLSX_NS)
    if value is None:
        return None
    if cell.attrib.get("t") == "str":
        return value.text
    text = value.text or ""
    if "." in text:
        return float(text)
    return int(text)


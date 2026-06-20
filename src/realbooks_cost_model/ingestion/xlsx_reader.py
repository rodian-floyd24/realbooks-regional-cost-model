"""Minimal, dependency-light xlsx sheet reader (stdlib only).

Reads a single named worksheet from an .xlsx as a list of row-dicts, without
loading sibling sheets. This matters here: ``cost_to_renovate_by_zip.xlsx`` has
a ~50 MB "All Data" sheet we never need (it is reconstructable from two small
lookup sheets), and openpyxl's streaming load was observed to stall on this
machine. Reading only the target sheet's XML via ``zipfile`` + ``ElementTree``
is fast and avoids materializing All Data.

Pure stdlib — no new dependency. Handles shared strings, inline strings, and
numeric cells (stored as text in the XML). Not a general xlsx engine: it
assumes a simple header-row + data-rows layout, which the cost guides use.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Iterator
from xml.etree import ElementTree as ET

_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
_WB_REL_NS = {"r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def list_sheets(path: str | Path) -> list[str]:
    """Return worksheet names in workbook order."""
    with zipfile.ZipFile(path) as zf:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        return [s.attrib["name"] for s in wb.findall("x:sheets/x:sheet", _NS)]


def _sheet_target(zf: zipfile.ZipFile, sheet_name: str) -> str:
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_by_id = {r.attrib["Id"]: r.attrib["Target"] for r in rels.findall("r:Relationship", _REL_NS)}
    for sheet in wb.findall("x:sheets/x:sheet", _NS):
        if sheet.attrib["name"] == sheet_name:
            rid = sheet.attrib[f"{{{_WB_REL_NS['r']}}}id"]
            target = rel_by_id[rid]
            return target if target.startswith("xl/") else f"xl/{target}"
    raise KeyError(f"Sheet {sheet_name!r} not found in {list_sheets_zip(zf)!r}")


def list_sheets_zip(zf: zipfile.ZipFile) -> list[str]:
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    return [s.attrib["name"] for s in wb.findall("x:sheets/x:sheet", _NS)]


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        raw = zf.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(raw)
    strings: list[str] = []
    for si in root.findall("x:si", _NS):
        # concatenate all text runs within the shared-string item
        strings.append("".join(t.text or "" for t in si.iter(f"{{{_NS['x']}}}t")))
    return strings


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def iter_rows(path: str | Path, sheet_name: str) -> Iterator[list[object]]:
    """Yield each row of a sheet as a list of cell values (None for blanks)."""
    with zipfile.ZipFile(path) as zf:
        shared = _shared_strings(zf)
        target = _sheet_target(zf, sheet_name)
        data = zf.read(target)
    root = ET.fromstring(data)
    sheet_data = root.find("x:sheetData", _NS)
    if sheet_data is None:
        return
    for row in sheet_data.findall("x:row", _NS):
        cells: dict[int, object] = {}
        max_col = -1
        for c in row.findall("x:c", _NS):
            ref = c.attrib.get("r", "")
            col = _col_index(ref) if ref else (max_col + 1)
            max_col = max(max_col, col)
            cell_type = c.attrib.get("t")
            v = c.find("x:v", _NS)
            if cell_type == "s":  # shared string
                value: object = shared[int(v.text)] if v is not None and v.text else None
            elif cell_type == "inlineStr":
                is_node = c.find("x:is", _NS)
                value = "".join(t.text or "" for t in is_node.iter(f"{{{_NS['x']}}}t")) if is_node is not None else None
            elif v is not None and v.text is not None:
                value = _coerce_number(v.text)
            else:
                value = None
            cells[col] = value
        yield [cells.get(i) for i in range(max_col + 1)]


def read_sheet_dicts(
    path: str | Path,
    sheet_name: str,
    *,
    header_row_index: int = 0,
) -> list[dict[str, object]]:
    """Read a sheet as row-dicts keyed by the header row.

    ``header_row_index`` is the 0-based index of the header row among the
    non-empty rows actually emitted (cost guides put a title banner at row 0
    and the header at row 1 → pass header_row_index=1).
    """
    rows = list(iter_rows(path, sheet_name))
    if len(rows) <= header_row_index:
        return []
    header = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(rows[header_row_index])]
    out: list[dict[str, object]] = []
    for raw in rows[header_row_index + 1:]:
        if all(cell is None or str(cell).strip() == "" for cell in raw):
            continue
        record = {header[i]: (raw[i] if i < len(raw) else None) for i in range(len(header))}
        out.append(record)
    return out


def _coerce_number(text: str) -> object:
    try:
        if "." in text or "e" in text.lower():
            return float(text)
        return int(text)
    except ValueError:
        return text

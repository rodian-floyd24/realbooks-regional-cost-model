"""Inventory the private BRRRS seed-pricing workbook (read-only).

Produces a markdown inventory report under the gitignored ``reports/`` folder:
sheet names and visibility, dimensions, header-like rows, formula counts,
numeric/price cell counts, and per-sheet samples with cell references. The raw
workbook is never modified and no raw price tables are committed — the report
lands in a gitignored location.

Usage:
    PYTHONPATH=src python scripts/inspect_seed_workbook.py \
        [--workbook "data/raw/BRRRS Calculator (1).xlsx"] \
        [--output reports/seed_workbook_inventory.md] \
        [--max-rows 200]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:  # pragma: no cover - environment guard
    print("openpyxl is required: pip install openpyxl", file=sys.stderr)
    raise SystemExit(1)

DEFAULT_WORKBOOK = "data/raw/BRRRS Calculator (1).xlsx"
DEFAULT_OUTPUT = "reports/seed_workbook_inventory.md"


def inventory_sheet(ws, wsv, max_rows: int) -> list[str]:
    lines: list[str] = []
    lines.append(f"## Sheet `{ws.title}`")
    lines.append("")
    lines.append(
        f"- state: `{ws.sheet_state}`, dimensions: `{ws.dimensions}`, "
        f"max_row: {ws.max_row}, max_col: {ws.max_column}"
    )

    formula_cells = 0
    numeric_cells = 0
    text_cells = 0
    samples: list[str] = []

    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_rows)):
        for cell in row:
            value = cell.value
            if value is None:
                continue
            if isinstance(value, str) and value.startswith("="):
                formula_cells += 1
                cached = wsv[cell.coordinate].value
                samples.append(
                    f"  - `{cell.coordinate}` formula `{value}` (cached value: {cached!r})"
                )
            elif isinstance(value, (int, float)):
                numeric_cells += 1
            else:
                text_cells += 1

    lines.append(
        f"- non-empty cells in first {max_rows} rows: "
        f"{text_cells} text, {numeric_cells} numeric, {formula_cells} formulas"
    )

    if samples:
        lines.append("- formula cells (source -> cached value):")
        lines.extend(samples[:120])
        if len(samples) > 120:
            lines.append(f"  - ... {len(samples) - 120} more formulas omitted")

    lines.append("")
    lines.append("### Cell dump (first rows, non-empty)")
    lines.append("")
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_rows)):
        rendered = []
        for cell in row:
            if cell.value is None:
                continue
            rendered.append(f"`{cell.coordinate}`={cell.value!r}")
        if rendered:
            lines.append("- " + " | ".join(rendered))
    lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", default=DEFAULT_WORKBOOK)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--max-rows", type=int, default=200)
    args = parser.parse_args()

    workbook_path = Path(args.workbook)
    if not workbook_path.exists():
        print(
            f"Workbook not found: {workbook_path}. The seed workbook is a "
            "private local file (gitignored); place it at the repo root or "
            "pass --workbook.",
            file=sys.stderr,
        )
        return 1

    wb = openpyxl.load_workbook(workbook_path, data_only=False)
    wbv = openpyxl.load_workbook(workbook_path, data_only=True)

    lines = [
        "# Seed Workbook Inventory (generated, gitignored)",
        "",
        f"- workbook: `{workbook_path.name}` (raw file is private; do not commit)",
        f"- sheets: {len(wb.worksheets)}",
        f"- properties: created={wb.properties.created}, modified={wb.properties.modified}, "
        f"creator={wb.properties.creator!r}, lastModifiedBy={wb.properties.lastModifiedBy!r}",
        "",
    ]
    for ws in wb.worksheets:
        lines.extend(inventory_sheet(ws, wbv[ws.title], args.max_rows))

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Inventory written to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

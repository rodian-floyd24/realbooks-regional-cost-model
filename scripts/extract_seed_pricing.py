"""Extract candidate Tier 1 seed-pricing rows from the private BRRRS workbook.

Layout (verified via scripts/inspect_seed_workbook.py): the ``Rehab`` sheet
holds the pricing rules of thumb. Column A is the line-item label, column B is
the per-property user input (0 in the template — ignored), and column C is the
"Typical Costs" rule-of-thumb price: either a lump-sum number (e.g. Kitchen
Full Replacement 8000) or text with an embedded unit (``$4.00/SF``,
``$150/door``, ``$375/crack``). Rows 91+ are the rollup algorithm (10% misc
contingency, holding costs x project lifespan, ALL IN TOTAL) — algorithm
metadata, not unit prices. The other sheets (MAO, Property Analyzer,
compounding/freedom calculators) are deal-analysis tools, not pricing.

This script reads the workbook (never modifies it) and writes, under the
gitignored ``reports/`` folder:

- a **candidate** normalized CSV (one row per label+price with source cell),
- an ambiguity report listing every row that needs manual review.

Candidates are inputs to the manual mapping template
(``data/templates/seed_pricing_mapping_template.csv``); nothing becomes a
validated `SeedPricingRecord` until a human confirms category, unit basis, and
inclusion. Where the unit basis cannot be parsed the row is flagged
``needs_review`` — never guessed. Workbook rows are seed rules of thumb: they
are never emitted as transactions, never given geography, and never appended
to any K5 dataset.

Usage:
    python scripts/extract_seed_pricing.py \
        [--workbook "data/raw/BRRRS Calculator (1).xlsx"] \
        [--output reports/seed_pricing_candidates.csv] \
        [--ambiguity-report reports/seed_pricing_ambiguities.md]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:  # pragma: no cover - environment guard
    print("openpyxl is required: pip install openpyxl", file=sys.stderr)
    raise SystemExit(1)

DEFAULT_WORKBOOK = "data/raw/BRRRS Calculator (1).xlsx"
DEFAULT_OUTPUT = "reports/seed_pricing_candidates.csv"
DEFAULT_AMBIGUITY_REPORT = "reports/seed_pricing_ambiguities.md"

PRICING_SHEET = "Rehab"
LABEL_COLUMN = "A"
PRICE_COLUMN = "C"
# Line items live between the REPAIRS banner and the "Rehab Total" rollup.
FIRST_ITEM_ROW = 4
LAST_ITEM_ROW = 89

CANDIDATE_COLUMNS = [
    "sheet_name",
    "source_cell",
    "section",
    "label",
    "base_seed_price",
    "formula_or_static",
    "formula_text",
    "scope_unit_guess",
    "scope_unit_confidence",
    "extraction_status",
    "extraction_notes",
]

# "$4.00/SF"-style text prices: amount + per-unit token.
_UNIT_PRICE_RE = re.compile(
    r"^\s*\$?\s*(?P<amount>\d+(?:,\d{3})*(?:\.\d+)?)\s*/\s*(?P<unit>.+?)\s*$"
)
# "$80 - $150"-style ranges: ambiguous by definition.
_RANGE_RE = re.compile(
    r"^\s*\$?\s*(?P<low>\d+(?:,\d{3})*(?:\.\d+)?)\s*-\s*\$?\s*(?P<high>\d+(?:,\d{3})*(?:\.\d+)?)\s*$"
)

# Per-unit token -> controlled scope_unit (data/transaction_schema vocabulary).
# Tokens not listed (e.g. "10 yards of trash") stay unmapped -> needs_review.
_UNIT_TOKEN_MAP = {
    "sf": "sqft",
    "sq ft": "sqft",
    "sqft": "sqft",
    "square foot": "sqft",
    "lf": "linear_ft",
    "lin ft": "linear_ft",
    "linear foot": "linear_ft",
    "door": "each",
    "window": "each",
    "crack": "each",
    "fixture": "each",
    "outlet": "each",
    "room": "room",
    "hour": "hour",
    "hr": "hour",
    "day": "day",
    "month": None,  # holding-cost cadence, not a job-scope unit
}


def parse_price_cell(value: object) -> dict:
    """Classify a column-C 'Typical Costs' cell.

    Returns dict with: price (float|None), scope_unit (str|None),
    confidence (str), status ('candidate'|'needs_review'), notes (list[str]).
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Lump-sum rule of thumb for the whole line item.
        return {
            "price": float(value),
            "scope_unit": "job",
            "confidence": "lump_sum_assumed",
            "status": "candidate",
            "notes": ["numeric typical cost read as lump-sum per job; confirm in mapping review"],
        }

    text = str(value).strip()

    range_match = _RANGE_RE.match(text)
    if range_match:
        return {
            "price": None,
            "scope_unit": None,
            "confidence": "none",
            "status": "needs_review",
            "notes": [
                f"price is a range ({text!r}); choose a representative value during mapping review"
            ],
        }

    unit_match = _UNIT_PRICE_RE.match(text)
    if unit_match:
        amount = float(unit_match.group("amount").replace(",", ""))
        unit_token = re.sub(r"[\s.]+", " ", unit_match.group("unit").strip().lower())
        scope_unit = _UNIT_TOKEN_MAP.get(unit_token)
        if scope_unit:
            return {
                "price": amount,
                "scope_unit": scope_unit,
                "confidence": "parsed_from_unit_text",
                "status": "candidate",
                "notes": [f"unit parsed from {text!r}"],
            }
        return {
            "price": amount,
            "scope_unit": None,
            "confidence": "none",
            "status": "needs_review",
            "notes": [f"unit token {unit_token!r} not in controlled vocabulary; confirm manually"],
        }

    return {
        "price": None,
        "scope_unit": None,
        "confidence": "none",
        "status": "needs_review",
        "notes": [f"unparseable typical-cost text {text!r}"],
    }


def extract_candidates(workbook_path: Path) -> tuple[list[dict], list[str], list[str]]:
    """Return (candidate rows, ambiguity notes, algorithm notes)."""
    wb = openpyxl.load_workbook(workbook_path, data_only=False)
    wbv = openpyxl.load_workbook(workbook_path, data_only=True)

    if PRICING_SHEET not in wb.sheetnames:
        raise SystemExit(
            f"Expected pricing sheet {PRICING_SHEET!r} not found; sheets: {wb.sheetnames}"
        )
    ws = wb[PRICING_SHEET]
    wsv = wbv[PRICING_SHEET]

    candidates: list[dict] = []
    ambiguities: list[str] = []
    current_section = ""

    for row_idx in range(FIRST_ITEM_ROW, LAST_ITEM_ROW + 1):
        label_cell = ws[f"{LABEL_COLUMN}{row_idx}"]
        price_cell = ws[f"{PRICE_COLUMN}{row_idx}"]
        label = label_cell.value
        price_raw = price_cell.value

        if label is None:
            continue
        label_text = str(label).strip()
        if not label_text:
            continue

        # Section headers carry no price (or the 'Typical Costs' banner).
        if price_raw is None or str(price_raw).strip().lower() in {"typical costs", ""}:
            current_section = label_text
            continue

        formula_or_static = "static"
        formula_text = ""
        if isinstance(price_raw, str) and price_raw.startswith("="):
            formula_or_static = "formula"
            formula_text = price_raw
            price_raw = wsv[price_cell.coordinate].value

        parsed = parse_price_cell(price_raw)
        if parsed["status"] == "needs_review":
            ambiguities.append(
                f"- `{PRICING_SHEET}!{price_cell.coordinate}` ({current_section} / "
                f"{label_text}): {'; '.join(parsed['notes'])}"
            )

        candidates.append(
            {
                "sheet_name": PRICING_SHEET,
                "source_cell": price_cell.coordinate,
                "section": current_section,
                "label": label_text,
                "base_seed_price": "" if parsed["price"] is None else parsed["price"],
                "formula_or_static": formula_or_static,
                "formula_text": formula_text,
                "scope_unit_guess": parsed["scope_unit"] or "",
                "scope_unit_confidence": parsed["confidence"],
                "extraction_status": parsed["status"],
                "extraction_notes": "; ".join(parsed["notes"]),
            }
        )

    # Rollup/algorithm metadata (not pricing candidates, recorded for audit).
    algorithm_notes = []
    for coord in ("B91", "B92", "B93", "B95", "B98", "B99", "B101"):
        cell = ws[coord]
        if cell.value is None:
            continue
        label = ws[f"A{cell.row}"].value or ws[f"C{cell.row}"].value or ""
        cached = wsv[coord].value
        algorithm_notes.append(
            f"- `{PRICING_SHEET}!{coord}` ({label}): {cell.value!r} (cached {cached!r})"
        )

    return candidates, ambiguities, algorithm_notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", default=DEFAULT_WORKBOOK)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--ambiguity-report", default=DEFAULT_AMBIGUITY_REPORT)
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

    candidates, ambiguities, algorithm_notes = extract_candidates(workbook_path)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CANDIDATE_COLUMNS)
        writer.writeheader()
        writer.writerows(candidates)

    needs_review = sum(1 for c in candidates if c["extraction_status"] == "needs_review")
    report_path = Path(args.ambiguity_report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_lines = [
        "# Seed Pricing Extraction — Ambiguity Report (generated, gitignored)",
        "",
        f"- workbook: `{workbook_path.name}` (private; not committed)",
        f"- candidate rows: {len(candidates)} ({needs_review} flagged needs_review)",
        "- candidates are NOT validated seed records and NOT transactions; "
        "confirm each via `data/templates/seed_pricing_mapping_template.csv`.",
        "",
        "## Rows needing manual review",
        "",
        *(ambiguities or ["- none"]),
        "",
        "## Workbook rollup algorithm (metadata, excluded from candidates)",
        "",
        *(algorithm_notes or ["- none found"]),
        "",
        "Holding costs (insurance/utilities per month x project lifespan) and "
        "finance costs (interest/points) are project-finance parameters, not "
        "unit service pricing; they are intentionally not extracted as seed "
        "pricing candidates.",
    ]
    report_path.write_text("\n".join(report_lines), encoding="utf-8")

    print(f"{len(candidates)} candidate rows -> {output_path} ({needs_review} need review)")
    print(f"Ambiguity report -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Parse RealBooks (K5/Aaron Weikle) Expensify expense-report PDFs to transactions.

Each PDF is one property's expense report: a header with the report id, property
nickname, and grand total; then per-category tables of (date, merchant, qty,
amount) line items; then receipt images (ignored).

Integrity rules
---------------
* Every report is reconciled to its printed grand total.
* When a report's line items reconcile to the total, granular per-line-item
  transactions are emitted.
* When they do not (e.g. an "itemized" export where amounts are not reliably
  positioned in the text layer), we fall back to **category-level aggregated**
  rows from the always-reliable category subtotals, flagged for review. We never
  fabricate amounts and never silently drop money: the emitted rows for every
  report sum to its grand total or the build raises.

Output: data/processed/k5_expense_reports_transactions.csv
Source: internal RealBooks observed transactions (eligible training truth).
"""
from __future__ import annotations

import glob
import os
import re
import subprocess

import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(REPO_ROOT, "data", "raw", "expense_reports")
DOWNLOADS_GLOB = os.path.expanduser("~/Downloads/ExpenseReport*.pdf")
OUT_PATH = os.path.join(REPO_ROOT, "data", "processed", "k5_expense_reports_transactions.csv")

SOURCE_NAME = "k5_expense_reports"
INVESTOR_ID = "aaron_weikle"
STATE_INFERRED = "FL"  # K5/Aaron Weikle is a Sarasota-FL investor; property state not printed
GEO_BASIS = "inferred_fl_k5_investor"

# Known Expensify expense categories (extensible). Used to detect category
# headers robustly, including the space-separated "itemized" layout.
KNOWN_CATEGORIES = [
    "Materials", "Professional Services", "Office Supplies",
    "Meals and Entertainment", "Maintenance", "Equipment",
]

_HDR = re.compile(r"Expense Report #(\S+)\s+\((.+?)\)\s+\$([\d,]+\.\d{2})")
_RANGE = re.compile(r"([A-Z][a-z]{2}) \d{1,2}, (\d{4})\s+to\s+([A-Z][a-z]{2}) \d{1,2}, (\d{4})")
_CAT_VOCAB = re.compile(
    r"^(" + "|".join(re.escape(c) for c in KNOWN_CATEGORIES) + r")\s+(?:- )?\$([\d,]+\.\d{2})\s*$"
)
_CAT_GENERIC = re.compile(r"^([A-Za-z][A-Za-z &/]+) - \$([\d,]+\.\d{2})\s*$")
_ROW = re.compile(
    r"([A-Z][a-z]{2}) (\d{1,2})(?:, (\d{4}))?\s+(.+?)\s+(?:(\d+)\s+)?(\()?-?\$([\d,]+\.\d{2})"
)
_PUA = re.compile("[-]")  # strip Expensify private-use glyph icons
_MON = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}

RECONCILE_TOL = 0.02


def pdf_to_text(path: str) -> str:
    out = subprocess.run(
        ["pdftotext", "-layout", path, "-"], capture_output=True, text=True, check=True
    )
    return out.stdout


def _norm(s: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^0-9a-z]+", "_", s.strip().lower())).strip("_")


def _infer_year(mon: str, yr, rng) -> int | None:
    if yr:
        return int(yr)
    if not rng:
        return None
    sm, sy, em, ey = rng
    return sy if sy == ey else (sy if _MON[mon] >= _MON[sm] else ey)


def parse_report_text(text: str) -> dict:
    """Parse one report's pdftotext output into header, subtotals, and line items."""
    head = _HDR.search(text)
    if not head:
        raise ValueError("no expense-report header found")
    report_id, prop, total = head.group(1), head.group(2).strip(), float(head.group(3).replace(",", ""))

    rng_m = _RANGE.search(text)
    rng = (rng_m.group(1), int(rng_m.group(2)), rng_m.group(3), int(rng_m.group(4))) if rng_m else None

    body = text.split("Receipt Thumbnails")[0]
    subtotals: list[tuple[str, float]] = []
    items: list[dict] = []
    cat = None
    for raw in body.splitlines():
        ln = _PUA.sub(" ", raw)
        stripped = ln.strip()
        cm = _CAT_VOCAB.match(stripped) or _CAT_GENERIC.match(stripped)
        if cm:
            cat = cm.group(1).strip()
            subtotals.append((cat, float(cm.group(2).replace(",", ""))))
            continue
        rm = _ROW.search(ln)
        if rm and cat:
            mon, day, yr = rm.group(1), int(rm.group(2)), rm.group(3)
            amount = float(rm.group(7).replace(",", "")) * (-1 if rm.group(6) == "(" else 1)
            items.append(
                {
                    "category": cat,
                    "date": (mon, day, _infer_year(mon, yr, rng)),
                    "vendor": rm.group(4).strip(),
                    "quantity": int(rm.group(5)) if rm.group(5) else None,
                    "amount": amount,
                }
            )
    return {"report_id": report_id, "property": prop, "total": total,
            "subtotals": subtotals, "items": items}


def report_to_rows(parsed: dict) -> list[dict]:
    """Emit transaction rows, preferring line items and falling back to subtotals."""
    rid, prop, total = parsed["report_id"], parsed["property"], parsed["total"]
    property_id = _norm(prop)
    common = {
        "report_id": rid,
        "property_name": prop,
        "property_id": property_id,
        "state": STATE_INFERRED,
        "investor_id": INVESTOR_ID,
        "zip_code": None, "county": None, "metro_area": None,
        "subcategory": None, "property_type": None, "project_id": None,
        "source_type": "internal_realbooks",
        "source_name": SOURCE_NAME,
        "eligible_for_training_truth": True,
        "eligible_for_geo_validation": False,
        "geo_basis": GEO_BASIS,
        "source_file": f"{rid}.pdf",
    }

    line_sum = round(sum(i["amount"] for i in parsed["items"]), 2)
    rows: list[dict] = []
    if parsed["items"] and abs(line_sum - total) < RECONCILE_TOL:
        for n, it in enumerate(parsed["items"], 1):
            mon, day, yr = it["date"]
            date = f"{yr}-{_MON[mon]:02d}-{day:02d}" if yr else None
            rows.append({
                **common,
                "transaction_id": f"{rid}-{n:03d}",
                "transaction_date": date,
                "category": _norm(it["category"]),
                "vendor": it["vendor"],
                "quantity": it["quantity"],
                "amount": round(it["amount"], 2),
                "grain": "line_item",
                "validation_status": "reconciled",
            })
        return rows

    # Fallback: category-level aggregates (always reconcile to the grand total).
    for n, (c, sub) in enumerate(parsed["subtotals"], 1):
        rows.append({
            **common,
            "transaction_id": f"{rid}-cat-{n:02d}",
            "transaction_date": None,
            "category": _norm(c),
            "vendor": None,
            "quantity": None,
            "amount": round(sub, 2),
            "grain": "category_aggregate",
            "validation_status": "category_aggregated_needs_review",
        })
    return rows


def build_dataset(paths: list[str]) -> pd.DataFrame:
    all_rows: list[dict] = []
    summary = []
    for path in sorted(paths):
        parsed = parse_report_text(pdf_to_text(path))
        rows = report_to_rows(parsed)
        emitted = round(sum(r["amount"] for r in rows), 2)
        if abs(emitted - parsed["total"]) >= RECONCILE_TOL:
            raise ValueError(
                f"{parsed['report_id']} reconciliation failed: emitted ${emitted} != ${parsed['total']}"
            )
        all_rows.extend(rows)
        summary.append((parsed["report_id"], parsed["property"], rows[0]["grain"], len(rows), parsed["total"]))

    df = pd.DataFrame(all_rows)
    for rid, prop, grain, n, total in summary:
        print(f"{rid:14s} {prop:16s} {grain:18s} rows={n:3d} total=${total:,.2f}")
    return df


def _resolve_paths() -> list[str]:
    if os.path.isdir(RAW_DIR) and glob.glob(os.path.join(RAW_DIR, "*.pdf")):
        return glob.glob(os.path.join(RAW_DIR, "*.pdf"))
    return glob.glob(DOWNLOADS_GLOB)


def main() -> None:
    paths = _resolve_paths()
    if not paths:
        raise FileNotFoundError(f"No expense-report PDFs in {RAW_DIR} or {DOWNLOADS_GLOB}")
    df = build_dataset(paths)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    df.to_csv(OUT_PATH, index=False)
    print(f"\nWrote {len(df)} transactions from {len(paths)} reports -> {OUT_PATH}")
    print(f"Grand total: ${df['amount'].sum():,.2f} | grains: {df['grain'].value_counts().to_dict()}")


if __name__ == "__main__":
    main()

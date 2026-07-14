#!/usr/bin/env python3
"""CLI: build the receipt-triage & external-data provenance audit dataset.

Turns raw external cost guides (Cost To Renovate, Angi) and a captured Expensify
receipt-extraction intermediate into ONE reviewable triage CSV (+ reviewer XLSX
organized by triage bucket) plus the project-type taxonomy artifact.

This is an AUDIT dataset for human review — it is NOT loaded into the cost model
and NOTHING is auto-promoted to training data. The benchmark firewall
(``ingestion.provenance``) is enforced before export: no benchmark row can land
in ``usable_rehab_cost`` or in a ZIP-validation path. PII is stripped and the
output is asserted PII-free. The run is idempotent with deterministic ordering.

Inputs are discovered, not assumed: present files are processed; expected-but-
missing files are reported, never fabricated.

Examples:
    python scripts/build_triage_dataset.py
    python scripts/build_triage_dataset.py --external-dir "external data" \
        --receipt-extractions "external data/receipt_extractions.json" \
        --out-dir reports/triage --collection-date 2026-06-14
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import pandas as pd  # noqa: E402

from realbooks_cost_model.ingestion import cost_guide, pii, provenance as prov, receipt_triage  # noqa: E402
from realbooks_cost_model.ingestion.schema import AUDIT_COLUMNS, EXPORT_SORT_KEYS  # noqa: E402

# Files this pipeline knows about (present-vs-missing is reported, never assumed).
EXPECTED_RECEIPT_REPORTS = [
    "ExpenseReportR003fcFrIuyyShamrock.pdf",
    "ExpenseReportR003g54KCewLKenwood.pdf",
    "ExpenseReportR0058rYSuo0w4480sr776.pdf",
    "ExpenseReportR009kHpM1t0yPalmCreek.pdf",
    "ExpenseReportR00HFRd0WuiJCharlotte.pdf",
    "ExpenseReportR00JcAWTqN0aOdessa.pdf",
    "ExpenseReportR00JgxUeXQT1110369thAve.pdf",
    "ExpenseReportR00Jwq73uelo20laurel.pdf",
    "ExpenseReportR00SHJPKyan81327Piedmont.pdf",
    "ExpenseReportR00VVBwYAjxk400Maraviya.pdf",
    "ExpenseReportR00X1EnJtJwE20Laurel.pdf",
    "ExpenseReportR00Ynd4ozPzqSarasota.pdf",
    "ExpenseReportR00dJ4wxvUYn1327Piedmont.pdf",
    "ExpenseReportR00f1IGpLU0yEnglewood (1).pdf",
]
COST_TO_RENOVATE = "cost_to_renovate_by_zip.xlsx"
ANGI_GUIDE = "Angi_Renovation_Cost_Guide.xlsx"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--external-dir", default="external data", help="Directory holding the raw inputs.")
    p.add_argument("--receipt-extractions", default="external data/receipt_extractions.json",
                   help="Captured Expensify extraction intermediate (JSON list of report objects).")
    p.add_argument("--out-dir", default="reports/triage", help="Output directory (gitignored; receipt-derived).")
    p.add_argument("--taxonomy-dir", default="outputs/tables", help="Where to write the benchmark taxonomy artifacts.")
    p.add_argument("--collection-date", default="2026-06-14", help="Collection date stamped on benchmark rows.")
    p.add_argument("--state", default="FL", help="State for the Cost To Renovate multiplier.")
    p.add_argument("--no-xlsx", action="store_true", help="Skip the reviewer XLSX.")
    return p


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else PROJECT_ROOT / path


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    external = _resolve(args.external_dir)
    out_dir = _resolve(args.out_dir)
    taxonomy_dir = _resolve(args.taxonomy_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    taxonomy_dir.mkdir(parents=True, exist_ok=True)

    present: list[str] = []
    missing: list[str] = []
    rows: list[dict] = []
    warnings: list[str] = []

    # --- A. External cost guides -> BENCHMARK only -------------------------
    ctr_path = external / COST_TO_RENOVATE
    if ctr_path.exists():
        present.append(COST_TO_RENOVATE)
        result = cost_guide.load_cost_to_renovate(ctr_path, collection_date=args.collection_date, state=args.state)
        rows.extend(result.benchmark_rows)
        warnings.extend(result.warnings)
        _write_taxonomy(taxonomy_dir / "cost_to_renovate_project_taxonomy.csv", result.taxonomy)
    else:
        missing.append(COST_TO_RENOVATE)

    angi_path = external / ANGI_GUIDE
    if angi_path.exists():
        present.append(ANGI_GUIDE)
        result = cost_guide.load_angi(angi_path, collection_date=args.collection_date)
        rows.extend(result.benchmark_rows)
        warnings.extend(result.warnings)
        _write_taxonomy(taxonomy_dir / "angi_service_taxonomy.csv", result.taxonomy)
    else:
        missing.append(ANGI_GUIDE)

    # --- B. Expensify receipts -> OBSERVED, triaged ------------------------
    extraction_path = _resolve(args.receipt_extractions)
    receipt_reports_seen: set[str] = set()
    if extraction_path.exists():
        present.append(extraction_path.name)
        extractions = _load_extractions(extraction_path)
        for record in extractions:
            report = receipt_triage.extraction_from_grounding(record)
            if report.source_file:
                receipt_reports_seen.add(Path(report.source_file).name)
            rows.extend(receipt_triage.triage_report(report))
    else:
        missing.append(extraction_path.name)
        warnings.append(
            f"No receipt extraction intermediate at {extraction_path}; receipt rows skipped. "
            "Generate it from the Expensify PDFs first (see docs/methodology/receipt_triage_rules.md)."
        )

    # Report receipt PDFs present on disk but not represented in the extraction.
    for name in EXPECTED_RECEIPT_REPORTS:
        if (external / name).exists():
            present.append(name)
            if name not in receipt_reports_seen and extraction_path.exists():
                warnings.append(f"Receipt PDF present but not in extraction intermediate: {name}")
        else:
            missing.append(name)

    # --- Assemble, enforce firewall + PII, export --------------------------
    frame = pd.DataFrame(rows, columns=list(AUDIT_COLUMNS)) if rows else pd.DataFrame(columns=list(AUDIT_COLUMNS))
    frame = prov.order_for_export(frame, EXPORT_SORT_KEYS)

    firewall_warnings = prov.validate_triage_frame(frame)  # raises on any breach
    warnings.extend(firewall_warnings)
    pii.assert_no_pii(frame.to_dict("records"), text_fields=receipt_triage.PII_TEXT_FIELDS)

    csv_path = out_dir / "triage_dataset.csv"
    frame.to_csv(csv_path, index=False)
    if not args.no_xlsx:
        _write_reviewer_xlsx(out_dir / "triage_dataset.xlsx", frame)

    _print_summary(present, missing, frame, warnings, csv_path, out_dir)
    return 0


def _load_extractions(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("reports") or data.get("results") or [data]
    # Each element may be {file,label,extraction:{...}} (workflow shape) or a bare extraction.
    out = []
    for el in data:
        rec = dict(el.get("extraction") or el)
        rec.setdefault("source_file", el.get("file") or rec.get("source_file"))
        rec.setdefault("label", el.get("label"))
        out.append(rec)
    return out


def _write_taxonomy(path: Path, taxonomy: list[dict]) -> None:
    pd.DataFrame(taxonomy).to_csv(path, index=False)


def _write_reviewer_xlsx(path: Path, frame: pd.DataFrame) -> None:
    bucket_order = [
        prov.Triage.USABLE_REHAB_COST.value,
        prov.Triage.USABLE_BENCHMARK_ONLY.value,
        prov.Triage.NEEDS_MANUAL_REVIEW.value,
        prov.Triage.EXCLUDE.value,
    ]
    review_cols = [
        "source_file", "report_name", "property_label", "transaction_date", "merchant",
        "normalized_vendor", "raw_category", "normalized_cost_category", "amount",
        "rehab_relevance", "is_return", "ocr_warning", "receipt_present",
        "contamination_flag", "contamination_reason", "project_zip", "project_zip_source",
        "observed_or_benchmark", "confidence_level", "triage",
    ]
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for bucket in bucket_order:
            sub = frame[frame["triage"] == bucket][review_cols]
            sheet = bucket[:31]
            (sub if not sub.empty else pd.DataFrame(columns=review_cols)).to_excel(
                writer, sheet_name=sheet, index=False
            )


def _print_summary(present, missing, frame, warnings, csv_path, out_dir) -> None:
    print("Receipt-triage dataset built (AUDIT artifact — NOT model input).")
    print(f"\nFiles processed ({len(set(present))}):")
    for name in sorted(set(present)):
        print(f"  + {name}")
    print(f"\nExpected-but-missing ({len(set(missing))}):")
    for name in sorted(set(missing)) or ["  (none)"]:
        print(f"  - {name}")
    print("\nTriage bucket counts:")
    if not frame.empty:
        for bucket, n in frame["triage"].value_counts().items():
            print(f"  {bucket}: {n}")
        benchmark = frame[frame.apply(prov.is_benchmark, axis=1)]
        print(f"\nBenchmark rows: {len(benchmark)} (firewalled — 0 in usable_rehab_cost / ZIP-validation)")
        print(f"Observed rows:  {len(frame) - len(benchmark)}")
    else:
        print("  (no rows — no inputs present)")
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  ! {w}")
    print(f"\nWrote: {csv_path}")
    print("Rules + vendor alias map: docs/methodology/receipt_triage_rules.md")


if __name__ == "__main__":
    raise SystemExit(main())

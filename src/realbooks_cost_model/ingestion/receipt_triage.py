"""Receipt parser → triage audit table.

Architecture note (why a separate extraction step): no PDF text library is a
project dependency, and the Expensify reports carry receipt *images*. The faithful
parse of each report is captured once as a structured **extraction intermediate**
(JSON: one object per report, one entry per expense line — see
``ReportExtraction``). This module is the deterministic half: given the
extraction, it classifies every line, attributes the project ZIP from the
shipping address / property label (never the constant billing address), uses the
receipt/line date (not the Expensify submit date), scrubs PII, and stamps
observed provenance. Re-running on the same intermediate yields byte-identical
rows in deterministic order.

Nothing here is loaded into the cost model — the output is a reviewable audit
table. The ``triage`` column conservatively defaults to ``needs_manual_review``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from realbooks_cost_model.ingestion import classification as cls
from realbooks_cost_model.ingestion import pii
from realbooks_cost_model.ingestion import provenance as prov
from realbooks_cost_model.ingestion.schema import AUDIT_COLUMNS, empty_row

# Constant billing address that must NEVER be used for project-ZIP attribution.
BILLING_ADDRESS_ZIP = "34275"  # 400 Maraviya / Nokomis, FL — billing, not project
BILLING_MARKERS = ("400 maraviya", "nokomis")

# Text fields that must be PII-clean in any exported row.
PII_TEXT_FIELDS = ("merchant", "line_item_description", "normalized_vendor", "contamination_reason")


@dataclass
class ReportExtraction:
    """Faithful, structured extraction of one Expensify report (parser input)."""

    source_file: str
    report_name: str
    property_label: str
    collection_date: str = ""
    project_zip: str | None = None            # resolved from shipping/property, NOT billing
    project_zip_source: str = "unknown"       # shipping_address | property_label | unknown
    expense_entries: list[dict] = field(default_factory=list)


def resolve_project_zip(
    *,
    shipping_zip_candidates: Iterable[str],
    property_label: str,
    property_zip_map: dict[str, str] | None = None,
) -> tuple[str | None, str]:
    """Attribute a project ZIP from shipping/property — never the billing ZIP.

    Returns ``(zip, source)``. Billing ZIPs/markers are filtered out first so a
    line shipped to billing never contaminates project attribution.
    """
    for z in shipping_zip_candidates:
        z = str(z).strip()
        if z and z != BILLING_ADDRESS_ZIP:
            return z, "shipping_address"
    if property_zip_map:
        key = property_label.strip().lower()
        for label, z in property_zip_map.items():
            if label.strip().lower() in key or key in label.strip().lower():
                if z != BILLING_ADDRESS_ZIP:
                    return z, "property_label"
    return None, "unknown"


def _entry_from_dict(d: dict) -> cls.RawExpenseEntry:
    return cls.RawExpenseEntry(
        merchant=str(d.get("merchant_raw") or d.get("merchant") or ""),
        raw_category=str(d.get("raw_category") or ""),
        amount=_parse_amount(d.get("amount_text"), d.get("amount")),
        amount_legible=bool(d.get("amount_legible", True)),
        receipt_present=bool(d.get("receipt_present", True)),
        smartscan_mismatch=bool(d.get("smartscan_mismatch", False)),
        is_negative_or_return=bool(d.get("is_negative_or_return", False)),
        looks_mixed_order=bool(d.get("looks_mixed_order", False)),
        line_item_skus=tuple(d.get("line_item_skus") or ()),
        notes=str(d.get("notes") or d.get("smartscan_note") or ""),
    )


def triage_report(
    report: ReportExtraction,
    rules: cls.TriageRules = cls.TriageRules(),
) -> list[dict]:
    """Produce audit rows for one report's expense lines."""
    rows: list[dict] = []
    for entry_dict in report.expense_entries:
        entry = _entry_from_dict(entry_dict)
        result = cls.classify(entry, rules)

        row = empty_row()
        row.update(
            {
                "source_file": report.source_file,
                "report_name": report.report_name,
                "property_label": report.property_label,
                "transaction_date": (entry_dict.get("line_date") or "").strip() or None,
                "merchant": entry.merchant,
                "raw_category": entry.raw_category,
                "amount": entry.amount if entry.amount_legible else None,  # never fabricate
                "evidence_type": result.evidence_type,
                "rehab_relevance": result.rehab_relevance,
                "contamination_flag": result.contamination_flag,
                "contamination_reason": result.contamination_reason,
                "receipt_present": entry.receipt_present,
                "ocr_warning": result.ocr_warning,
                "project_zip_source": report.project_zip_source,
                "project_zip": report.project_zip,
                "purchase_zip": (str(entry_dict.get("store_zip")).strip() or None) if entry_dict.get("store_zip") else None,
                "is_return": result.is_return,
                "line_item_description": "; ".join(entry.line_item_skus) or None,
                "normalized_vendor": result.normalized_vendor,
                "normalized_cost_category": result.normalized_cost_category,
                "triage": result.triage,
            }
        )
        row.update(_observed_provenance(report, result))
        rows.append(pii.scrub_row_keep_columns(row))
    return rows


def _observed_provenance(report: ReportExtraction, result: cls.Classification) -> dict[str, str]:
    geo = (
        prov.GeographyPrecision.ZIP.value
        if report.project_zip
        else prov.GeographyPrecision.UNKNOWN.value
    )
    return {
        "source_name": f"Expensify — {report.report_name}",
        "source_type": prov.SourceType.EXPENSIFY_RECEIPT.value,
        "cost_role": prov.CostRole.OBSERVED.value,
        "confidence_level": result.confidence_level,
        "geography_precision": geo,
        "collection_date": report.collection_date or "",
        "observed_or_benchmark": prov.ObservedOrBenchmark.OBSERVED.value,
    }


def _parse_amount(amount_text: object, amount_numeric: object) -> float | None:
    if amount_numeric is not None:
        try:
            return float(amount_numeric)
        except (TypeError, ValueError):
            pass
    if amount_text is None:
        return None
    text = str(amount_text).strip()
    negative = text.startswith("-") or text.startswith("(")
    cleaned = text.replace("$", "").replace(",", "").replace("(", "").replace(")", "").lstrip("-").strip()
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return -value if negative else value


def extraction_from_grounding(record: dict[str, Any], property_zip_map: dict[str, str] | None = None) -> ReportExtraction:
    """Build a ``ReportExtraction`` from one grounding-workflow extraction object."""
    addr = record.get("address_observations") or {}
    candidates = list(addr.get("project_zip_candidates") or [])
    project_zip, source = resolve_project_zip(
        shipping_zip_candidates=candidates,
        property_label=str(record.get("property_label") or record.get("label") or ""),
        property_zip_map=property_zip_map,
    )
    return ReportExtraction(
        source_file=str(record.get("source_file") or record.get("file") or ""),
        report_name=str(record.get("report_title") or record.get("report_id") or record.get("label") or ""),
        property_label=str(record.get("property_label") or record.get("label") or ""),
        collection_date=str(record.get("collection_date") or ""),
        project_zip=project_zip,
        project_zip_source=source,
        expense_entries=list(record.get("expense_entries") or []),
    )


def to_columns(rows: list[dict]) -> list[dict]:
    """Project rows onto the canonical audit column order."""
    return [{col: row.get(col) for col in AUDIT_COLUMNS} for row in rows]

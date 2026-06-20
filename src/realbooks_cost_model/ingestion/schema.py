"""Canonical triage audit-table schema (exact field names required by spec).

One row per expense entry (receipts) or per benchmark project (cost guides).
Column order here is the canonical CSV column order — deterministic and stable.
"""

from __future__ import annotations

# Core audit fields — exact names required by the triage spec.
CORE_FIELDS: tuple[str, ...] = (
    "source_file",
    "report_name",
    "property_label",
    "transaction_date",
    "merchant",
    "raw_category",
    "amount",
    "evidence_type",
    "rehab_relevance",
    "contamination_flag",
    "contamination_reason",   # the "short reason string" paired with the boolean flag
    "receipt_present",
    "ocr_warning",
    "project_zip_source",     # which source the project ZIP came from (shipping/property label, NOT billing)
    "project_zip",            # the attributed project ZIP (distinct from purchase/store ZIP)
    "purchase_zip",           # the store/purchase ZIP where the item was bought
    "is_return",              # negative/return amount flag
    "line_item_description",
    "normalized_vendor",
    "normalized_cost_category",
)

# Provenance fields stamped on every row (see ingestion.provenance.PROVENANCE_FIELDS).
PROVENANCE_FIELDS: tuple[str, ...] = (
    "source_name",
    "source_type",
    "cost_role",
    "confidence_level",
    "geography_precision",
    "collection_date",
    "observed_or_benchmark",
)

# Required triage decision column.
TRIAGE_FIELD = "triage"

# Full canonical column order for the exported triage dataset.
AUDIT_COLUMNS: tuple[str, ...] = (*CORE_FIELDS, *PROVENANCE_FIELDS, TRIAGE_FIELD)

# Deterministic export sort key (idempotent ordering).
EXPORT_SORT_KEYS: tuple[str, ...] = (
    "observed_or_benchmark",
    "source_file",
    "report_name",
    "transaction_date",
    "merchant",
    "amount",
    "raw_category",
)


def empty_row() -> dict[str, object]:
    """A triage row with every column present and defaulted to None/empty."""
    row: dict[str, object] = {col: None for col in AUDIT_COLUMNS}
    return row

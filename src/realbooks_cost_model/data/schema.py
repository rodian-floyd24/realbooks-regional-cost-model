"""Transaction schemas.

`RehabTransaction` is the original minimal training record. `CanonicalTransaction`
is the unified schema that reconciles the historical sources (the K5 cleaned
extract, the modeling dataset, the parsed expense reports, and the reconciled
canonical dataset) into one shape, so downstream code reads a single vocabulary.
``normalize_transactions`` maps any one source frame into canonical columns.
"""
from __future__ import annotations

import pandas as pd
from pydantic import BaseModel, Field


class RehabTransaction(BaseModel):
    """Minimal training record (legacy). Prefer ``CanonicalTransaction``."""
    transaction_id: str
    amount: float = Field(..., ge=0)

    category: str
    state: str

    property_id: str | None = None
    investor_id: str | None = None
    project_id: str | None = None

    county: str | None = None
    zip_code: str | None = None
    metro_area: str | None = None

    subcategory: str | None = None
    vendor: str | None = None
    transaction_date: str | None = None
    property_type: str | None = None


class CanonicalTransaction(BaseModel):
    """Unified transaction record across all historical sources."""
    transaction_id: str
    amount: float = Field(..., ge=0)
    category: str

    subcategory: str | None = None
    state: str | None = None
    county: str | None = None
    zip_code: str | None = None
    metro_area: str | None = None

    property_id: str | None = None
    project_id: str | None = None
    investor_id: str | None = None
    vendor: str | None = None
    transaction_date: str | None = None

    quantity: float | None = None
    unit: str | None = None
    unit_cost: float | None = None
    property_type: str | None = None
    room: str | None = None
    system: str | None = None

    source_type: str | None = None
    source_name: str | None = None
    credibility_score: float | None = None
    validation_status: str | None = None


CANONICAL_COLUMNS = list(CanonicalTransaction.model_fields.keys())

# Per-source column crosswalk: {source_column: canonical_column}. Columns not
# listed are dropped; canonical columns with no source mapping become null.
COLUMN_CROSSWALK: dict[str, dict[str, str]] = {
    "k5_cleaned": {
        "observation_id": "transaction_id", "amount": "amount",
        "service_category": "category", "sub_category": "subcategory",
        "state": "state", "county": "county", "zip_code": "zip_code",
        "metro_area": "metro_area", "transaction_date": "transaction_date",
        "project_id": "project_id", "property_id": "property_id",
        "vendor_id": "vendor", "cost_unit": "unit", "property_type": "property_type",
        "room": "room", "system": "system", "source_type": "source_type",
    },
    "modeling_dataset": {
        "record_id": "transaction_id", "observed_cost": "amount",
        "item_category": "category", "item_subcategory": "subcategory",
        "zip_code": "zip_code", "county": "county", "state": "state",
        "project_date": "transaction_date", "project_id": "project_id",
        "quantity": "quantity", "unit_type": "unit", "unit_cost": "unit_cost",
        "room": "room", "system": "system",
        "source_type": "source_type", "source_name": "source_name",
        "credibility_score": "credibility_score", "validation_status": "validation_status",
    },
    "expense_reports": {
        "transaction_id": "transaction_id", "amount": "amount",
        "category": "category", "subcategory": "subcategory",
        "state": "state", "county": "county", "zip_code": "zip_code",
        "metro_area": "metro_area", "transaction_date": "transaction_date",
        "project_id": "project_id", "property_id": "property_id",
        "vendor": "vendor", "quantity": "quantity", "unit": "unit",
        "room": "room", "system": "system", "source_type": "source_type",
        "source_name": "source_name", "validation_status": "validation_status",
    },
    "canonical_dataset": {
        "canonical_transaction_id": "transaction_id", "amount": "amount",
        "service_category": "category", "sub_category": "subcategory",
        "state": "state", "county": "county", "zip_code": "zip_code",
        "metro_area": "metro_area", "transaction_date": "transaction_date",
        "project_id": "project_id", "property_id": "property_id",
        "vendor_id": "vendor", "cost_unit": "unit", "quantity": "quantity",
        "room": "room", "system": "system", "source_type": "source_type",
    },
}


def normalize_transactions(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Map a source frame to the canonical schema (columns in ``CANONICAL_COLUMNS``)."""
    if source not in COLUMN_CROSSWALK:
        raise ValueError(f"unknown source {source!r}; known: {sorted(COLUMN_CROSSWALK)}")
    mapping = COLUMN_CROSSWALK[source]
    present = {src: dst for src, dst in mapping.items() if src in df.columns}
    out = df[list(present)].rename(columns=present).copy()
    for col in CANONICAL_COLUMNS:
        if col not in out.columns:
            out[col] = None
    out = out[CANONICAL_COLUMNS]
    out["amount"] = pd.to_numeric(out["amount"], errors="coerce")
    out["quantity"] = pd.to_numeric(out["quantity"], errors="coerce")
    # Derive per-unit cost where a positive quantity is present and none was given.
    derived_unit_cost = out["amount"] / out["quantity"].where(out["quantity"] > 0)
    out["unit_cost"] = pd.to_numeric(out["unit_cost"], errors="coerce").fillna(derived_unit_cost)
    return out

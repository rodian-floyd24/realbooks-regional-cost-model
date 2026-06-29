"""Adapt the receipt-triage audit table into the reconciliation input shape.

demo-stabilize's ingestion layer parses Expensify receipts into a triage audit
table (``ingestion.schema.AUDIT_COLUMNS``) and stops there — nothing is promoted
into the cost model (every line defaults to ``needs_manual_review``). This adapter
reshapes those triage rows into the expense-row frame that
``reconciliation.expense_reconciliation.build_reconciliation_ledger`` consumes, so
the reconciliation/dedup layer can promote genuine-new line items and withhold
duplicates of existing K5 charges.

It reuses the triage table as-is — the parser, PII scrub, provenance stamping, and
project-ZIP attribution are already done upstream — and only:

* keeps **observed** receipts (benchmark cost guides stay firewalled);
* maps columns to the reconciliation schema and synthesizes a deterministic
  per-line ``transaction_id``;
* preserves the project property key (``property_label``) for the property
  crosswalk, and the project ZIP;
* honors ``is_return`` by signing the amount negative so the refund diagnostic
  fires;
* carries ``quantity`` (scope) through when upstream provides it. demo-stabilize's
  current triage schema omits quantity, so scope degrades to null and the scope
  feed is a documented no-op until quantity capture is added to the extraction.
"""
from __future__ import annotations

import hashlib

import pandas as pd

# The expense-row columns build_reconciliation_ledger expects.
RECON_EXPENSE_COLUMNS = [
    "report_id", "transaction_id", "property_id", "amount", "transaction_date",
    "vendor", "category", "grain", "quantity", "source_file", "state", "county",
    "zip_code", "metro_area",
]


def _row_id(source_file, idx, merchant, amount, date) -> str:
    digest = hashlib.sha1(f"{source_file}|{idx}|{merchant}|{amount}|{date}".encode()).hexdigest()
    return f"exp_{digest[:12]}"


def _col(df: pd.DataFrame, name: str, default=None) -> pd.Series:
    if name in df.columns:
        return df[name]
    return pd.Series([default] * len(df), index=df.index)


def _truthy(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes", "y", "t"})


def triage_to_expense_rows(triage: pd.DataFrame) -> pd.DataFrame:
    """Map a triage audit table to reconciliation expense rows (observed lines only)."""
    df = triage.copy().reset_index(drop=True)

    # Only observed receipts are reconciled; benchmark cost guides are firewalled.
    if "observed_or_benchmark" in df.columns:
        df = df[df["observed_or_benchmark"].astype(str).str.lower() == "observed"].reset_index(drop=True)

    amount = pd.to_numeric(_col(df, "amount"), errors="coerce")
    if "is_return" in df.columns:
        returns = _truthy(df["is_return"])
        amount = amount.mask(returns, -amount.abs())   # a return offsets a charge

    vendor = _col(df, "normalized_vendor").fillna(_col(df, "merchant"))
    category = _col(df, "normalized_cost_category").fillna(_col(df, "raw_category"))
    quantity = pd.to_numeric(_col(df, "quantity"), errors="coerce") if "quantity" in df.columns else None

    out = pd.DataFrame({
        "report_id": _col(df, "report_name").fillna(_col(df, "source_file")),
        "transaction_id": [
            _row_id(df.at[i, "source_file"] if "source_file" in df.columns else None,
                    i, vendor.iat[i], amount.iat[i],
                    df.at[i, "transaction_date"] if "transaction_date" in df.columns else None)
            for i in range(len(df))
        ],
        "property_id": _col(df, "property_label"),      # crosswalk maps this to a K5 property id
        "amount": amount,
        "transaction_date": _col(df, "transaction_date"),
        "vendor": vendor,
        "category": category,
        "grain": "line_item",
        "quantity": quantity if quantity is not None else pd.Series([None] * len(df)),
        "source_file": _col(df, "source_file"),
        "state": _col(df, "state", "FL"),
        "county": _col(df, "county"),
        "zip_code": _col(df, "project_zip"),
        "metro_area": _col(df, "metro_area"),
    })
    return out[RECON_EXPENSE_COLUMNS]

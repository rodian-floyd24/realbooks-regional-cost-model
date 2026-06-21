from pathlib import Path

import pandas as pd


TEXT_COLUMNS = [
    "transaction_id",
    "category",
    "state",
    "property_id",
    "investor_id",
    "project_id",
    "county",
    "zip_code",
    "metro_area",
    "subcategory",
    "vendor",
    "transaction_date",
    "property_type",
]


def load_transactions_csv(path: str | Path) -> pd.DataFrame:
    """
    Load raw transaction records from a CSV file.

    Known text-like columns are read as strings so identifiers and ZIP codes
    are not accidentally converted to numeric values.
    """
    csv_path = Path(path)

    if not csv_path.exists():
        raise FileNotFoundError(f"Transaction CSV not found: {csv_path}")

    header = pd.read_csv(csv_path, nrows=0)
    dtype = {col: "string" for col in TEXT_COLUMNS if col in header.columns}

    return pd.read_csv(csv_path, dtype=dtype)


EXPENSE_REPORT_TRANSACTIONS_PATH = "data/processed/k5_expense_reports_transactions.csv"


def load_expense_report_transactions(
    path: str | Path = EXPENSE_REPORT_TRANSACTIONS_PATH,
) -> pd.DataFrame:
    """
    Load the parsed K5 expense-report transactions (internal observed truth).

    Produced by ``scripts/parse_expense_reports.py``. Identifier-like columns are
    read as strings; ``report_id`` and ``property_id`` are preserved exactly.
    """
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Expense-report transactions not found: {csv_path}. "
            "Run scripts/parse_expense_reports.py first."
        )
    extra = ["report_id", "property_id", "property_name", "source_file"]
    header = pd.read_csv(csv_path, nrows=0)
    dtype = {col: "string" for col in TEXT_COLUMNS + extra if col in header.columns}
    return pd.read_csv(csv_path, dtype=dtype)


CANONICAL_TRANSACTIONS_PATH = "data/processed/k5_canonical_transactions.csv"


def load_canonical_transactions(path: str | Path = CANONICAL_TRANSACTIONS_PATH) -> pd.DataFrame:
    """
    Load the reconciled, deduplicated canonical K5 transactions.

    This is the dataset downstream training/experiments should consume: it is the
    K5 base enriched by exact expense matches and extended by confirmed-new
    expense transactions, with each economic event represented exactly once.
    Produced by ``scripts/reconcile_expense_transactions.py``. Do NOT concatenate
    raw expense rows onto K5 — that double-counts matched events.
    """
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Canonical transactions not found: {csv_path}. "
            "Run scripts/reconcile_expense_transactions.py first."
        )
    extra = ["canonical_transaction_id", "property_id", "observation_id", "source_report_ids"]
    header = pd.read_csv(csv_path, nrows=0)
    dtype = {col: "string" for col in TEXT_COLUMNS + extra if col in header.columns}
    return pd.read_csv(csv_path, dtype=dtype)

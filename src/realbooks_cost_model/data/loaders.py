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

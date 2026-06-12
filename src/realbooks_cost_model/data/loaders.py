from pathlib import Path

import pandas as pd


TEXT_COLUMNS = [
    "transaction_id",
    "observation_id",
    "category",
    "service_category",
    "state",
    "property_id",
    "investor_id",
    "project_id",
    "county",
    "city",
    "zip_code",
    "metro_area",
    "subcategory",
    "sub_category",
    "vendor",
    "vendor_id",
    "transaction_date",
    "property_type",
    "source_type",
    "cost_unit",
    "notes",
]


RAW_TO_CANONICAL_COLUMNS = {
    "transaction_id": "observation_id",
    "category": "service_category",
    "subcategory": "sub_category",
    "amount": "cost_value",
}


def load_transactions_csv(
    path: str | Path,
    *,
    canonicalize_columns: bool = False,
    blank_text_to_none: bool = False,
) -> pd.DataFrame:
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

    dataframe = pd.read_csv(csv_path, dtype=dtype)

    if canonicalize_columns:
        dataframe = dataframe.rename(columns=RAW_TO_CANONICAL_COLUMNS)

    if blank_text_to_none:
        text_columns = {RAW_TO_CANONICAL_COLUMNS.get(col, col) for col in TEXT_COLUMNS}
        for column in text_columns.intersection(dataframe.columns):
            dataframe[column] = dataframe[column].astype(object).where(pd.notna(dataframe[column]), None)

    return dataframe


def load_historical_transactions_xlsx(
    path: str | Path,
    sheet_name: str = "historical_transactions",
) -> pd.DataFrame:
    """
    Load K5 historical transaction records from an Excel workbook.

    Identifier-like fields and ZIP codes are read as strings so Excel numeric
    inference cannot strip leading zeros. The raw workbook is read-only input;
    no rows are dropped or modified by this loader.
    """
    workbook_path = Path(path)

    if not workbook_path.exists():
        raise FileNotFoundError(f"Historical transaction workbook not found: {workbook_path}")

    header = pd.read_excel(workbook_path, sheet_name=sheet_name, nrows=0)
    dtype = {col: "string" for col in TEXT_COLUMNS if col in header.columns}

    dataframe = pd.read_excel(workbook_path, sheet_name=sheet_name, dtype=dtype)

    if "amount" in dataframe.columns:
        dataframe["amount"] = pd.to_numeric(dataframe["amount"], errors="coerce")

    if "transaction_date" in dataframe.columns:
        dataframe["transaction_date"] = pd.to_datetime(
            dataframe["transaction_date"],
            errors="coerce",
        ).dt.date

    return dataframe

import pandas as pd
import pytest

from realbooks_cost_model.data.loaders import load_transactions_csv
from realbooks_cost_model.data.loaders import load_historical_transactions_xlsx


def test_load_transactions_csv_raises_file_not_found_for_missing_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_transactions_csv(tmp_path / "missing.csv")


def test_loader_preserves_leading_zero_zip_and_transaction_id_as_strings(tmp_path):
    input_path = tmp_path / "transactions.csv"
    input_path.write_text(
        "\n".join(
            [
                "transaction_id,zip_code,amount,category",
                "00123,03301,1200,Paint",
            ]
        )
    )

    dataframe = load_transactions_csv(input_path)

    assert dataframe.loc[0, "transaction_id"] == "00123"
    assert dataframe.loc[0, "zip_code"] == "03301"
    assert str(dataframe.dtypes["transaction_id"]) == "string"
    assert str(dataframe.dtypes["zip_code"]) == "string"


def test_loader_keeps_raw_column_names_by_default(tmp_path):
    input_path = tmp_path / "transactions.csv"
    input_path.write_text("transaction_id,category,subcategory\n1,Paint,Interior\n")

    dataframe = load_transactions_csv(input_path)

    assert list(dataframe.columns) == ["transaction_id", "category", "subcategory"]


def test_loader_canonicalizes_raw_columns_when_requested(tmp_path):
    input_path = tmp_path / "transactions.csv"
    input_path.write_text("transaction_id,category,subcategory,amount,zip_code\n1,Paint,Interior,1200,03301\n")

    dataframe = load_transactions_csv(input_path, canonicalize_columns=True)

    assert list(dataframe.columns) == [
        "observation_id",
        "service_category",
        "sub_category",
        "cost_value",
        "zip_code",
    ]
    assert dataframe.loc[0, "observation_id"] == "1"
    assert dataframe.loc[0, "cost_value"] == 1200
    assert dataframe.loc[0, "zip_code"] == "03301"
    assert str(dataframe.dtypes["observation_id"]) == "string"
    assert str(dataframe.dtypes["zip_code"]) == "string"


def test_loader_canonicalization_allows_absent_mapped_columns(tmp_path):
    input_path = tmp_path / "transactions.csv"
    input_path.write_text("transaction_id,zip_code,amount\n1,03301,1200\n")

    dataframe = load_transactions_csv(input_path, canonicalize_columns=True)

    assert list(dataframe.columns) == ["observation_id", "zip_code", "cost_value"]
    assert isinstance(dataframe, pd.DataFrame)


def test_loader_can_normalize_blank_text_values_to_none(tmp_path):
    input_path = tmp_path / "transactions.csv"
    input_path.write_text("observation_id,zip_code,notes,amount\nobs_1,03301,,1200\n")

    dataframe = load_transactions_csv(input_path, blank_text_to_none=True)

    assert dataframe.loc[0, "observation_id"] == "obs_1"
    assert dataframe.loc[0, "zip_code"] == "03301"
    assert dataframe.loc[0, "notes"] is None
    assert dataframe.loc[0, "amount"] == 1200


def test_load_historical_transactions_xlsx_preserves_identifiers_and_parses_fields(tmp_path):
    input_path = tmp_path / "transactions.xlsx"
    pd.DataFrame(
        [
            {
                "observation_id": "001",
                "amount": "1200.50",
                "service_category": "Paint",
                "state": "FL",
                "county": "Sarasota",
                "zip_code": "03301",
                "transaction_date": "2023-01-02",
                "project_id": "010",
                "property_id": "020",
                "vendor_id": "030",
            }
        ]
    ).to_excel(input_path, sheet_name="historical_transactions", index=False)

    dataframe = load_historical_transactions_xlsx(input_path)

    assert dataframe.loc[0, "observation_id"] == "001"
    assert dataframe.loc[0, "zip_code"] == "03301"
    assert dataframe.loc[0, "project_id"] == "010"
    assert dataframe.loc[0, "amount"] == 1200.50
    assert dataframe.loc[0, "transaction_date"].isoformat() == "2023-01-02"
    assert str(dataframe.dtypes["zip_code"]) == "string"

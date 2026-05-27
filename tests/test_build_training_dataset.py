import pandas as pd
import pytest

from realbooks_cost_model.pipelines.build_training_dataset import (
    build_training_dataframe,
    build_training_dataset_from_csv,
)


def test_build_training_dataframe_cleans_validates_and_assigns_region():
    raw_df = pd.DataFrame(
        [
            {
                "transaction_id": "txn_1",
                "amount": 1200,
                "category": " Paint ",
                "state": "fl",
                "zip_code": "34205",
                "subcategory": " Interior ",
            },
            {
                "transaction_id": "txn_2",
                "amount": -50,
                "category": "Paint",
                "state": "FL",
                "zip_code": "34205",
            },
            {
                "transaction_id": "txn_3",
                "amount": None,
                "category": "Flooring",
                "state": "FL",
                "zip_code": "34205",
            },
        ]
    )

    training_df = build_training_dataframe(raw_df)

    assert list(training_df["transaction_id"]) == ["txn_1"]
    assert training_df.iloc[0]["category"] == "paint"
    assert training_df.iloc[0]["subcategory"] == "interior"
    assert training_df.iloc[0]["region_id"] == "FL_ZIP_34205"


def test_build_training_dataframe_fails_on_missing_required_field():
    raw_df = pd.DataFrame(
        [
            {
                "transaction_id": "txn_1",
                "amount": 1200,
                "category": "Paint",
            }
        ]
    )

    with pytest.raises(ValueError, match="Invalid transaction record"):
        build_training_dataframe(raw_df)


def test_build_training_dataset_from_csv_preserves_zip_codes_and_writes_output(tmp_path):
    input_path = tmp_path / "raw.csv"
    output_path = tmp_path / "processed.csv"
    input_path.write_text(
        "\n".join(
            [
                "transaction_id,amount,category,state,zip_code",
                "txn_1,850,Roofing,FL,03301",
            ]
        )
    )

    training_df = build_training_dataset_from_csv(input_path, output_path)
    written_df = pd.read_csv(output_path, dtype={"zip_code": "string", "region_id": "string"})

    assert training_df.iloc[0]["zip_code"] == "03301"
    assert training_df.iloc[0]["region_id"] == "FL_ZIP_03301"
    assert written_df.iloc[0]["region_id"] == "FL_ZIP_03301"

from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError

from realbooks_cost_model.data.loaders import load_transactions_csv
from realbooks_cost_model.data.schema import RehabTransaction
from realbooks_cost_model.external.cost_to_renovate import enforce_truth_eligible
from realbooks_cost_model.features.build_features import add_region_id, basic_cleaning


def build_training_dataframe(raw_df: pd.DataFrame) -> pd.DataFrame:
    """
    Build a cleaned, validated, region-assigned training dataframe.

    The pipeline intentionally stays small:
    1. Reject benchmark-only priors (e.g. Cost To Renovate) from training truth.
    2. Apply conservative cleaning.
    3. Validate rows against the provisional transaction schema.
    4. Add static `region_id`.
    """
    enforce_truth_eligible(raw_df, "training")
    cleaned = basic_cleaning(raw_df)
    validated = _validate_transactions(cleaned)

    return add_region_id(validated)


def build_training_dataset_from_csv(
    input_path: str | Path,
    output_path: str | Path | None = None,
) -> pd.DataFrame:
    """
    Load raw transaction CSV data and return a modeling dataframe.

    If `output_path` is provided, the processed dataframe is also written to CSV.
    """
    raw_df = load_transactions_csv(input_path)
    training_df = build_training_dataframe(raw_df)

    if output_path is not None:
        output_csv = Path(output_path)
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        training_df.to_csv(output_csv, index=False)

    return training_df


def _validate_transactions(df: pd.DataFrame) -> pd.DataFrame:
    records: list[dict[str, Any]] = []

    for row_number, row in enumerate(df.to_dict(orient="records"), start=2):
        payload = {key: _empty_to_none(value) for key, value in row.items()}

        try:
            transaction = RehabTransaction.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(f"Invalid transaction record at CSV row {row_number}: {exc}") from exc

        records.append(transaction.model_dump())

    return pd.DataFrame.from_records(records)


def _empty_to_none(value: Any) -> Any:
    if pd.isna(value):
        return None

    return value

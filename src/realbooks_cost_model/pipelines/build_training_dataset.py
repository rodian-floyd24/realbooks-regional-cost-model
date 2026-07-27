from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError

from realbooks_cost_model.data.loaders import load_transactions_csv
from realbooks_cost_model.data.schema import RehabTransaction
from realbooks_cost_model.external.source_catalog import assert_records_respect_catalog
from realbooks_cost_model.features.build_features import add_region_id, basic_cleaning


def build_training_dataframe(
    raw_df: pd.DataFrame,
    *,
    allow_synthetic_experiment_arm: bool = False,
) -> pd.DataFrame:
    """
    Build a cleaned, validated, region-assigned training dataframe.

    The pipeline intentionally stays small:
    1. Apply conservative cleaning.
    2. Validate rows against the provisional transaction schema.
    3. Add static `region_id`.
    4. If rows carry external-source provenance (a ``cost_role`` column),
       enforce the scope-first guardrail so non-observed roles (parcels, BLS
       wages/indices, benchmarks, market context, taxonomy) can never enter the
       training targets. Legacy receipt rows without a ``cost_role`` column are
       treated as observed transactions and pass unchanged.
    5. Reject ``source_type='synthetic'`` rows (ADR 0010). Synthetic scenario
       priors may enter training only through an explicit experiment arm
       (``allow_synthetic_experiment_arm=True``, as used by
       ``scripts/evaluate_synthetic_training_arms.py``) — never the default path.
    """
    _guard_synthetic_rows(raw_df, allow_synthetic_experiment_arm)
    _guard_training_targets(raw_df)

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


def _guard_synthetic_rows(df: pd.DataFrame, allow_synthetic_experiment_arm: bool) -> None:
    """Block synthetic scenario-prior rows from the default training path (ADR 0010).

    Checks every synthetic label the governed lanes stamp (``source_type``,
    ``model_role``), so a frame that lost one column is still caught by the
    other rather than passing wholesale as observed data.
    """
    synthetic_mask = pd.Series(False, index=df.index)
    if "source_type" in df.columns:
        source_type = df["source_type"].fillna("").astype(str).str.strip().str.lower()
        synthetic_mask |= source_type == "synthetic"
    if "model_role" in df.columns:
        model_role = df["model_role"].fillna("").astype(str).str.strip().str.lower()
        synthetic_mask |= model_role.str.startswith("synthetic_")
    n_synthetic = int(synthetic_mask.sum())
    if n_synthetic and not allow_synthetic_experiment_arm:
        raise ValueError(
            f"{n_synthetic} synthetic scenario-prior rows or empirical research "
            "rows in the training input. "
            "Synthetic rows are not eligible training observations (ADR 0010); "
            "pass allow_synthetic_experiment_arm=True only for an explicit, "
            "real-holdout-evaluated experiment arm."
        )


def _guard_training_targets(df: pd.DataFrame) -> None:
    """Reject ineligible cost roles when provenance is attached.

    No-op for legacy receipt datasets that have no ``cost_role`` column.
    """
    if "cost_role" not in df.columns:
        return
    records = [
        {key: _empty_to_none(value) for key, value in row.items()}
        for row in df.to_dict(orient="records")
    ]
    assert_records_respect_catalog(records)


def _empty_to_none(value: Any) -> Any:
    if pd.isna(value):
        return None

    return value

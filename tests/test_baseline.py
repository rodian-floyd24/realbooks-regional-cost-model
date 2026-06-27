"""Baseline regressor: runs under current sklearn, encodes unknowns, group-splits."""
import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.models.baseline import train_baseline_model


def _frame(n=60, with_sparse=False, with_group=True, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cats = ["materials", "labor", "permit"]
    rows = []
    for i in range(n):
        c = cats[i % 3]
        row = {
            "region_id": f"FL_ZIP_3423{i % 4}",
            "category": c,
            "amount": float(100 * (cats.index(c) + 1) * (1 + rng.normal(0, 0.1))),
        }
        if with_group:
            row["project_id"] = f"P{i % 10}"
        if with_sparse:
            row["subcategory"] = "drywall" if i % 10 == 0 else None  # ~10% populated
        rows.append(row)
    return pd.DataFrame(rows)


def test_returns_model_and_finite_metrics():
    model, metrics = train_baseline_model(_frame())
    # Regression guard for finding #6: mean_squared_error(squared=False) was removed
    # in scikit-learn 1.6; root_mean_squared_error must produce a finite RMSE.
    assert np.isfinite(metrics["rmse"]) and metrics["rmse"] >= 0
    assert metrics["mae"] >= 0
    assert metrics["n_train"] + metrics["n_test"] == metrics["n_input"]
    assert hasattr(model, "predict")


def test_sparse_optional_feature_is_encoded_not_dropped():
    df = _frame(with_sparse=True)  # subcategory ~90% missing
    _, metrics = train_baseline_model(df)
    assert metrics["n_dropped_missing_target"] == 0
    assert metrics["n_train"] + metrics["n_test"] == len(df)


def test_only_missing_target_rows_are_excluded():
    df = _frame()
    df.loc[df.index[:5], "amount"] = np.nan
    _, metrics = train_baseline_model(df)
    assert metrics["n_dropped_missing_target"] == 5
    assert metrics["n_train"] + metrics["n_test"] == len(df) - 5


def test_uses_grouped_split_when_group_key_present():
    _, metrics = train_baseline_model(_frame(with_group=True))
    assert metrics["split_strategy"] == "grouped_by_project_id"
    assert metrics["group_col"] == "project_id"


def test_falls_back_to_random_split_without_group_key():
    _, metrics = train_baseline_model(_frame(with_group=False))
    assert metrics["split_strategy"] == "random_no_group_key"
    assert metrics["group_col"] is None


def test_raises_when_no_feature_columns_present():
    with pytest.raises(ValueError):
        train_baseline_model(pd.DataFrame({"amount": [1.0] * 12}))

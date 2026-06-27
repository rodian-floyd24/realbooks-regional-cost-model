import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupShuffleSplit, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

UNKNOWN = "unknown"

# Columns that, when present, group correlated rows that must not straddle the
# train/test split (line items from the same project/property/vendor leak signal).
# The first available key wins; absent all of them we fall back to a random split.
GROUP_CANDIDATES = ["project_id", "property_id", "vendor"]

CANDIDATE_FEATURES = ["region_id", "category", "subcategory", "property_type"]


def train_baseline_model(
    df: pd.DataFrame,
    target_col: str = "amount",
) -> tuple[Pipeline, dict]:
    """
    Train a simple baseline rehab-cost regression model.

    This baseline intentionally uses a small feature set so the project can
    validate the full pipeline before adding complexity. Two integrity choices
    keep its metrics honest:

    * Missing categorical values are encoded as ``"unknown"`` rather than dropped,
      so a sparse optional column (e.g. ``subcategory``) can no longer silently
      delete otherwise valid rows. Only rows missing the *target* are excluded,
      and the count is reported in the returned metrics.
    * When a grouping key (``project_id`` → ``property_id`` → ``vendor``) is
      present, the train/test split holds whole groups out (``GroupShuffleSplit``)
      so correlated line items cannot appear on both sides and inflate the score.
      The chosen strategy is reported in the metrics.
    """
    available_features = [col for col in CANDIDATE_FEATURES if col in df.columns]

    if target_col not in df.columns:
        raise ValueError(f"Target column '{target_col}' not found.")

    if not available_features:
        raise ValueError("No available feature columns found for baseline model.")

    # Only the target is required; missing categoricals are encoded, not dropped.
    n_input = len(df)
    model_df = df[df[target_col].notna()].copy()
    n_dropped_missing_target = n_input - len(model_df)
    model_df[available_features] = model_df[available_features].fillna(UNKNOWN).astype(str)

    if len(model_df) < 10:
        raise ValueError("At least 10 valid records are required to train the baseline model.")

    X = model_df[available_features]
    y = model_df[target_col]

    X_train, X_test, y_train, y_test, split_strategy, group_col = _split(model_df, X, y)

    preprocessor = ColumnTransformer(
        transformers=[
            ("categorical", OneHotEncoder(handle_unknown="ignore"), available_features),
        ]
    )

    model = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            ("regressor", RandomForestRegressor(n_estimators=100, random_state=42)),
        ]
    )

    model.fit(X_train, y_train)

    preds = model.predict(X_test)

    metrics = {
        "n_input": n_input,
        "n_dropped_missing_target": n_dropped_missing_target,
        "n_train": len(X_train),
        "n_test": len(X_test),
        "split_strategy": split_strategy,
        "group_col": group_col,
        "mae": mean_absolute_error(y_test, preds),
        "rmse": root_mean_squared_error(y_test, preds),
        "r2": r2_score(y_test, preds),
    }

    return model, metrics


def _split(model_df: pd.DataFrame, X: pd.DataFrame, y: pd.Series):
    """Group-held-out split when a grouping key exists; else a random split."""
    group_col = next((c for c in GROUP_CANDIDATES if c in model_df.columns), None)

    if group_col is not None:
        groups = model_df[group_col].fillna(UNKNOWN).astype(str)
        if groups.nunique() >= 2:
            train_idx, test_idx = next(
                GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42).split(X, y, groups)
            )
            return (
                X.iloc[train_idx], X.iloc[test_idx],
                y.iloc[train_idx], y.iloc[test_idx],
                f"grouped_by_{group_col}", group_col,
            )

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.20, random_state=42)
    strategy = "random_single_group" if group_col is not None else "random_no_group_key"
    return X_train, X_test, y_train, y_test, strategy, group_col

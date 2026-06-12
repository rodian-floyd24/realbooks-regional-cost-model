"""Experimental, NON-CANONICAL black-box benchmark — not the MVP estimation path.

This module trains a ``RandomForestRegressor`` purely as an offline accuracy
benchmark to sanity-check the transparent estimators against. It is deliberately
not exported from ``models/__init__.py`` and must not be used to produce quoted
estimates: the project's canonical philosophy is transparent, auditable,
credibility-weighted fallback (see ``pricing.resolve_price_for_location`` and
``docs/archive/code-audit-and-refactor-plan.md``), not an opaque ensemble model. Keep
this fenced off so a RandomForest output is never mistaken for the MVP estimate.
"""

import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


def train_baseline_model(
    df: pd.DataFrame,
    target_col: str = "amount",
) -> tuple[Pipeline, dict]:
    """
    Train a simple baseline rehab-cost regression model.

    This baseline intentionally uses a small feature set so the project can
    validate the full pipeline before adding complexity.
    """
    candidate_features = [
        "region_id",
        "category",
        "subcategory",
        "property_type",
    ]

    available_features = [col for col in candidate_features if col in df.columns]

    if target_col not in df.columns:
        raise ValueError(f"Target column '{target_col}' not found.")

    if not available_features:
        raise ValueError("No available feature columns found for baseline model.")

    model_df = df[available_features + [target_col]].dropna()

    if len(model_df) < 10:
        raise ValueError("At least 10 valid records are required to train the baseline model.")

    X = model_df[available_features]
    y = model_df[target_col]

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=42,
    )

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
        "n_train": len(X_train),
        "n_test": len(X_test),
        "mae": mean_absolute_error(y_test, preds),
        "rmse": root_mean_squared_error(y_test, preds),
        "r2": r2_score(y_test, preds),
    }

    return model, metrics

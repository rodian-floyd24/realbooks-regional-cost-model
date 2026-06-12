from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, KFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeRegressor

from realbooks_cost_model.data.loaders import load_historical_transactions_xlsx


RANDOM_SEED = 42
SPARSE_K = 25
SUPPORT_CLASSES = (
    ("high support", 25, math.inf),
    ("medium support", 10, 25),
    ("low support", 3, 10),
    ("sparse", -math.inf, 3),
)

PREDICTOR_COLUMNS = [
    "service_category",
    "sub_category",
    "zip_code",
    "city",
    "county",
    "state",
    "metro_area",
    "region_zone_id",
    "cost_unit",
    "property_type",
]

LEAKAGE_REVIEW_ROWS = [
    ("amount", "target", "Response variable. Never use as a predictor."),
    ("service_category", "safe at prediction time", "Safe when user selects or scopes the work category before estimating."),
    ("sub_category", "safe at prediction time", "Safe if user-provided; sparse levels need fallback."),
    ("zip_code", "safe at prediction time", "Location-derived and needed for provisional region assignment."),
    ("city", "safe at prediction time", "Safe when known from property location."),
    ("county", "safe at prediction time", "Safe when known from property location."),
    ("state", "safe at prediction time", "Safe when known from property location."),
    ("metro_area", "safe at prediction time", "Safe if derived from location; avoid manual leakage."),
    ("region_zone_id", "safe at prediction time", "Safe if derived only from location using provisional mappings."),
    ("region_zone_name", "audit only", "Human-readable zone label; use ID in models if needed."),
    ("geo_assignment_method", "audit only", "Diagnostics for provisional mapping confidence, not a cost driver."),
    ("cost_unit", "possibly available at prediction time", "Use only when the quote workflow knows the unit basis."),
    ("property_type", "possibly available at prediction time", "Likely known for target properties, but verify workflow."),
    ("transaction_date", "possibly available at prediction time", "Use quote date/month carefully; one year is weak for trend estimation."),
    ("source_type", "potential leakage", "May encode how the record entered the dataset rather than cost formation."),
    ("vendor_id", "potential leakage", "Use only if vendor is known before prediction; otherwise it leaks procurement outcome."),
    ("project_id", "potential leakage", "Clusters records from the same job and can leak project identity."),
    ("property_id", "potential leakage", "Clusters records from the same property and can leak property-specific history."),
    ("notes", "audit only", "Raw notes must not enter deployable models or derived outputs."),
    ("notes_present", "audit only", "Privacy-safe audit flag, not a deployable cost feature."),
    ("observation_id", "audit only", "Record identifier only."),
]


@dataclass(frozen=True)
class EDAPaths:
    """Output paths for K5 statistical EDA artifacts."""

    reports_dir: Path
    figures_dir: Path
    tables_dir: Path
    profile_json: Path


def run_k5_eda(
    input_path: str | Path = "data/processed/k5_2023_historical_transactions_cleaned.csv",
    fallback_workbook: str | Path = "data/raw/K5_Investments_2023_historical_transactions.xlsx",
    reports_dir: str | Path = "reports",
) -> dict[str, Any]:
    """Run reproducible K5 statistical EDA and model-suitability analysis."""
    paths = _make_paths(reports_dir)
    df = load_k5_analysis_dataframe(input_path=input_path, fallback_workbook=fallback_workbook)
    df = prepare_analysis_fields(df)

    profile = build_data_profile(df)
    amount_stats = distribution_stats(df["amount"])
    log_amount_stats = distribution_stats(df["log_amount"])
    outliers = build_outlier_table(df)
    categorical_profile = build_categorical_profile(df)
    sparsity_tables = build_sparsity_tables(df)
    geographic_summary = build_geographic_summary(df)
    temporal_summary = build_temporal_summary(df)
    clustering_summary = build_clustering_summary(df)
    leakage_table = pd.DataFrame(LEAKAGE_REVIEW_ROWS, columns=["field", "classification", "reason"])

    baseline_results = evaluate_all_baselines(df)
    error_breakdowns = build_error_breakdowns(df)
    regression_results, residuals = evaluate_regression_diagnostics(df)
    interaction_results = evaluate_interactions(df)
    flexible_results = evaluate_flexible_models(df)
    interval_summary = build_interval_summary(df, residuals)
    recommendations = build_model_family_recommendations(
        profile=profile,
        amount_stats=amount_stats,
        log_amount_stats=log_amount_stats,
        baseline_results=baseline_results,
        regression_results=regression_results,
        flexible_results=flexible_results,
    )

    write_tables(
        paths=paths,
        profile=profile,
        amount_stats=amount_stats,
        log_amount_stats=log_amount_stats,
        outliers=outliers,
        categorical_profile=categorical_profile,
        sparsity_tables=sparsity_tables,
        geographic_summary=geographic_summary,
        temporal_summary=temporal_summary,
        clustering_summary=clustering_summary,
        leakage_table=leakage_table,
        baseline_results=baseline_results,
        error_breakdowns=error_breakdowns,
        regression_results=regression_results,
        interaction_results=interaction_results,
        flexible_results=flexible_results,
        interval_summary=interval_summary,
        recommendations=recommendations,
    )

    figure_paths = create_figures(df, residuals, paths.figures_dir)

    profile_payload = {
        "data_profile": profile,
        "amount_stats": amount_stats,
        "log1p_amount_stats": log_amount_stats,
        "baseline_results": baseline_results.to_dict(orient="records"),
        "regression_results": regression_results.to_dict(orient="records"),
        "flexible_model_results": flexible_results.to_dict(orient="records"),
        "figure_paths": [str(path) for path in figure_paths],
    }
    paths.profile_json.write_text(json.dumps(_json_safe(profile_payload), indent=2), encoding="utf-8")

    write_reports(
        df=df,
        paths=paths,
        profile=profile,
        amount_stats=amount_stats,
        log_amount_stats=log_amount_stats,
        outliers=outliers,
        categorical_profile=categorical_profile,
        sparsity_tables=sparsity_tables,
        geographic_summary=geographic_summary,
        temporal_summary=temporal_summary,
        clustering_summary=clustering_summary,
        leakage_table=leakage_table,
        baseline_results=baseline_results,
        error_breakdowns=error_breakdowns,
        regression_results=regression_results,
        interaction_results=interaction_results,
        flexible_results=flexible_results,
        interval_summary=interval_summary,
        recommendations=recommendations,
    )

    return profile_payload


def load_k5_analysis_dataframe(input_path: str | Path, fallback_workbook: str | Path) -> pd.DataFrame:
    """Load cleaned K5 CSV, falling back to the raw workbook if necessary."""
    csv_path = Path(input_path)
    if csv_path.exists():
        return pd.read_csv(csv_path, dtype=_analysis_dtypes())

    workbook_path = Path(fallback_workbook)
    if workbook_path.exists():
        return load_historical_transactions_xlsx(workbook_path)

    raise FileNotFoundError(f"Neither cleaned CSV nor fallback workbook exists: {csv_path}, {workbook_path}")


def prepare_analysis_fields(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize analysis-only fields without dropping rows."""
    prepared = df.copy()
    prepared["amount"] = pd.to_numeric(prepared["amount"], errors="coerce")
    prepared["log_amount"] = np.log1p(prepared["amount"].clip(lower=0))
    prepared["transaction_date"] = pd.to_datetime(prepared.get("transaction_date"), errors="coerce")
    prepared["transaction_month"] = prepared["transaction_date"].dt.to_period("M").astype("string")
    prepared["transaction_quarter"] = prepared["transaction_date"].dt.to_period("Q").astype("string")

    for column in set(PREDICTOR_COLUMNS + ["source_type", "vendor_id", "project_id", "property_id", "observation_id"]):
        if column in prepared.columns:
            prepared[column] = prepared[column].astype("string").fillna("<missing>")

    if "region_zone_id" not in prepared.columns:
        prepared["region_zone_id"] = "<missing>"
    if "geo_assignment_method" not in prepared.columns:
        prepared["geo_assignment_method"] = "<missing>"

    category_median = prepared.groupby("service_category")["amount"].transform("median")
    log_category_median = prepared.groupby("service_category")["log_amount"].transform("median")
    prepared["category_adjusted_residual"] = prepared["amount"] - category_median
    prepared["category_adjusted_log_residual"] = prepared["log_amount"] - log_category_median
    prepared["amount_quantile"] = pd.qcut(prepared["amount"], q=4, labels=["q1_low", "q2", "q3", "q4_high"], duplicates="drop")

    return prepared


def build_data_profile(df: pd.DataFrame) -> dict[str, Any]:
    """Build complete data integrity and profiling summary."""
    missing = {
        column: {
            "missing_count": int(df[column].isna().sum() + (df[column].astype("string").str.strip() == "").sum()),
            "missing_pct": float((df[column].isna().sum() / len(df)) * 100) if len(df) else 0.0,
            "dtype": str(df[column].dtype),
        }
        for column in df.columns
    }
    duplicate_ids = int(df["observation_id"].duplicated(keep=False).sum()) if "observation_id" in df.columns else 0
    duplicate_like_columns = [col for col in ["amount", "service_category", "sub_category", "zip_code", "transaction_date", "property_id", "vendor_id"] if col in df.columns]
    duplicate_like = int(df.duplicated(subset=duplicate_like_columns, keep=False).sum()) if duplicate_like_columns else 0
    dates = pd.to_datetime(df["transaction_date"], errors="coerce") if "transaction_date" in df.columns else pd.Series(dtype="datetime64[ns]")

    return {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "missingness": missing,
        "duplicate_observation_id_count": duplicate_ids,
        "duplicate_looking_transaction_count": duplicate_like,
        "date_range": {
            "min": dates.min().date().isoformat() if dates.notna().any() else None,
            "max": dates.max().date().isoformat() if dates.notna().any() else None,
        },
        "unique_counts": {
            column: int(df[column].nunique(dropna=True))
            for column in [
                "service_category",
                "sub_category",
                "zip_code",
                "city",
                "county",
                "vendor_id",
                "project_id",
                "property_id",
                "source_type",
                "cost_unit",
                "property_type",
            ]
            if column in df.columns
        },
        "flags": {
            "missing_amount": int(df["amount"].isna().sum()),
            "zero_amount": int((df["amount"] == 0).sum()),
            "negative_amount": int((df["amount"] < 0).sum()),
            "missing_zip": int(df["zip_code"].isna().sum()) if "zip_code" in df.columns else 0,
            "missing_category": int(df["service_category"].isna().sum()) if "service_category" in df.columns else 0,
            "missing_date": int(dates.isna().sum()) if len(dates) else 0,
            "invalid_zip": int((~df["zip_code"].astype("string").str.fullmatch(r"\d{5}", na=False)).sum()) if "zip_code" in df.columns else 0,
            "invalid_state": int((~df["state"].astype("string").str.fullmatch(r"[A-Z]{2}", na=False)).sum()) if "state" in df.columns else 0,
        },
    }


def distribution_stats(series: pd.Series) -> dict[str, float | int | None]:
    """Return robust distribution statistics for a numeric response."""
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return {}
    mean = float(values.mean())
    std = float(values.std(ddof=1))
    return {
        "count": int(values.count()),
        "total": float(values.sum()),
        "mean": mean,
        "median": float(values.median()),
        "std": std,
        "coefficient_of_variation": float(std / mean) if mean else None,
        "min": float(values.min()),
        "max": float(values.max()),
        "p05": float(values.quantile(0.05)),
        "p10": float(values.quantile(0.10)),
        "p25": float(values.quantile(0.25)),
        "p75": float(values.quantile(0.75)),
        "p90": float(values.quantile(0.90)),
        "p95": float(values.quantile(0.95)),
        "p99": float(values.quantile(0.99)),
        "skewness": float(values.skew()),
        "kurtosis": float(values.kurtosis()),
    }


def build_outlier_table(df: pd.DataFrame) -> pd.DataFrame:
    """Flag extreme high-cost transactions using multiple robust rules."""
    values = df["amount"]
    q1 = values.quantile(0.25)
    q3 = values.quantile(0.75)
    iqr = q3 - q1
    p99 = values.quantile(0.99)
    median = values.median()
    mad = (values - median).abs().median()
    robust_z = 0.6745 * (values - median) / mad if mad else pd.Series(np.zeros(len(df)), index=df.index)
    outliers = df.loc[
        (values > q3 + 1.5 * iqr) | (values >= p99) | (robust_z.abs() >= 3.5),
        ["observation_id", "amount", "service_category", "sub_category", "zip_code", "region_zone_id", "transaction_date"],
    ].copy()
    outliers["iqr_high_outlier"] = outliers["amount"] > q3 + 1.5 * iqr
    outliers["p99_or_above"] = outliers["amount"] >= p99
    outliers["robust_z"] = robust_z.loc[outliers.index].round(3)
    return outliers.sort_values("amount", ascending=False).reset_index(drop=True)


def build_categorical_profile(df: pd.DataFrame) -> pd.DataFrame:
    """Profile cardinality and sparse support for categorical predictors."""
    rows: list[dict[str, Any]] = []
    for column in _available_columns(
        df,
        [
            "service_category",
            "sub_category",
            "zip_code",
            "city",
            "county",
            "metro_area",
            "region_zone_id",
            "property_type",
            "cost_unit",
            "source_type",
            "vendor_id",
            "project_id",
            "property_id",
        ],
    ):
        counts = df[column].fillna("<missing>").value_counts()
        rows.append(
            {
                "column": column,
                "unique_levels": int(counts.size),
                "top_5_record_pct": float(counts.head(5).sum() / len(df) * 100),
                "levels_lt_2": int((counts < 2).sum()),
                "levels_lt_5": int((counts < 5).sum()),
                "levels_lt_10": int((counts < 10).sum()),
                "levels_lt_25": int((counts < 25).sum()),
                "top_20_levels": json.dumps(counts.head(20).astype(int).to_dict()),
                "bottom_20_levels": json.dumps(counts.tail(20).astype(int).to_dict()),
            }
        )
    return pd.DataFrame(rows)


def build_sparsity_tables(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Build requested categorical interaction support tables."""
    pairs = [
        ("service_category", "zip_code"),
        ("sub_category", "zip_code"),
        ("service_category", "county"),
        ("sub_category", "county"),
        ("service_category", "region_zone_id"),
        ("sub_category", "region_zone_id"),
        ("service_category", "property_type"),
        ("service_category", "cost_unit"),
    ]
    tables = {}
    for left, right in pairs:
        if left in df.columns and right in df.columns:
            table = _group_amount_summary(df, [left, right])
            tables[f"{left}_x_{right}"] = table
    return tables


def build_geographic_summary(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Summarize unadjusted and category-adjusted geographic signal."""
    summaries = {}
    for column in _available_columns(df, ["zip_code", "city", "county", "region_zone_id"]):
        table = (
            df.groupby(column, dropna=False)
            .agg(
                count=("amount", "size"),
                median_amount=("amount", "median"),
                mean_amount=("amount", "mean"),
                iqr_amount=("amount", lambda x: x.quantile(0.75) - x.quantile(0.25)),
                cv_amount=("amount", _cv),
                median_category_adjusted_residual=("category_adjusted_residual", "median"),
                median_category_adjusted_log_residual=("category_adjusted_log_residual", "median"),
            )
            .reset_index()
            .sort_values(["count", "median_amount"], ascending=[False, False])
        )
        table["support_class"] = table["count"].map(classify_support)
        summaries[column] = table
    return summaries


def build_temporal_summary(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Build monthly transaction volume, amount, category mix, and cluster summaries."""
    monthly = (
        df.groupby("transaction_month", dropna=False)
        .agg(
            transaction_count=("amount", "size"),
            total_amount=("amount", "sum"),
            median_amount=("amount", "median"),
            median_log_amount=("log_amount", "median"),
            unique_projects=("project_id", "nunique"),
            unique_vendors=("vendor_id", "nunique"),
            unique_properties=("property_id", "nunique"),
        )
        .reset_index()
    )
    category_mix = (
        df.groupby(["transaction_month", "service_category"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values(["transaction_month", "count"], ascending=[True, False])
    )
    return {"monthly_summary": monthly, "monthly_category_mix": category_mix}


def build_clustering_summary(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Analyze repeated observations by vendor, project, and property."""
    summaries = {}
    for column in _available_columns(df, ["vendor_id", "project_id", "property_id"]):
        table = (
            df.groupby(column, dropna=False)
            .agg(
                transaction_count=("amount", "size"),
                total_amount=("amount", "sum"),
                median_amount=("amount", "median"),
                category_count=("service_category", "nunique"),
            )
            .reset_index()
            .sort_values("transaction_count", ascending=False)
        )
        total = len(df)
        for n in [5, 10, 20]:
            table.attrs[f"top_{n}_concentration_pct"] = float(table.head(n)["transaction_count"].sum() / total * 100) if total else 0.0
        summaries[column] = table
    return summaries


def evaluate_all_baselines(df: pd.DataFrame) -> pd.DataFrame:
    """Evaluate median and credibility baselines with validation splits."""
    rows = []
    for split_name, train_idx, test_idx in validation_splits(df):
        train = df.loc[train_idx].copy()
        test = df.loc[test_idx].copy()
        for model_name in ["global_median", "service_category_median", "subcategory_median", "region_category_median", "credibility_weighted"]:
            pred = predict_baseline(train, test, model_name)
            rows.append({"model": model_name, "split": split_name, **metrics(test["amount"], pred)})
    return pd.DataFrame(rows).sort_values(["split", "mae"]).reset_index(drop=True)


def validation_splits(df: pd.DataFrame) -> Iterable[tuple[str, pd.Index, pd.Index]]:
    """Yield deterministic random, k-fold, and grouped validation splits."""
    train_idx, test_idx = train_test_split(df.index, test_size=0.2, random_state=RANDOM_SEED)
    yield "random_80_20", pd.Index(train_idx), pd.Index(test_idx)

    kfold = KFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    for fold, (train_pos, test_pos) in enumerate(kfold.split(df), start=1):
        yield f"kfold_5_fold_{fold}", df.index[train_pos], df.index[test_pos]

    for group_col in ["project_id", "property_id"]:
        if group_col not in df.columns:
            continue
        groups = df[group_col].fillna("<missing>")
        unique_groups = groups.nunique()
        if unique_groups < 2:
            continue
        splits = min(5, unique_groups)
        if splits < 2:
            continue
        group_kfold = GroupKFold(n_splits=splits)
        for fold, (train_pos, test_pos) in enumerate(group_kfold.split(df, groups=groups), start=1):
            yield f"group_{group_col}_fold_{fold}", df.index[train_pos], df.index[test_pos]


def predict_baseline(train: pd.DataFrame, test: pd.DataFrame, model_name: str, k: int = SPARSE_K) -> pd.Series:
    """Predict test rows using one of the requested exploratory baselines."""
    global_median = float(train["amount"].median())
    service_median = train.groupby("service_category")["amount"].median()
    service_count = train.groupby("service_category")["amount"].size()
    sub_median = train.groupby("sub_category")["amount"].median()
    sub_count = train.groupby("sub_category")["amount"].size()
    service_county = train.groupby(["service_category", "county"])["amount"].median()
    service_region = train.groupby(["service_category", "region_zone_id"])["amount"].agg(["median", "size"])

    predictions = []
    for _, row in test.iterrows():
        service = row.get("service_category")
        sub = row.get("sub_category")
        region = row.get("region_zone_id")
        county = row.get("county")
        service_pred = float(service_median.get(service, global_median))

        if model_name == "global_median":
            predictions.append(global_median)
        elif model_name == "service_category_median":
            predictions.append(service_pred)
        elif model_name == "subcategory_median":
            if sub in sub_count and sub_count[sub] >= k:
                predictions.append(float(sub_median[sub]))
            else:
                predictions.append(service_pred)
        elif model_name == "region_category_median":
            if (service, region) in service_region.index and service_region.loc[(service, region), "size"] >= k:
                predictions.append(float(service_region.loc[(service, region), "median"]))
            elif (service, county) in service_county.index:
                predictions.append(float(service_county.loc[(service, county)]))
            else:
                predictions.append(service_pred)
        elif model_name == "credibility_weighted":
            if (service, region) in service_region.index:
                n = float(service_region.loc[(service, region), "size"])
                local = float(service_region.loc[(service, region), "median"])
            else:
                n = 0.0
                local = service_pred
            z = n / (n + k)
            prior = service_pred if service in service_count else global_median
            predictions.append(z * local + (1 - z) * prior)
        else:
            raise ValueError(f"Unknown baseline model: {model_name}")

    return pd.Series(predictions, index=test.index)


def evaluate_regression_diagnostics(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Fit exploratory raw/log regression diagnostics with validation error."""
    feature_cols = _available_columns(df, ["service_category", "property_type", "cost_unit", "region_zone_id"])
    train_idx, test_idx = train_test_split(df.index, test_size=0.2, random_state=RANDOM_SEED)
    results = []
    residuals: dict[str, pd.DataFrame] = {}

    specs = [
        ("ols_raw_amount", LinearRegression(), "amount", False),
        ("ols_log1p_amount", LinearRegression(), "log_amount", True),
        ("ridge_log1p_amount", Ridge(alpha=1.0), "log_amount", True),
    ]

    for name, estimator, target, inverse_log in specs:
        pipe = regression_pipeline(feature_cols, estimator)
        train = df.loc[train_idx]
        test = df.loc[test_idx]
        pipe.fit(train[feature_cols], train[target])
        raw_pred = pipe.predict(test[feature_cols])
        pred_amount = np.expm1(raw_pred).clip(min=0) if inverse_log else raw_pred.clip(min=0)
        results.append({"model": name, "split": "random_80_20", **metrics(test["amount"], pred_amount)})

        fitted_train_raw = pipe.predict(train[feature_cols])
        fitted_amount = np.expm1(fitted_train_raw).clip(min=0) if inverse_log else fitted_train_raw.clip(min=0)
        residual_amount = train["amount"] - fitted_amount
        residual_model_scale = train[target] - fitted_train_raw
        residuals[name] = pd.DataFrame(
            {
                "observation_id": train["observation_id"].to_numpy(),
                "fitted_amount": fitted_amount,
                "residual_amount": residual_amount.to_numpy(),
                "fitted_model_scale": fitted_train_raw,
                "residual_model_scale": residual_model_scale.to_numpy(),
                "amount": train["amount"].to_numpy(),
                "service_category": train["service_category"].to_numpy(),
            },
            index=train.index,
        )

    gamma_note = pd.DataFrame(
        [
            {
                "model": "gamma_glm_log_link",
                "split": "not_run",
                "mae": np.nan,
                "median_absolute_error": np.nan,
                "rmse": np.nan,
                "rmsle": np.nan,
                "mape": np.nan,
                "smape": np.nan,
                "r2": np.nan,
                "note": "Deferred in script because this exploratory dataset includes very small amounts; log-scale ridge gives a comparable first diagnostic without adding GLM assumptions.",
            }
        ]
    )
    return pd.concat([pd.DataFrame(results), gamma_note], ignore_index=True), residuals


def evaluate_interactions(df: pd.DataFrame) -> pd.DataFrame:
    """Screen candidate interactions without overfitting sparse cells."""
    base_features = _available_columns(df, ["service_category", "property_type", "cost_unit", "region_zone_id"])
    interactions = [
        ("service_category", "region_zone_id"),
        ("service_category", "property_type"),
        ("service_category", "cost_unit"),
        ("sub_category", "region_zone_id"),
        ("property_type", "region_zone_id"),
    ]
    rows = []
    base_mae = _cv_regression_mae(df, base_features, "log_amount")
    for left, right in interactions:
        if left not in df.columns or right not in df.columns:
            continue
        interaction_col = f"{left}_x_{right}"
        counts = df.groupby([left, right]).size()
        sufficient_cells = int((counts >= 10).sum())
        sparse_cells = int((counts < 3).sum())
        interaction_df = df.copy()
        interaction_df[interaction_col] = interaction_df[left].astype(str) + "__" + interaction_df[right].astype(str)
        if sufficient_cells < 2:
            rows.append(
                {
                    "interaction": interaction_col,
                    "unique_cells": int(counts.size),
                    "sufficient_cells_ge_10": sufficient_cells,
                    "sparse_cells_lt_3": sparse_cells,
                    "base_cv_mae": base_mae,
                    "interaction_cv_mae": np.nan,
                    "material_improvement": False,
                    "decision": "defer; insufficient supported cells",
                }
            )
            continue
        interaction_mae = _cv_regression_mae(interaction_df, base_features + [interaction_col], "log_amount")
        rows.append(
            {
                "interaction": interaction_col,
                "unique_cells": int(counts.size),
                "sufficient_cells_ge_10": sufficient_cells,
                "sparse_cells_lt_3": sparse_cells,
                "base_cv_mae": base_mae,
                "interaction_cv_mae": interaction_mae,
                "material_improvement": bool(interaction_mae < base_mae * 0.98),
                "decision": "test next" if interaction_mae < base_mae * 0.98 else "do not add now",
            }
        )
    return pd.DataFrame(rows)


def evaluate_flexible_models(df: pd.DataFrame) -> pd.DataFrame:
    """Conservatively screen flexible models after baselines."""
    features = _available_columns(df, PREDICTOR_COLUMNS)
    models = {
        "decision_tree_depth_4": DecisionTreeRegressor(max_depth=4, min_samples_leaf=20, random_state=RANDOM_SEED),
        "random_forest_small": RandomForestRegressor(
            n_estimators=100,
            max_depth=8,
            min_samples_leaf=10,
            random_state=RANDOM_SEED,
            n_jobs=-1,
        ),
        "gradient_boosting_small": GradientBoostingRegressor(
            n_estimators=100,
            max_depth=2,
            learning_rate=0.05,
            random_state=RANDOM_SEED,
        ),
        "hist_gradient_boosting_small": HistGradientBoostingRegressor(
            max_iter=100,
            max_leaf_nodes=15,
            min_samples_leaf=20,
            learning_rate=0.05,
            random_state=RANDOM_SEED,
        ),
    }
    rows = []
    split_defs = []
    train_idx, test_idx = train_test_split(df.index, test_size=0.2, random_state=RANDOM_SEED)
    split_defs.append(("random_80_20", pd.Index(train_idx), pd.Index(test_idx)))

    if "property_id" in df.columns and df["property_id"].nunique() >= 2:
        groups = df["property_id"].fillna("<missing>")
        group_kfold = GroupKFold(n_splits=min(5, groups.nunique()))
        for fold, (train_pos, test_pos) in enumerate(group_kfold.split(df, groups=groups), start=1):
            split_defs.append((f"group_property_id_fold_{fold}", df.index[train_pos], df.index[test_pos]))

    for split_name, split_train_idx, split_test_idx in split_defs:
        for name, model in models.items():
            pipe = regression_pipeline(features, model)
            train = df.loc[split_train_idx]
            test = df.loc[split_test_idx]
            pipe.fit(train[features], train["log_amount"])
            train_pred = np.expm1(pipe.predict(train[features])).clip(min=0)
            test_pred = np.expm1(pipe.predict(test[features])).clip(min=0)
            train_mae = mean_absolute_error(train["amount"], train_pred)
            validation_mae = mean_absolute_error(test["amount"], test_pred)
            rows.append(
                {
                    "model": name,
                    "split": split_name,
                    "train_mae": train_mae,
                    "validation_mae": validation_mae,
                    "overfitting_gap_mae": validation_mae - train_mae,
                    **metrics(test["amount"], test_pred),
                }
            )
    return pd.DataFrame(rows).sort_values("validation_mae").reset_index(drop=True)


def build_error_breakdowns(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Build error summaries by category, geography, support, and amount quantile."""
    train_idx, test_idx = train_test_split(df.index, test_size=0.2, random_state=RANDOM_SEED)
    train = df.loc[train_idx].copy()
    test = df.loc[test_idx].copy()
    pred = predict_baseline(train, test, "region_category_median")
    scored = test.copy()
    scored["prediction"] = pred
    scored["absolute_error"] = (scored["amount"] - scored["prediction"]).abs()
    if "service_category_zip_count" in scored.columns:
        scored["support_class"] = scored["service_category_zip_count"].map(classify_support)
    else:
        scored["support_class"] = "unknown"

    breakdowns = {}
    for column in _available_columns(scored, ["service_category", "region_zone_id", "support_class", "amount_quantile"]):
        breakdowns[column] = (
            scored.groupby(column, dropna=False, observed=False)
            .agg(
                count=("absolute_error", "size"),
                mae=("absolute_error", "mean"),
                median_absolute_error=("absolute_error", "median"),
                median_amount=("amount", "median"),
            )
            .reset_index()
            .sort_values("mae", ascending=False)
        )
    return breakdowns


def build_interval_summary(df: pd.DataFrame, residuals: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Summarize empirical residual intervals for uncertainty planning."""
    residual_df = residuals.get("ols_log1p_amount")
    rows = []
    if residual_df is not None:
        merged = df.loc[residual_df.index, ["service_category", "region_zone_id"]].copy()
        merged["residual_model_scale"] = residual_df["residual_model_scale"]
        for group_cols, label in [(["service_category"], "service_category"), (["service_category", "region_zone_id"], "service_category_x_region_zone")]:
            table = (
                merged.groupby(group_cols)
                .agg(
                    count=("residual_model_scale", "size"),
                    p10_log_residual=("residual_model_scale", lambda x: x.quantile(0.10)),
                    p50_log_residual=("residual_model_scale", "median"),
                    p90_log_residual=("residual_model_scale", lambda x: x.quantile(0.90)),
                )
                .reset_index()
            )
            table["interval_level"] = label
            rows.extend(table.to_dict(orient="records"))
    return pd.DataFrame(rows)


def build_model_family_recommendations(
    profile: dict[str, Any],
    amount_stats: dict[str, Any],
    log_amount_stats: dict[str, Any],
    baseline_results: pd.DataFrame,
    regression_results: pd.DataFrame,
    flexible_results: pd.DataFrame,
) -> pd.DataFrame:
    """Create model-family recommendation table from EDA findings."""
    del profile, log_amount_stats, regression_results, flexible_results
    skewed = (amount_stats.get("skewness") or 0) > 2
    best_baseline = baseline_results.loc[baseline_results["split"].eq("random_80_20")].sort_values("mae").head(1)
    baseline_note = best_baseline.iloc[0]["model"] if not best_baseline.empty else "not evaluated"
    rows = [
        ("Rule-based median fallback model", 5, "high", "high", "low", "low", "empirical only", "low", "low", f"use now; best simple split baseline was {baseline_note}"),
        ("Credibility-weighted model", 5, "high", "high", "low", "medium", "empirical only", "low", "medium", "use now as MVP baseline with k = 25 engineering prior"),
        ("OLS on log amount", 3 if skewed else 4, "high", "medium", "low", "low", "residual intervals possible", "medium", "low", "test next for diagnostics, not as sole production model"),
        ("Gamma GLM with log link", 3, "medium", "medium", "low", "low", "model-based intervals possible", "medium", "medium", "test next if strictly positive response handling is settled"),
        ("Ridge or Elastic Net regression", 4, "medium", "medium", "low", "low", "residual or conformal intervals", "medium", "medium", "test next against credibility baseline"),
        ("Regression tree", 2, "medium", "low", "medium", "high", "weak without calibration", "high", "low", "defer except as interpretability benchmark"),
        ("Random forest", 2, "low", "low", "high", "high", "conformal intervals possible", "high", "medium", "experimental only until grouped validation proves generalization"),
        ("Gradient boosting", 2, "low", "low", "high", "high", "conformal intervals possible", "high", "medium", "experimental only; monitor overfitting gap"),
        ("Hierarchical or mixed-effects model", 3, "medium", "high", "medium", "medium", "partial-pooling intervals possible", "medium", "high", "defer until more periods and clearer grouping design"),
        ("Quantile or conformal prediction model", 4, "medium", "medium", "medium", "medium", "high", "medium", "medium", "test after baseline residuals are validated"),
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "model_family",
            "suitability_score_1_to_5",
            "interpretability",
            "robustness_to_sparse_data",
            "ability_to_handle_nonlinearities",
            "ability_to_handle_interactions",
            "ability_to_produce_uncertainty_intervals",
            "risk_of_overfitting",
            "implementation_difficulty",
            "recommendation",
        ],
    )


def write_tables(paths: EDAPaths, **tables: Any) -> None:
    """Write analysis tables to CSV files."""
    simple_tables = {
        "amount_distribution": pd.DataFrame([tables["amount_stats"]]),
        "log1p_amount_distribution": pd.DataFrame([tables["log_amount_stats"]]),
        "outlier_transactions": tables["outliers"],
        "categorical_predictor_profile": tables["categorical_profile"],
        "leakage_review": tables["leakage_table"],
        "baseline_model_diagnostics": tables["baseline_results"],
        "regression_diagnostics": tables["regression_results"],
        "interaction_screening": tables["interaction_results"],
        "flexible_model_screening": tables["flexible_results"],
        "interval_summary": tables["interval_summary"],
        "model_family_recommendations": tables["recommendations"],
    }
    for name, table in simple_tables.items():
        table.to_csv(paths.tables_dir / f"{name}.csv", index=False)

    pd.DataFrame(
        [
            {"column": column, **values}
            for column, values in tables["profile"]["missingness"].items()
        ]
    ).to_csv(paths.tables_dir / "missingness_profile.csv", index=False)
    pd.DataFrame([tables["profile"]["unique_counts"]]).to_csv(paths.tables_dir / "unique_counts.csv", index=False)

    for name, table in tables["sparsity_tables"].items():
        table.to_csv(paths.tables_dir / f"sparsity_{name}.csv", index=False)
    for name, table in tables["geographic_summary"].items():
        table.to_csv(paths.tables_dir / f"geographic_{name}_summary.csv", index=False)
    for name, table in tables["temporal_summary"].items():
        table.to_csv(paths.tables_dir / f"temporal_{name}.csv", index=False)
    for name, table in tables["clustering_summary"].items():
        table.to_csv(paths.tables_dir / f"cluster_{name}_summary.csv", index=False)
    for name, table in tables["error_breakdowns"].items():
        table.to_csv(paths.tables_dir / f"error_by_{name}.csv", index=False)


def create_figures(df: pd.DataFrame, residuals: dict[str, pd.DataFrame], figures_dir: Path) -> list[Path]:
    """Create requested diagnostic figures."""
    paths: list[Path] = []
    paths.append(_histogram(df["amount"], "Amount Distribution", "amount", figures_dir / "amount_histogram.png"))
    paths.append(_histogram(df["log_amount"], "log1p(Amount) Distribution", "log1p(amount)", figures_dir / "log1p_amount_histogram.png"))
    paths.append(_boxplot_by_category(df, "amount", "Amount by Service Category", figures_dir / "amount_by_service_category_boxplot.png"))
    paths.append(_boxplot_by_category(df, "log_amount", "log1p(Amount) by Service Category", figures_dir / "log1p_amount_by_service_category_boxplot.png"))
    paths.append(_ecdf(df["amount"], figures_dir / "amount_ecdf.png"))

    for model_name in ["ols_raw_amount", "ols_log1p_amount"]:
        if model_name in residuals:
            residual_df = residuals[model_name]
            paths.append(_residual_vs_fitted(residual_df, model_name, figures_dir / f"{model_name}_residual_vs_fitted.png"))
            paths.append(_qq_plot(residual_df["residual_model_scale"], f"{model_name} QQ Plot", figures_dir / f"{model_name}_qq_plot.png"))
            paths.append(_histogram(residual_df["residual_model_scale"], f"{model_name} Residual Histogram", "residual", figures_dir / f"{model_name}_residual_histogram.png"))
            paths.append(_scale_location(residual_df, model_name, figures_dir / f"{model_name}_scale_location.png"))

    monthly = df.groupby("transaction_month", dropna=False).agg(count=("amount", "size"), total=("amount", "sum"), median=("amount", "median")).reset_index()
    paths.append(_line_plot(monthly, "transaction_month", "count", "Monthly Transaction Count", figures_dir / "monthly_transaction_count.png"))
    paths.append(_line_plot(monthly, "transaction_month", "total", "Monthly Total Amount", figures_dir / "monthly_total_amount.png"))
    paths.append(_line_plot(monthly, "transaction_month", "median", "Monthly Median Amount", figures_dir / "monthly_median_amount.png"))
    paths.append(_category_mix_plot(df, figures_dir / "monthly_category_mix.png"))
    return paths


def write_reports(
    df: pd.DataFrame,
    paths: EDAPaths,
    profile: dict[str, Any],
    amount_stats: dict[str, Any],
    log_amount_stats: dict[str, Any],
    outliers: pd.DataFrame,
    categorical_profile: pd.DataFrame,
    sparsity_tables: dict[str, pd.DataFrame],
    geographic_summary: dict[str, pd.DataFrame],
    temporal_summary: dict[str, pd.DataFrame],
    clustering_summary: dict[str, pd.DataFrame],
    leakage_table: pd.DataFrame,
    baseline_results: pd.DataFrame,
    error_breakdowns: dict[str, pd.DataFrame],
    regression_results: pd.DataFrame,
    interaction_results: pd.DataFrame,
    flexible_results: pd.DataFrame,
    interval_summary: pd.DataFrame,
    recommendations: pd.DataFrame,
) -> None:
    """Write the four requested Markdown reports."""
    eda_report = render_eda_report(
        df,
        profile,
        amount_stats,
        log_amount_stats,
        outliers,
        categorical_profile,
        sparsity_tables,
        geographic_summary,
        temporal_summary,
        clustering_summary,
        regression_results,
        interaction_results,
        flexible_results,
        interval_summary,
    )
    (paths.reports_dir / "k5_historical_transactions_eda_report.md").write_text(eda_report, encoding="utf-8")

    (paths.reports_dir / "k5_feature_leakage_review.md").write_text(
        render_leakage_report(leakage_table),
        encoding="utf-8",
    )
    (paths.reports_dir / "k5_baseline_model_diagnostics.md").write_text(
        render_baseline_report(baseline_results, error_breakdowns, regression_results, flexible_results),
        encoding="utf-8",
    )
    (paths.reports_dir / "k5_model_suitability_recommendations.md").write_text(
        render_recommendation_report(recommendations, baseline_results, amount_stats),
        encoding="utf-8",
    )


def render_eda_report(
    df: pd.DataFrame,
    profile: dict[str, Any],
    amount_stats: dict[str, Any],
    log_amount_stats: dict[str, Any],
    outliers: pd.DataFrame,
    categorical_profile: pd.DataFrame,
    sparsity_tables: dict[str, pd.DataFrame],
    geographic_summary: dict[str, pd.DataFrame],
    temporal_summary: dict[str, pd.DataFrame],
    clustering_summary: dict[str, pd.DataFrame],
    regression_results: pd.DataFrame,
    interaction_results: pd.DataFrame,
    flexible_results: pd.DataFrame,
    interval_summary: pd.DataFrame,
) -> str:
    """Render main statistical EDA report."""
    del df
    raw_skew = amount_stats.get("skewness", 0) or 0
    raw_cv = amount_stats.get("coefficient_of_variation")
    log_skew = log_amount_stats.get("skewness", 0) or 0
    geo_zone = geographic_summary.get("region_zone_id", pd.DataFrame())
    supported_zones = int((geo_zone.get("count", pd.Series(dtype=int)) >= SPARSE_K).sum()) if not geo_zone.empty else 0
    zip_summary = geographic_summary.get("zip_code", pd.DataFrame())
    supported_zips = int((zip_summary.get("count", pd.Series(dtype=int)) >= SPARSE_K).sum()) if not zip_summary.empty else 0

    lines = [
        "# K5 Historical Transactions Statistical EDA",
        "",
        "## Statistical-Learning Problem Definition",
        "",
        "This is a supervised regression problem because the response variable is quantitative transaction cost.",
        "",
        "- Primary response: `amount`.",
        "- Alternative transformed response: `log1p(amount)`.",
        "- Candidate predictors: `service_category`, `sub_category`, `zip_code`, `city`, `county`, `state`, `metro_area`, `region_zone_id`, `cost_unit`, `property_type`, and date-derived month or quarter if justified.",
        "- Audit-only or restricted variables: `observation_id`, `notes`, `source_type`, `project_id`, `property_id`, and `vendor_id`.",
        "- Purpose: prediction and pricing support, not causal inference.",
        "- Unsupervised summaries are used only to inspect structure; the final modeling problem is supervised regression.",
        "",
        "## Data Integrity Profile",
        "",
        f"- Rows: {profile['row_count']}",
        f"- Columns: {profile['column_count']}",
        f"- Date range: {profile['date_range']['min']} to {profile['date_range']['max']}",
        f"- Duplicate observation ID rows: {profile['duplicate_observation_id_count']}",
        f"- Duplicate-looking transaction rows: {profile['duplicate_looking_transaction_count']}",
        f"- Unique counts: {_inline_dict(profile['unique_counts'])}",
        f"- Data quality flags: {_inline_dict(profile['flags'])}",
        "",
        "Detailed missingness and unique-count tables are saved under `reports/tables/`.",
        "",
        "## Response Distribution",
        "",
        f"- Raw amount mean / median: {amount_stats['mean']:.2f} / {amount_stats['median']:.2f}.",
        f"- Raw amount coefficient of variation: {raw_cv:.2f}.",
        f"- Raw amount skewness / kurtosis: {raw_skew:.2f} / {amount_stats['kurtosis']:.2f}.",
        f"- log1p amount skewness / kurtosis: {log_skew:.2f} / {log_amount_stats['kurtosis']:.2f}.",
        f"- Outlier table rows: {len(outliers)}.",
        "",
        "Raw dollar costs are right-skewed and have high dispersion. The log transform materially compresses the upper tail, so `log1p(amount)` is a more defensible response for regression diagnostics than raw-dollar OLS. Raw-dollar medians remain useful for fallback estimates because stakeholders interpret dollars directly.",
        "",
        "Figures saved: `amount_histogram.png`, `log1p_amount_histogram.png`, amount/log boxplots, ECDF, residual-vs-fitted plots, QQ plots, residual histograms, and scale-location plots.",
        "",
        "## Residual Diagnostics",
        "",
        "Raw-scale residual-vs-fitted diagnostics should be read for heteroscedasticity. A funnel shape indicates nonconstant variance and supports a variance-stabilizing transformation. The log-scale model is expected to reduce, not eliminate, this pattern because transactions still mix very different work scopes.",
        "",
        _markdown_table(regression_results, max_rows=10),
        "",
        "## Predictor Distribution and Sparsity",
        "",
        _markdown_table(categorical_profile[["column", "unique_levels", "top_5_record_pct", "levels_lt_2", "levels_lt_5", "levels_lt_10", "levels_lt_25"]], max_rows=20),
        "",
        f"ZIP-level high-support cells: {supported_zips}. Region-zone high-support cells: {supported_zones}. This supports regional/county pooling over pure ZIP-level prediction.",
        "",
        "Sparsity tables for service/subcategory crossed with ZIP, county, region zone, property type, and cost unit are saved under `reports/tables/`. Support classes use `k = 25` as an engineering credibility prior, not a learned actuarial parameter.",
        "",
        "## Geographic Signal",
        "",
        "Geographic summaries include unadjusted medians and category-adjusted residual medians by ZIP, city, county, and region zone. Category-adjusted residuals subtract the service-category median so geography is not mistaken for category mix.",
        "",
        _markdown_table(geo_zone.head(10), max_rows=10) if not geo_zone.empty else "No region-zone summary available.",
        "",
        "Geography appears potentially useful, but ZIP-level estimates are sparse and provisional zone assignment requires human review. County or region-zone pooling is more defensible for the current MVP.",
        "",
        "## Temporal Analysis",
        "",
        _markdown_table(temporal_summary["monthly_summary"], max_rows=15),
        "",
        "One year of data is not enough to estimate a durable time trend. Month or quarter can be retained for diagnostics, but temporal adjustment should remain outside the deployable model until more years are available.",
        "",
        "## Vendor, Project, and Property Clustering",
        "",
        _render_cluster_summary(clustering_summary),
        "",
        "Row-level random validation is optimistic when records from the same property or vendor appear in both train and validation sets. Grouped validation by property is feasible and should be preferred for model selection. `vendor_id` is diagnostic only unless the future workflow knows the vendor before estimating cost.",
        "",
        "## Interaction and Non-Additivity Screening",
        "",
        _markdown_table(interaction_results, max_rows=10),
        "",
        "Interactions may matter, especially category by region, but sparse cells make unrestricted interaction models risky. Add interactions only when cross-validated error improves materially and supported cells are sufficient.",
        "",
        "## Flexible Model Screening",
        "",
        _markdown_table(flexible_results, max_rows=10),
        "",
        "Flexible models are exploratory benchmarks only. They should not be selected solely on random split error because grouped validation can reveal cluster overfitting.",
        "",
        "## Uncertainty and Prediction Bands",
        "",
        f"Empirical interval rows generated: {len(interval_summary)}. Current sample size supports global or service-category residual bands better than fine region/category intervals. MVP outputs should eventually show low/expected/high estimates rather than only point predictions.",
        "",
        "## Required Limitation Language",
        "",
        LIMITATION_LANGUAGE,
        "",
    ]
    return "\n".join(lines)


def render_leakage_report(leakage_table: pd.DataFrame) -> str:
    """Render feature leakage review report."""
    return "\n".join(
        [
            "# K5 Feature Leakage Review",
            "",
            "This review classifies fields by whether they are safe for deployable prediction. Fields known only after procurement, accounting, or transaction capture are potential leakage even if they improve retrospective fit.",
            "",
            _markdown_table(leakage_table, max_rows=50),
            "",
            "Deployable MVP predictors should exclude `vendor_id`, `project_id`, `property_id`, `notes`, `source_type`, `observation_id`, `region_zone_name`, and `geo_assignment_method` unless the business workflow proves the field is known before the estimate is made and is not a proxy for post-outcome information.",
            "",
            "No causal interpretation should be attached to any predictive association.",
            "",
            LIMITATION_LANGUAGE,
            "",
        ]
    )


def render_baseline_report(
    baseline_results: pd.DataFrame,
    error_breakdowns: dict[str, pd.DataFrame],
    regression_results: pd.DataFrame,
    flexible_results: pd.DataFrame,
) -> str:
    """Render baseline and diagnostic model report."""
    random_baselines = baseline_results.loc[baseline_results["split"].eq("random_80_20")].sort_values("mae")
    return "\n".join(
        [
            "# K5 Baseline Model Diagnostics",
            "",
            "These are exploratory predictors only. They are evaluated with validation splits rather than training error alone and are not saved as production models.",
            "",
            "## Median and Credibility Baselines",
            "",
            _markdown_table(random_baselines, max_rows=10),
            "",
            "Full random, k-fold, and grouped validation diagnostics are saved to `reports/tables/baseline_model_diagnostics.csv`.",
            "",
            "## Error Breakdowns",
            "",
            "The region/category median baseline is also scored by service category, region zone, support class, and amount quantile. Full tables are saved as `reports/tables/error_by_*.csv`.",
            "",
            "### By Service Category",
            "",
            _markdown_table(error_breakdowns.get("service_category", pd.DataFrame()), max_rows=10),
            "",
            "### By Region Zone",
            "",
            _markdown_table(error_breakdowns.get("region_zone_id", pd.DataFrame()), max_rows=10),
            "",
            "## Regression Diagnostics",
            "",
            _markdown_table(regression_results, max_rows=10),
            "",
            "OLS on raw dollars is useful as a diagnostic but is not recommended as the primary response model when residual plots show nonconstant variance. Log-scale regression is more defensible for comparison.",
            "",
            "## Flexible Model Screening",
            "",
            _markdown_table(flexible_results, max_rows=10),
            "",
            "Tree-based models remain experimental until grouped validation is stable and overfitting gaps are acceptable.",
            "",
            LIMITATION_LANGUAGE,
            "",
        ]
    )


def render_recommendation_report(recommendations: pd.DataFrame, baseline_results: pd.DataFrame, amount_stats: dict[str, Any]) -> str:
    """Render model-family recommendation report."""
    best = baseline_results.loc[baseline_results["split"].eq("random_80_20")].sort_values("mae").head(1)
    best_text = f"{best.iloc[0]['model']} with MAE {best.iloc[0]['mae']:.2f}" if not best.empty else "not available"
    return "\n".join(
        [
            "# K5 Model Suitability Recommendations",
            "",
            f"Raw amount skewness is {amount_stats['skewness']:.2f}, so raw-dollar OLS is not the safest primary model family. The best random-split simple baseline was {best_text}.",
            "",
            "Recommended path:",
            "",
            "1. Use median fallback and credibility-weighted estimates as the first MVP baseline.",
            "2. Compare against log-scale regularized regression.",
            "3. Use tree-based models only as experimental benchmarks until grouped validation proves they generalize.",
            "4. Exclude `vendor_id`, `project_id`, `property_id`, and `notes` from deployable predictive models unless the workflow proves they are known before prediction.",
            "5. Add empirical residual or conformal uncertainty bands after the baseline is validated.",
            "6. Do not deploy a customer-facing pricing engine until prediction error is validated and reviewed by humans.",
            "",
            _markdown_table(recommendations, max_rows=20),
            "",
            LIMITATION_LANGUAGE,
            "",
        ]
    )


LIMITATION_LANGUAGE = (
    "The current analysis is exploratory. It does not train a production machine-learning model, "
    "does not infer causal cost drivers, does not validate final regional pricing zones, and does "
    "not create a customer-facing pricing engine. Any model recommendations are provisional and "
    "must be validated using out-of-sample prediction error, grouped validation where appropriate, "
    "and human review from people familiar with renovation pricing and RealBooks business requirements."
)


def regression_pipeline(feature_cols: list[str], estimator: Any) -> Pipeline:
    """Build a categorical regression pipeline."""
    categorical = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="constant", fill_value="<missing>")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    preprocessor = ColumnTransformer([("cat", categorical, feature_cols)], remainder="drop")
    return Pipeline([("preprocess", preprocessor), ("model", estimator)])


def metrics(y_true: Iterable[float], y_pred: Iterable[float]) -> dict[str, float]:
    """Compute requested predictive metrics."""
    actual = pd.Series(y_true, dtype=float).reset_index(drop=True)
    pred = pd.Series(y_pred, dtype=float).reset_index(drop=True).clip(lower=0)
    rmse = math.sqrt(mean_squared_error(actual, pred))
    rmsle = math.sqrt(mean_squared_error(np.log1p(actual.clip(lower=0)), np.log1p(pred.clip(lower=0))))
    nonzero = actual.abs() > 1e-9
    mape = float(((actual[nonzero] - pred[nonzero]).abs() / actual[nonzero].abs()).mean() * 100) if nonzero.any() else np.nan
    smape_denominator = (actual.abs() + pred.abs()).replace(0, np.nan)
    smape = float((2 * (actual - pred).abs() / smape_denominator).mean() * 100)
    return {
        "mae": float(mean_absolute_error(actual, pred)),
        "median_absolute_error": float((actual - pred).abs().median()),
        "rmse": float(rmse),
        "rmsle": float(rmsle),
        "mape": mape,
        "smape": smape,
        "r2": float(r2_score(actual, pred)),
    }


def classify_support(count: int | float) -> str:
    """Classify cell support using the MVP engineering prior k = 25."""
    if count >= 25:
        return "high support"
    if count >= 10:
        return "medium support"
    if count >= 3:
        return "low support"
    return "sparse"


def _group_amount_summary(df: pd.DataFrame, group_cols: list[str]) -> pd.DataFrame:
    table = (
        df.groupby(group_cols, dropna=False)
        .agg(
            count=("amount", "size"),
            mean_amount=("amount", "mean"),
            median_amount=("amount", "median"),
            std_amount=("amount", "std"),
            cv_amount=("amount", _cv),
            min_amount=("amount", "min"),
            max_amount=("amount", "max"),
        )
        .reset_index()
        .sort_values(["count", "median_amount"], ascending=[False, False])
    )
    table["credibility_support_class"] = table["count"].map(classify_support)
    return table


def _cv(series: pd.Series) -> float | None:
    mean = series.mean()
    if pd.isna(mean) or mean == 0:
        return None
    return float(series.std(ddof=1) / mean)


def _cv_regression_mae(df: pd.DataFrame, features: list[str], target: str) -> float:
    kfold = KFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    maes = []
    for train_pos, test_pos in kfold.split(df):
        train = df.iloc[train_pos]
        test = df.iloc[test_pos]
        pipe = regression_pipeline(features, Ridge(alpha=1.0))
        pipe.fit(train[features], train[target])
        pred = np.expm1(pipe.predict(test[features])).clip(min=0)
        maes.append(mean_absolute_error(test["amount"], pred))
    return float(np.mean(maes))


def _histogram(series: pd.Series, title: str, xlabel: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.hist(pd.to_numeric(series, errors="coerce").dropna(), bins=40, color="#4C78A8", edgecolor="white")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("count")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _boxplot_by_category(df: pd.DataFrame, value_col: str, title: str, path: Path) -> Path:
    top_categories = df["service_category"].value_counts().head(12).index
    data = [df.loc[df["service_category"] == category, value_col].dropna() for category in top_categories]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.boxplot(data, tick_labels=top_categories, showfliers=False)
    ax.set_title(title)
    ax.tick_params(axis="x", rotation=45, labelsize=8)
    ax.set_ylabel(value_col)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _ecdf(series: pd.Series, path: Path) -> Path:
    values = np.sort(pd.to_numeric(series, errors="coerce").dropna())
    y = np.arange(1, len(values) + 1) / len(values)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(values, y)
    ax.set_title("Empirical CDF of Amount")
    ax.set_xlabel("amount")
    ax.set_ylabel("cumulative probability")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _residual_vs_fitted(df: pd.DataFrame, title: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(df["fitted_amount"], df["residual_amount"], alpha=0.55, s=16)
    ax.axhline(0, color="black", linewidth=1)
    ax.set_title(f"{title}: Residuals vs Fitted")
    ax.set_xlabel("fitted amount")
    ax.set_ylabel("residual amount")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _qq_plot(residuals: pd.Series, title: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(6, 6))
    stats.probplot(pd.to_numeric(residuals, errors="coerce").dropna(), dist="norm", plot=ax)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _scale_location(df: pd.DataFrame, title: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(df["fitted_amount"], np.sqrt(np.abs(df["residual_amount"])), alpha=0.55, s=16)
    ax.set_title(f"{title}: Scale-Location")
    ax.set_xlabel("fitted amount")
    ax.set_ylabel("sqrt(abs(residual))")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _line_plot(df: pd.DataFrame, x: str, y: str, title: str, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(df[x].astype(str), df[y], marker="o")
    ax.set_title(title)
    ax.tick_params(axis="x", rotation=45)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _category_mix_plot(df: pd.DataFrame, path: Path) -> Path:
    top_categories = df["service_category"].value_counts().head(8).index
    mix = (
        df.loc[df["service_category"].isin(top_categories)]
        .groupby(["transaction_month", "service_category"])
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    fig, ax = plt.subplots(figsize=(10, 5))
    mix.plot(kind="bar", stacked=True, ax=ax)
    ax.set_title("Monthly Category Mix")
    ax.set_xlabel("month")
    ax.set_ylabel("transaction count")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _make_paths(reports_dir: str | Path) -> EDAPaths:
    reports = Path(reports_dir)
    figures = reports / "figures"
    tables = reports / "tables"
    for path in [reports, figures, tables]:
        path.mkdir(parents=True, exist_ok=True)
    return EDAPaths(reports_dir=reports, figures_dir=figures, tables_dir=tables, profile_json=reports / "k5_eda_profile.json")


def _analysis_dtypes() -> dict[str, str]:
    return {
        "observation_id": "string",
        "zip_code": "string",
        "project_id": "string",
        "property_id": "string",
        "vendor_id": "string",
    }


def _available_columns(df: pd.DataFrame, columns: list[str]) -> list[str]:
    return [column for column in columns if column in df.columns]


def _markdown_table(df: pd.DataFrame, max_rows: int = 10) -> str:
    if df.empty:
        return "_No rows._"
    view = df.head(max_rows).copy()
    for column in view.columns:
        if pd.api.types.is_float_dtype(view[column]):
            view[column] = view[column].map(lambda value: "" if pd.isna(value) else f"{value:.3f}")
    return view.to_markdown(index=False)


def _render_cluster_summary(clustering_summary: dict[str, pd.DataFrame]) -> str:
    blocks = []
    for column, table in clustering_summary.items():
        blocks.append(f"### {column}")
        blocks.append(f"- Unique IDs: {len(table)}")
        blocks.append(f"- Top 5 concentration: {table.attrs.get('top_5_concentration_pct', 0):.1f}%")
        blocks.append(f"- Top 10 concentration: {table.attrs.get('top_10_concentration_pct', 0):.1f}%")
        blocks.append(f"- Top 20 concentration: {table.attrs.get('top_20_concentration_pct', 0):.1f}%")
        blocks.append(_markdown_table(table.head(10), max_rows=10))
        blocks.append("")
    return "\n".join(blocks)


def _inline_dict(values: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in values.items())


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.integer, np.floating)):
        return value.item()
    if isinstance(value, (pd.Timestamp, pd.Period)):
        return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run K5 statistical EDA and model-suitability analysis.")
    parser.add_argument("--input", default="data/processed/k5_2023_historical_transactions_cleaned.csv")
    parser.add_argument("--fallback-workbook", default="data/raw/K5_Investments_2023_historical_transactions.xlsx")
    parser.add_argument("--reports-dir", default="reports")
    args = parser.parse_args(argv)
    payload = run_k5_eda(args.input, args.fallback_workbook, args.reports_dir)
    print(
        "K5 EDA complete: "
        f"rows={payload['data_profile']['row_count']}, "
        f"reports_dir={Path(args.reports_dir)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

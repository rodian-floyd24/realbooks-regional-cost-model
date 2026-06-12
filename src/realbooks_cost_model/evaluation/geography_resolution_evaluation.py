"""Evaluate geography layers as experimental pricing features."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.geo.candidate_pricing_zones import assign_candidate_pricing_zone
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


MODEL_SERVICE_CATEGORY = "service_category_median"
MODEL_ZIP = "zip_level_fallback"
MODEL_COUNTY = "county_fallback"
MODEL_CBSA = "cbsa_fallback"
MODEL_CANDIDATE_ZONE = "candidate_zone_model"
MODEL_COMBINED_FALLBACK = "combined_fallback_resolver"


@dataclass(frozen=True)
class GeographyEvaluationResult:
    """Evaluation tables and limitations for geography-feature validation."""

    metrics: pd.DataFrame
    fallback_distribution: pd.DataFrame
    limitations: tuple[str, ...] = field(default_factory=tuple)
    candidate_zone_answer: str = (
        "Candidate pricing zones remain experimental until they outperform the "
        "service-category median baseline out of sample."
    )


def evaluate_geography_models(
    df: pd.DataFrame,
    cost_col: str = "amount",
    category_col: str = "service_category",
    min_support: int = 5,
) -> GeographyEvaluationResult:
    """Compare baseline, official geography, and candidate-zone median models.

    The function is intentionally lightweight and deterministic. It uses a
    simple holdout split when enough rows exist and reports missing grouping
    fields as limitations rather than silently pretending those validations ran.
    """
    work = _prepare(df, cost_col, category_col)
    limitations = _grouping_limitations(work)
    if len(work) < 4:
        empty = pd.DataFrame(columns=["model_name", "mae", "median_absolute_error", "rmse", "mape", "support_count", "credibility_label"])
        return GeographyEvaluationResult(empty, pd.DataFrame(), (*limitations, "insufficient_rows_for_holdout"))

    train = work.iloc[: max(1, int(len(work) * 0.8))].copy()
    test = work.iloc[max(1, int(len(work) * 0.8)) :].copy()
    if test.empty:
        test = train.copy()

    model_specs = [
        (MODEL_SERVICE_CATEGORY, ["_category"]),
        (MODEL_ZIP, ["_category", "_zip"]),
        (MODEL_COUNTY, ["_category", "county"]),
        (MODEL_CBSA, ["_category", "cbsa_code"]),
        (MODEL_CANDIDATE_ZONE, ["_category", "_candidate_zone"]),
    ]
    rows: list[dict[str, Any]] = []
    distribution: list[dict[str, Any]] = []
    category_medians = train.groupby("_category")["_cost"].median().to_dict()
    global_median = float(train["_cost"].median())
    for model_name, columns in model_specs:
        pred, selected = _predict_grouped(train, test, columns, category_medians, global_median, min_support)
        rows.append(_metrics_row(model_name, test["_cost"].to_numpy(dtype=float), pred, selected.sum()))
        distribution.append({"model_name": model_name, "selected_rows": int(selected.sum()), "n_rows": int(len(test))})

    combined_pred, combined_level = _predict_combined(train, test, category_medians, global_median, min_support)
    rows.append(_metrics_row(MODEL_COMBINED_FALLBACK, test["_cost"].to_numpy(dtype=float), combined_pred, len(test)))
    level_counts = pd.Series(combined_level).value_counts().to_dict()
    for level, count in level_counts.items():
        distribution.append({"model_name": MODEL_COMBINED_FALLBACK, "fallback_level": level, "selected_rows": int(count), "n_rows": int(len(test))})

    metrics = pd.DataFrame(rows)
    answer = _candidate_zone_answer(metrics)
    return GeographyEvaluationResult(metrics, pd.DataFrame(distribution), tuple(limitations), answer)


def _prepare(df: pd.DataFrame, cost_col: str, category_col: str) -> pd.DataFrame:
    work = df.copy()
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work["_category"] = work[category_col].astype("string").str.strip().str.lower()
    work["_zip"] = work["zip_code"].map(_zip_or_none) if "zip_code" in work.columns else pd.NA
    work["_candidate_zone"] = work["_zip"].map(lambda z: _candidate_id(z) if pd.notna(z) else pd.NA)
    return work[work["_cost"].notna() & (work["_cost"] >= 0) & work["_category"].notna()].reset_index(drop=True)


def _grouping_limitations(df: pd.DataFrame) -> list[str]:
    limitations = []
    for column, label in [
        ("property_id", "property-held-out"),
        ("vendor", "vendor-held-out"),
        ("zip_code", "ZIP-held-out"),
        ("transaction_date", "time-held-out"),
    ]:
        if column not in df.columns:
            limitations.append(f"{label} validation unavailable: missing `{column}`.")
    return limitations


def _predict_grouped(
    train: pd.DataFrame,
    test: pd.DataFrame,
    columns: list[str],
    category_medians: dict[str, float],
    global_median: float,
    min_support: int,
) -> tuple[np.ndarray, np.ndarray]:
    available = [column for column in columns if column in train.columns]
    if len(available) != len(columns):
        fallback = np.array([category_medians.get(cat, global_median) for cat in test["_category"]], dtype=float)
        return fallback, np.zeros(len(test), dtype=bool)
    grouped = train.dropna(subset=available).groupby(available)["_cost"].agg(["median", "size"])
    predictions = []
    selected = []
    for _, row in test.iterrows():
        key = tuple(row[column] for column in available)
        key = key[0] if len(key) == 1 else key
        if key in grouped.index and int(grouped.loc[key, "size"]) >= min_support:
            predictions.append(float(grouped.loc[key, "median"]))
            selected.append(True)
        else:
            predictions.append(float(category_medians.get(row["_category"], global_median)))
            selected.append(False)
    return np.array(predictions, dtype=float), np.array(selected, dtype=bool)


def _predict_combined(
    train: pd.DataFrame,
    test: pd.DataFrame,
    category_medians: dict[str, float],
    global_median: float,
    min_support: int,
) -> tuple[np.ndarray, list[str]]:
    tiers = [
        ("zip", ["_category", "_zip"]),
        ("county", ["_category", "county"]),
        ("cbsa", ["_category", "cbsa_code"]),
        ("candidate_zone", ["_category", "_candidate_zone"]),
    ]
    grouped = {
        name: train.dropna(subset=[c for c in cols if c in train.columns]).groupby(cols)["_cost"].agg(["median", "size"])
        for name, cols in tiers
        if all(c in train.columns for c in cols)
    }
    predictions = []
    levels = []
    for _, row in test.iterrows():
        selected = False
        for name, cols in tiers:
            table = grouped.get(name)
            if table is None:
                continue
            key = tuple(row[column] for column in cols)
            key = key[0] if len(key) == 1 else key
            if key in table.index and int(table.loc[key, "size"]) >= min_support:
                predictions.append(float(table.loc[key, "median"]))
                levels.append(name)
                selected = True
                break
        if not selected:
            predictions.append(float(category_medians.get(row["_category"], global_median)))
            levels.append("service_category")
    return np.array(predictions, dtype=float), levels


def _metrics_row(model_name: str, actual: np.ndarray, predicted: np.ndarray, support_count: int) -> dict[str, Any]:
    errors = np.abs(actual - predicted)
    rmse = float(np.sqrt(np.mean((actual - predicted) ** 2)))
    denominator_ok = np.abs(actual) >= 1.0
    mape = float(np.mean(errors[denominator_ok] / np.abs(actual[denominator_ok])) * 100.0) if denominator_ok.any() else float("nan")
    return {
        "model_name": model_name,
        "mae": float(np.mean(errors)),
        "median_absolute_error": float(np.median(errors)),
        "rmse": rmse,
        "mape": mape,
        "support_count": int(support_count),
        "credibility_label": _credibility_label(support_count),
    }


def _candidate_zone_answer(metrics: pd.DataFrame) -> str:
    if metrics.empty:
        return "Candidate pricing zones remain experimental; evaluation did not run."
    values = metrics.set_index("model_name")["mae"].to_dict()
    candidate = values.get(MODEL_CANDIDATE_ZONE)
    baseline = values.get(MODEL_SERVICE_CATEGORY)
    if candidate is not None and baseline is not None and candidate < baseline:
        return "Candidate pricing zones improved in this run, but remain experimental pending evidence gates and review."
    return "Candidate pricing zones do not outperform the service-category median baseline in this run and remain experimental."


def _credibility_label(support_count: int) -> str:
    if support_count >= 25:
        return "high"
    if support_count >= 10:
        return "medium"
    if support_count > 0:
        return "low"
    return "none"


def _zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None


def _candidate_id(zip_code: Any) -> str | None:
    zone = assign_candidate_pricing_zone(zip_code)
    return zone.zone_id if zone is not None else None

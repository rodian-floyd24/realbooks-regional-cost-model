"""Governed cost estimators and held-out uncertainty calibration.

This module deliberately keeps two incompatible RealBooks targets separate:

* ``line_item``: the canonical K5/receipt-promoted billing events;
* ``project_task``: the older Aaron project/task records.

Both estimators are transparent medians selected against regularized and
boosted alternatives under property/project, vendor, and future-time holdouts.
External benchmarks never enter either target.  Prediction intervals are
asymmetric split-conformal bands on the log cost ratio, calibrated on rows the
point estimator did not fit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from realbooks_cost_model.evaluation import grouped_validation as gv


SEED = 42
COVERAGE_LEVEL = 0.90
# Matches the already-evaluated ``service_subcategory_median`` comparator in
# grouped_validation.py: a subcategory is used when it was seen in training;
# unseen cells fall back to category. Sparse support is exposed and confidence
# remains low below CONFIDENCE_SUPPORT_MIN.
SUBCATEGORY_MIN_SUPPORT = 1
CONDITIONAL_CALIBRATION_MIN = 50
CONFIDENCE_SUPPORT_MIN = 30
CELL_COVERAGE_MIN_N = 20
PROMOTION_COVERAGE_TOLERANCE = 0.07
MAX_CONDITIONAL_WIDTH_RATIO = 2.0

MODEL_CATEGORY = "category_median"
MODEL_SUBCATEGORY = "hierarchical_subcategory_median"
MODEL_CHANNEL = "hierarchical_subcategory_channel_median"
MODEL_RIDGE = "ridge_log"
MODEL_LIGHTGBM = "lightgbm_l1_log"


@dataclass(frozen=True)
class CellStat:
    median: float
    n: int
    vendor_backfill_n: int = 0


@dataclass
class HierarchicalMedianModel:
    """Median fallback model with optional subcategory and channel tiers."""

    category_col: str
    cost_col: str
    subcategory_col: str | None
    channel_col: str | None
    min_support: int
    global_stat: CellStat
    category_stats: dict[str, CellStat]
    subcategory_stats: dict[str, CellStat] = field(default_factory=dict)
    channel_stats: dict[str, CellStat] = field(default_factory=dict)


@dataclass(frozen=True)
class ConformalBounds:
    log_lower: float
    log_upper: float
    n: int
    alpha_lower: float

    @property
    def lower_factor(self) -> float:
        return float(np.exp(self.log_lower))

    @property
    def upper_factor(self) -> float:
        return float(np.exp(self.log_upper))

    @property
    def multiplicative_width(self) -> float:
        return self.upper_factor - self.lower_factor


@dataclass
class AsymmetricLogCalibrator:
    coverage_level: float
    global_bounds: ConformalBounds
    category_bounds: dict[str, ConformalBounds]
    conditional_min: int = CONDITIONAL_CALIBRATION_MIN

    def bounds_for(self, category: object) -> tuple[ConformalBounds, str]:
        key = _norm(category)
        if key in self.category_bounds:
            return self.category_bounds[key], "category"
        return self.global_bounds, "global"


@dataclass
class FinalEstimator:
    point_model: HierarchicalMedianModel
    calibrator: AsymmetricLogCalibrator
    n_point_fit: int
    n_calibration: int
    point_fit_end: str | None
    calibration_start: str | None
    calibration_end: str | None


def _norm(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip().lower()


def _key(*values: object) -> str:
    return "|".join(_norm(v) for v in values)


def _cell_stat(group: pd.DataFrame, cost_col: str, *, count_backfill: bool = False) -> CellStat:
    source = group.get("purchase_channel_source", pd.Series("", index=group.index))
    return CellStat(
        median=float(group[cost_col].median()),
        n=int(len(group)),
        vendor_backfill_n=(
            int(source.astype(str).eq("vendor_class_backfill").sum()) if count_backfill else 0
        ),
    )


def prepare_line_frame(
    transactions: pd.DataFrame,
    purchase_channels: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return the positive-cost canonical line-item frame with channel features.

    ``purchase_channels`` is the ADR-0011 backfill output.  Its values are
    features only; vendor identifiers never enter the estimator.
    """

    work = transactions.copy()
    if "amount" not in work or "service_category" not in work:
        raise ValueError("line-item data needs amount and service_category")
    source = work.get("source_type", pd.Series("", index=work.index)).astype(str)
    if source.str.contains("benchmark|synthetic", case=False, na=False).any():
        raise ValueError("benchmark/synthetic rows may not enter line-item labels")
    work["amount"] = pd.to_numeric(work["amount"], errors="coerce")
    work = work[work["amount"].gt(0)].copy()

    if purchase_channels is not None:
        if "observation_id" not in work or "observation_id" not in purchase_channels:
            raise ValueError("purchase-channel join needs observation_id")
        channel = purchase_channels[
            ["observation_id", "purchase_channel", "purchase_channel_source"]
        ].drop_duplicates("observation_id")
        work = work.merge(channel, on="observation_id", how="left", validate="one_to_one")
    if "purchase_channel" not in work:
        work["purchase_channel"] = "unknown"
    if "purchase_channel_source" not in work:
        work["purchase_channel_source"] = "not_available"
    work["purchase_channel"] = work["purchase_channel"].fillna("unknown").map(_norm)
    work["purchase_channel_source"] = work["purchase_channel_source"].fillna("not_available")
    work["service_category"] = work["service_category"].map(_norm)
    if "sub_category" not in work:
        work["sub_category"] = ""
    work["sub_category"] = work["sub_category"].map(_norm)
    work["_date"] = pd.to_datetime(
        work.get("canonical_event_date", work.get("transaction_date")), errors="coerce"
    )
    return work.reset_index(drop=True)


def prepare_project_frame(modeling: pd.DataFrame, raw: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return positive-cost legacy project/task rows, optionally with split keys."""

    work = modeling.copy()
    if "observed_cost" not in work or "item_category" not in work:
        raise ValueError("project-task data needs observed_cost and item_category")
    if raw is not None:
        keep = [c for c in ("transaction_id", "vendor_name", "location_city") if c in raw]
        if "transaction_id" in keep and "record_id" in work:
            work = work.merge(
                raw[keep].drop_duplicates("transaction_id"),
                left_on="record_id",
                right_on="transaction_id",
                how="left",
                validate="one_to_one",
            )
    work["observed_cost"] = pd.to_numeric(work["observed_cost"], errors="coerce")
    work = work[work["observed_cost"].gt(0)].copy()
    work["item_category"] = work["item_category"].map(_norm)
    if "item_name_raw" not in work:
        work["item_name_raw"] = ""
    work["item_name_raw"] = work["item_name_raw"].map(_norm)
    work["_date"] = pd.to_datetime(work.get("project_date"), errors="coerce")
    return work.reset_index(drop=True)


def fit_hierarchical_median(
    train: pd.DataFrame,
    *,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None = None,
    channel_col: str | None = None,
    min_support: int = SUBCATEGORY_MIN_SUPPORT,
) -> HierarchicalMedianModel:
    """Fit every median on the supplied training rows only."""

    if train.empty:
        raise ValueError("cannot fit an empty estimator")
    category_stats = {
        _norm(k): _cell_stat(g, cost_col) for k, g in train.groupby(category_col, dropna=False)
    }
    sub_stats: dict[str, CellStat] = {}
    channel_stats: dict[str, CellStat] = {}
    if subcategory_col:
        for values, group in train.groupby([category_col, subcategory_col], dropna=False):
            sub_stats[_key(*values)] = _cell_stat(group, cost_col)
    if subcategory_col and channel_col:
        for values, group in train.groupby(
            [category_col, subcategory_col, channel_col], dropna=False
        ):
            # Backfill provenance is load-bearing only at the channel tier. It
            # must not cap an otherwise vendor-blind category/subcategory point.
            channel_stats[_key(*values)] = _cell_stat(group, cost_col, count_backfill=True)
    return HierarchicalMedianModel(
        category_col=category_col,
        cost_col=cost_col,
        subcategory_col=subcategory_col,
        channel_col=channel_col,
        min_support=int(min_support),
        global_stat=_cell_stat(train, cost_col),
        category_stats=category_stats,
        subcategory_stats=sub_stats,
        channel_stats=channel_stats,
    )


def predict_hierarchical(model: HierarchicalMedianModel, frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for _, row in frame.iterrows():
        category = _norm(row.get(model.category_col))
        selected = model.category_stats.get(category, model.global_stat)
        level = "category" if category in model.category_stats else "global"
        selected_key = category if level == "category" else "__global__"

        sub = _norm(row.get(model.subcategory_col)) if model.subcategory_col else ""
        if model.subcategory_col and sub:
            sub_key = _key(category, sub)
            candidate = model.subcategory_stats.get(sub_key)
            if candidate is not None and candidate.n >= model.min_support:
                selected, level, selected_key = candidate, "subcategory", sub_key

        channel = _norm(row.get(model.channel_col)) if model.channel_col else ""
        if model.subcategory_col and model.channel_col:
            channel_key = _key(category, sub, channel)
            candidate = model.channel_stats.get(channel_key)
            if candidate is not None and candidate.n >= model.min_support:
                selected, level, selected_key = candidate, "subcategory_x_purchase_channel", channel_key

        rows.append(
            {
                "point_estimate": selected.median,
                "prediction_level": level,
                "prediction_key": selected_key,
                "support_count": selected.n,
                "vendor_backfill_support": selected.vendor_backfill_n,
            }
        )
    return pd.DataFrame(rows, index=frame.index)


def _signed_conformal_bounds(
    scores: Sequence[float], alpha_lower: float, coverage_level: float
) -> tuple[float, float]:
    values = np.sort(np.asarray(scores, dtype=float))
    values = values[np.isfinite(values)]
    if values.size < 2:
        raise ValueError("conformal calibration needs at least two residuals")
    alpha = 1.0 - coverage_level
    alpha_upper = alpha - alpha_lower
    n = values.size
    lower_rank = max(1, int(np.floor((n + 1) * alpha_lower)))
    upper_rank = min(n, int(np.ceil((n + 1) * (1.0 - alpha_upper))))
    return float(values[lower_rank - 1]), float(values[upper_rank - 1])


def _efficient_asymmetric_bounds(
    scores: Sequence[float], coverage_level: float
) -> ConformalBounds:
    """Choose tail allocation on calibration data only, minimizing band width."""

    alpha = 1.0 - coverage_level
    # Keep at least 1% miscoverage in each tail; the data choose the remaining
    # allocation before the untouched test set is scored.
    candidates = np.arange(0.01, alpha, 0.01)
    best: tuple[float, float, float, float] | None = None
    for alpha_lower in candidates:
        lower, upper = _signed_conformal_bounds(scores, float(alpha_lower), coverage_level)
        width = float(np.exp(upper) - np.exp(lower))
        candidate = (width, float(alpha_lower), lower, upper)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("coverage level leaves no valid tail allocation")
    _, alpha_lower, lower, upper = best
    return ConformalBounds(lower, upper, int(len(scores)), alpha_lower)


def fit_log_calibrator(
    calibration: pd.DataFrame,
    predictions: pd.DataFrame,
    *,
    category_col: str,
    cost_col: str,
    coverage_level: float = COVERAGE_LEVEL,
    conditional_min: int = CONDITIONAL_CALIBRATION_MIN,
) -> AsymmetricLogCalibrator:
    actual = pd.to_numeric(calibration[cost_col], errors="coerce").to_numpy(dtype=float)
    point = predictions["point_estimate"].to_numpy(dtype=float)
    if np.any(actual <= 0) or np.any(point <= 0):
        raise ValueError("log calibration requires positive actuals and points")
    score = np.log(actual / point)
    global_bounds = _efficient_asymmetric_bounds(score, coverage_level)
    category_bounds: dict[str, ConformalBounds] = {}
    work = pd.DataFrame({"category": calibration[category_col].map(_norm), "score": score})
    for category, group in work.groupby("category"):
        if len(group) < conditional_min:
            continue
        candidate = _efficient_asymmetric_bounds(group["score"].to_numpy(), coverage_level)
        # Reject spectacularly wider conditional cells.  Sparse heavy-tail cells
        # pool upward instead of producing a scientific-looking unusable range.
        if (
            candidate.multiplicative_width
            <= MAX_CONDITIONAL_WIDTH_RATIO * global_bounds.multiplicative_width
        ):
            category_bounds[str(category)] = candidate
    return AsymmetricLogCalibrator(
        coverage_level=coverage_level,
        global_bounds=global_bounds,
        category_bounds=category_bounds,
        conditional_min=conditional_min,
    )


def apply_calibrator(
    calibrator: AsymmetricLogCalibrator,
    frame: pd.DataFrame,
    predictions: pd.DataFrame,
    *,
    category_col: str,
) -> pd.DataFrame:
    out = predictions.copy()
    lows: list[float] = []
    highs: list[float] = []
    levels: list[str] = []
    calibration_n: list[int] = []
    alpha_lower: list[float] = []
    for category, point in zip(frame[category_col], out["point_estimate"]):
        bounds, level = calibrator.bounds_for(category)
        lows.append(max(0.0, float(point) * bounds.lower_factor))
        highs.append(float(point) * bounds.upper_factor)
        levels.append(level)
        calibration_n.append(bounds.n)
        alpha_lower.append(bounds.alpha_lower)
    out["interval_low"] = lows
    out["interval_high"] = highs
    out["interval_level"] = levels
    out["calibration_n"] = calibration_n
    out["calibration_alpha_lower"] = alpha_lower
    out["coverage_target"] = calibrator.coverage_level
    return out


def _time_three_way_split(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Chronological 60/20/20 split with equal dates kept on one side."""

    outer_train, test = gv.time_held_out_split(frame["_date"], 0.80)
    inner = frame.iloc[outer_train].reset_index()
    proper_local, calibration_local = gv.time_held_out_split(inner["_date"], 0.75)
    proper = inner.iloc[proper_local]["index"].to_numpy(dtype=int)
    calibration = inner.iloc[calibration_local]["index"].to_numpy(dtype=int)
    return proper, calibration, test


def _model_variant(
    train: pd.DataFrame,
    *,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None,
    channel_col: str | None,
    variant: str,
) -> HierarchicalMedianModel:
    return fit_hierarchical_median(
        train,
        category_col=category_col,
        cost_col=cost_col,
        subcategory_col=(subcategory_col if variant != MODEL_CATEGORY else None),
        channel_col=(channel_col if variant == MODEL_CHANNEL else None),
    )


def _point_metric_row(
    lane: str, mode: str, model_name: str, actual: np.ndarray, predicted: np.ndarray
) -> dict[str, object]:
    abs_error = np.abs(actual - predicted)
    return {
        "lane": lane,
        "mode": mode,
        "model_name": model_name,
        "n": int(actual.size),
        "mae": float(abs_error.mean()),
        "median_absolute_error": float(np.median(abs_error)),
        "log_mae": float(np.mean(np.abs(np.log(actual) - np.log(predicted)))),
        "signed_bias": float(np.mean(predicted - actual)),
        "underestimation_rate": float(np.mean(predicted < actual)),
    }


def evaluate_hierarchical_models(
    frame: pd.DataFrame,
    *,
    lane: str,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None,
    channel_col: str | None,
    group_modes: Iterable[tuple[str, str]],
) -> pd.DataFrame:
    """Evaluate category/subcategory/channel medians on hard splits."""

    variants = [MODEL_CATEGORY]
    if subcategory_col:
        variants.append(MODEL_SUBCATEGORY)
    if subcategory_col and channel_col:
        variants.append(MODEL_CHANNEL)
    rows: list[dict[str, object]] = []
    splits: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    for mode, group_col in group_modes:
        if group_col in frame and frame[group_col].notna().sum() > 1:
            splits[mode] = gv.grouped_kfold_indices(frame[group_col], 5, SEED)
    time_train, time_test = gv.time_held_out_split(frame["_date"], 0.75)
    splits[gv.MODE_TIME] = [(time_train, time_test)]

    for mode, mode_splits in splits.items():
        for variant in variants:
            actual_parts: list[np.ndarray] = []
            prediction_parts: list[np.ndarray] = []
            for train_idx, test_idx in mode_splits:
                model = _model_variant(
                    frame.iloc[train_idx],
                    category_col=category_col,
                    cost_col=cost_col,
                    subcategory_col=subcategory_col,
                    channel_col=channel_col,
                    variant=variant,
                )
                pred = predict_hierarchical(model, frame.iloc[test_idx])
                actual_parts.append(frame.iloc[test_idx][cost_col].to_numpy(dtype=float))
                prediction_parts.append(pred["point_estimate"].to_numpy(dtype=float))
            rows.append(
                _point_metric_row(
                    lane,
                    mode,
                    variant,
                    np.concatenate(actual_parts),
                    np.concatenate(prediction_parts),
                )
            )
    return pd.DataFrame(rows)


def _project_ml_pipeline(features: list[str], model_name: str) -> Pipeline:
    pre = ColumnTransformer(
        [("categorical", OneHotEncoder(handle_unknown="ignore", sparse_output=False, min_frequency=2), features)],
        remainder="drop",
    )
    if model_name == MODEL_RIDGE:
        model = Ridge(alpha=10.0)
    elif model_name == MODEL_LIGHTGBM:
        model = lgb.LGBMRegressor(
            objective="regression_l1",
            n_estimators=120,
            learning_rate=0.04,
            num_leaves=12,
            min_child_samples=30,
            random_state=SEED,
            verbosity=-1,
        )
    else:
        raise ValueError(model_name)
    return Pipeline([("pre", pre), ("model", model)])


def evaluate_project_ml(frame: pd.DataFrame) -> pd.DataFrame:
    """Screen Ridge and LightGBM on project/vendor/future holdouts."""

    work = frame.copy()
    work["year"] = work["_date"].dt.year.astype("Int64").astype(str)
    work["month"] = work["_date"].dt.month.astype("Int64").astype(str)
    features = [
        c
        for c in (
            "item_category",
            "item_name_raw",
            "zip_code",
            "state",
            "location_city",
            "year",
            "month",
        )
        if c in work
    ]
    for col in features:
        work[col] = work[col].fillna("unknown").astype(str)

    splits: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    for mode, group_col in (("project_held_out", "project_id"), (gv.MODE_VENDOR, "vendor_name")):
        if group_col in work:
            splits[mode] = gv.grouped_kfold_indices(work[group_col], 5, SEED)
    time_train, time_test = gv.time_held_out_split(work["_date"], 0.75)
    splits[gv.MODE_TIME] = [(time_train, time_test)]

    rows: list[dict[str, object]] = []
    for mode, mode_splits in splits.items():
        for model_name in (MODEL_RIDGE, MODEL_LIGHTGBM):
            actual_parts: list[np.ndarray] = []
            predicted_parts: list[np.ndarray] = []
            for train_idx, test_idx in mode_splits:
                pipe = _project_ml_pipeline(features, model_name)
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message="X does not have valid feature names.*",
                        category=UserWarning,
                    )
                    pipe.fit(
                        work.iloc[train_idx][features],
                        np.log(work.iloc[train_idx]["observed_cost"]),
                    )
                    pred = np.exp(pipe.predict(work.iloc[test_idx][features]))
                actual_parts.append(work.iloc[test_idx]["observed_cost"].to_numpy(dtype=float))
                predicted_parts.append(np.asarray(pred, dtype=float))
            rows.append(
                _point_metric_row(
                    "project_task",
                    mode,
                    model_name,
                    np.concatenate(actual_parts),
                    np.concatenate(predicted_parts),
                )
            )
    return pd.DataFrame(rows)


def _fit_backtest_fold(
    proper: pd.DataFrame,
    calibration: pd.DataFrame,
    test: pd.DataFrame,
    *,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None,
    channel_col: str | None,
) -> pd.DataFrame:
    model = fit_hierarchical_median(
        proper,
        category_col=category_col,
        cost_col=cost_col,
        subcategory_col=subcategory_col,
        channel_col=channel_col,
    )
    cal_pred = predict_hierarchical(model, calibration)
    calibrator = fit_log_calibrator(
        calibration, cal_pred, category_col=category_col, cost_col=cost_col
    )
    pred = predict_hierarchical(model, test)
    intervals = apply_calibrator(calibrator, test, pred, category_col=category_col)
    out = test[[category_col, cost_col]].reset_index(drop=True).copy()
    out = pd.concat([out, intervals.reset_index(drop=True)], axis=1)
    actual = out[cost_col].to_numpy(dtype=float)
    out["covered"] = actual >= out["interval_low"].to_numpy(dtype=float)
    out["covered"] &= actual <= out["interval_high"].to_numpy(dtype=float)
    out["interval_width"] = out["interval_high"] - out["interval_low"]
    return out


def backtest_intervals(
    frame: pd.DataFrame,
    *,
    lane: str,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None,
    channel_col: str | None,
    group_modes: Iterable[tuple[str, str]],
) -> pd.DataFrame:
    """Nested property/project/vendor and future-time interval backtests."""

    rows: list[pd.DataFrame] = []
    for mode, group_col in group_modes:
        if group_col not in frame:
            continue
        for fold_id, (outer_train_idx, test_idx) in enumerate(
            gv.grouped_kfold_indices(frame[group_col], 5, SEED)
        ):
            outer = frame.iloc[outer_train_idx].reset_index(drop=True)
            inner_train, inner_cal = gv.grouped_kfold_indices(
                outer[group_col], 4, SEED + fold_id
            )[0]
            result = _fit_backtest_fold(
                outer.iloc[inner_train],
                outer.iloc[inner_cal],
                frame.iloc[test_idx],
                category_col=category_col,
                cost_col=cost_col,
                subcategory_col=subcategory_col,
                channel_col=channel_col,
            )
            result["mode"] = mode
            rows.append(result)

    proper, calibration, test = _time_three_way_split(frame)
    time_result = _fit_backtest_fold(
        frame.iloc[proper],
        frame.iloc[calibration],
        frame.iloc[test],
        category_col=category_col,
        cost_col=cost_col,
        subcategory_col=subcategory_col,
        channel_col=channel_col,
    )
    time_result["mode"] = gv.MODE_TIME
    rows.append(time_result)
    residuals = pd.concat(rows, ignore_index=True)

    summary_rows: list[dict[str, object]] = []
    for mode, group in residuals.groupby("mode"):
        summary_rows.append(
            {
                "lane": lane,
                "mode": mode,
                "category": "__overall__",
                "n": int(len(group)),
                "coverage": float(group["covered"].mean()),
                "mean_width": float(group["interval_width"].mean()),
                "median_width": float(group["interval_width"].median()),
            }
        )
        for category, cell in group.groupby(category_col):
            summary_rows.append(
                {
                    "lane": lane,
                    "mode": mode,
                    "category": _norm(category),
                    "n": int(len(cell)),
                    "coverage": float(cell["covered"].mean()),
                    "mean_width": float(cell["interval_width"].mean()),
                    "median_width": float(cell["interval_width"].median()),
                }
            )
    return pd.DataFrame(summary_rows)


def fit_final_split_estimator(
    frame: pd.DataFrame,
    *,
    category_col: str,
    cost_col: str,
    subcategory_col: str | None,
    channel_col: str | None,
) -> FinalEstimator:
    """Use earlier 80% for point fitting and latest 20% for calibration.

    Every positive-cost label is used exactly once in the final artifact: as a
    point-fit row or a calibration row.  This preserves a genuine split-
    conformal boundary instead of refitting the point model on its calibrators.
    """

    fit_idx, calibration_idx = gv.time_held_out_split(frame["_date"], 0.80)
    point_fit = frame.iloc[fit_idx]
    calibration = frame.iloc[calibration_idx]
    model = fit_hierarchical_median(
        point_fit,
        category_col=category_col,
        cost_col=cost_col,
        subcategory_col=subcategory_col,
        channel_col=channel_col,
    )
    cal_pred = predict_hierarchical(model, calibration)
    calibrator = fit_log_calibrator(
        calibration, cal_pred, category_col=category_col, cost_col=cost_col
    )
    point_dates = point_fit["_date"].dropna()
    cal_dates = calibration["_date"].dropna()
    return FinalEstimator(
        point_model=model,
        calibrator=calibrator,
        n_point_fit=int(len(point_fit)),
        n_calibration=int(len(calibration)),
        point_fit_end=(point_dates.max().date().isoformat() if not point_dates.empty else None),
        calibration_start=(cal_dates.min().date().isoformat() if not cal_dates.empty else None),
        calibration_end=(cal_dates.max().date().isoformat() if not cal_dates.empty else None),
    )


def _category_confidence_lookup(interval_backtest: pd.DataFrame) -> dict[str, float]:
    judged = interval_backtest[
        (interval_backtest["category"] != "__overall__")
        & (interval_backtest["n"] >= CELL_COVERAGE_MIN_N)
    ]
    return judged.groupby("category")["coverage"].min().to_dict()


def estimate_requests(
    estimator: FinalEstimator,
    requests: pd.DataFrame,
    *,
    category_col: str,
    interval_backtest: pd.DataFrame,
) -> pd.DataFrame:
    """Serve batch planning estimates with evidence-derived confidence caps."""

    point = predict_hierarchical(estimator.point_model, requests)
    out = apply_calibrator(
        estimator.calibrator, requests, point, category_col=category_col
    ).reset_index(drop=True)
    result = requests.reset_index(drop=True).copy()
    result = pd.concat([result, out], axis=1)
    min_coverage = _category_confidence_lookup(interval_backtest)
    coverage_floor = COVERAGE_LEVEL - PROMOTION_COVERAGE_TOLERANCE
    confidence: list[str] = []
    reasons: list[str] = []
    manual_review: list[bool] = []
    for _, row in result.iterrows():
        category = _norm(row[category_col])
        support = int(row["support_count"])
        category_coverage = min_coverage.get(category)
        backfill = int(row["vendor_backfill_support"])
        interval_ratio = (
            float(row["interval_high"]) / max(float(row["point_estimate"]), 1e-9)
        )
        medium = (
            support >= CONFIDENCE_SUPPORT_MIN
            and category_coverage is not None
            and category_coverage >= coverage_floor
            and backfill == 0
        )
        confidence.append("medium" if medium else "low")
        parts = [f"support n={support}"]
        if category_coverage is None:
            parts.append("category backtest underpowered")
        else:
            parts.append(f"worst hard-split coverage={category_coverage:.3f}")
        if backfill:
            parts.append(f"{backfill} support rows use ADR-0011 vendor backfill")
        reasons.append("; ".join(parts))
        manual_review.append((not medium) or interval_ratio > 10.0)
    result["confidence"] = confidence
    result["confidence_reason"] = reasons
    result["manual_review_recommended"] = manual_review
    result["estimate_use_tier"] = np.where(
        result["confidence"].eq("medium"), "directional", "planning_only"
    )
    return result


def hard_split_promotion_summary(metrics: pd.DataFrame, candidate: str) -> dict[str, object]:
    """Evaluate the repo's 5% MAE bar against category median hard splits."""

    table = metrics.pivot(index="mode", columns="model_name", values="mae")
    usable = table.dropna(subset=[MODEL_CATEGORY, candidate])
    improvements = (usable[MODEL_CATEGORY] - usable[candidate]) / usable[MODEL_CATEGORY]
    return {
        "candidate": candidate,
        "hard_split_average_mae_improvement_pct": float(improvements.mean() * 100.0),
        "hard_splits_improved": int((improvements > 0).sum()),
        "hard_splits_total": int(len(improvements)),
        "clears_5pct_average_bar": bool(improvements.mean() >= 0.05),
    }

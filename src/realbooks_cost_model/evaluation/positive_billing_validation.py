"""Hard-holdout validation for the served positive-billing estimator.

All model fitting, shrinkage selection, and conformal calibration occur inside
the outer training partition.  Property and ZIP holdouts are grouped; the time
holdout trains only on earlier records.  ZIP results are diagnostic because the
book contains only seven observed ZIP codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing import interval_utility as iu


@dataclass(frozen=True)
class ValidationArtifacts:
    model_metrics: pd.DataFrame
    interval_metrics: pd.DataFrame
    fallback_metrics: pd.DataFrame
    source_sensitivity: pd.DataFrame
    evidence_tier_metrics: pd.DataFrame
    interval_utility_sensitivity: pd.DataFrame
    controlled_fallback_stress: pd.DataFrame


def _group_folds(frame: pd.DataFrame, column: str, n_folds: int = 5) -> list[tuple[np.ndarray, np.ndarray]]:
    if column not in frame or frame[column].dropna().nunique() < 2:
        return []
    values = frame[column].astype("string")
    unique = sorted(values.dropna().unique().tolist())
    buckets = [unique[i::min(n_folds, len(unique))] for i in range(min(n_folds, len(unique)))]
    idx = np.arange(len(frame))
    return [
        (idx[~values.isin(bucket).to_numpy()], idx[values.isin(bucket).to_numpy()])
        for bucket in buckets
        if values.isin(bucket).any() and (~values.isin(bucket)).any()
    ]


def hard_splits(frame: pd.DataFrame) -> dict[str, list[tuple[np.ndarray, np.ndarray]]]:
    """Return deployment-relevant outer splits; never random-row primary splits."""

    splits = {
        "property_held_out": _group_folds(frame, "property_id"),
        "zip_held_out_diagnostic": _group_folds(frame, "zip_code", n_folds=7),
    }
    train, test = pb._chronological_split(frame, 0.80)
    splits["future_time"] = [(train, test)] if len(train) and len(test) else []
    return {name: folds for name, folds in splits.items() if folds}


def _basic_point_predictions(
    train: pd.DataFrame,
    test: pd.DataFrame,
) -> dict[str, np.ndarray]:
    global_median = float(train["_cost"].median())
    global_pred = np.repeat(global_median, len(test))
    category = train.groupby("_category")["_cost"].median().to_dict()
    category_pred = np.asarray(
        [category.get(str(value), global_median) for value in test["_category"]], dtype=float
    )
    supported = (
        train.groupby(["_category", "_subcategory"])["_cost"]
        .agg(["median", "size"])
    )
    sub_pred: list[float] = []
    for cat, sub in test[["_category", "_subcategory"]].itertuples(index=False, name=None):
        key = (cat, sub)
        if key in supported.index and int(supported.loc[key, "size"]) >= 30:
            sub_pred.append(float(supported.loc[key, "median"]))
        else:
            sub_pred.append(float(category.get(str(cat), global_median)))
    strength = pb.select_shrinkage_strength(train)
    partial_model = pb.fit_point_model(train, strength)
    partial_pred, _ = pb.predict_point_model(partial_model, test)
    return {
        "global_median": global_pred,
        "service_category_median": category_pred,
        "subcategory_median_n30_fallback": np.asarray(sub_pred),
        "partial_pool_subcategory": partial_pred,
    }


def _metric_row(split: str, model: str, actual: np.ndarray, pred: np.ndarray, audit: pd.DataFrame) -> dict[str, Any]:
    error = pred - actual
    abs_error = np.abs(error)
    q90 = float(np.quantile(actual, 0.90))
    tail = actual >= q90
    dollars = actual.sum()
    properties = audit.get("property_id", pd.Series(dtype="object")).dropna().astype(str)
    return {
        "split": split,
        "model_name": model,
        "n": int(len(actual)),
        "mae": float(abs_error.mean()),
        "median_absolute_error": float(np.median(abs_error)),
        "log_mae": float(np.mean(np.abs(np.log(actual) - np.log(pred)))),
        "signed_bias": float(error.mean()),
        "underestimation_rate": float(np.mean(pred < actual)),
        "high_cost_tail_miss_rate": float(np.mean(pred[tail] < actual[tail])) if tail.any() else float("nan"),
        "unique_test_properties": int(properties.nunique()),
        "largest_test_observation_dollar_share": float(actual.max() / dollars) if dollars else 1.0,
        "test_top_decile_dollar_share": float(actual[tail].sum() / dollars) if dollars else 1.0,
        "model_version": pb.MODEL_VERSION,
        "calibration_version": pb.CALIBRATION_VERSION,
        "validation_version": pb.VALIDATION_VERSION,
    }


def evaluate_points(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for split, folds in hard_splits(frame).items():
        actual_parts: list[np.ndarray] = []
        audit_parts: list[pd.DataFrame] = []
        predictions: dict[str, list[np.ndarray]] = {}
        for train_idx, test_idx in folds:
            train, test = frame.iloc[train_idx], frame.iloc[test_idx]
            fold_predictions = _basic_point_predictions(train, test)
            actual_parts.append(test["_cost"].to_numpy(float))
            audit_parts.append(test)
            for name, values in fold_predictions.items():
                predictions.setdefault(name, []).append(values)
        actual = np.concatenate(actual_parts)
        audit = pd.concat(audit_parts, ignore_index=True)
        for name, parts in predictions.items():
            rows.append(_metric_row(split, name, actual, np.concatenate(parts), audit))
    return pd.DataFrame(rows).sort_values(["split", "model_name"]).reset_index(drop=True)


def _interval_rows(split: str, predictions: pd.DataFrame) -> list[dict[str, Any]]:
    work = predictions.copy()
    actual = work["actual"].to_numpy(float)
    q1, q9 = np.quantile(actual, [0.50, 0.90])
    work["cost_size"] = np.where(actual >= q9, "high_top_10pct", np.where(actual >= q1, "middle_40pct", "lower_50pct"))
    groups: list[tuple[str, str, pd.DataFrame]] = [("overall", "__overall__", work)]
    groups.extend(("fallback", str(key), group) for key, group in work.groupby("fallback"))
    groups.extend(("cost_size", str(key), group) for key, group in work.groupby("cost_size"))
    groups.extend(("category", str(key), group) for key, group in work.groupby("category") if len(group) >= 30)
    groups.extend(("subcategory", str(key), group) for key, group in work.groupby("subcategory") if key != pb.UNKNOWN_SUBCATEGORY and len(group) >= 30)
    rows: list[dict[str, Any]] = []
    for segment_type, segment, group in groups:
        covered = (group["actual"] >= group["low"]) & (group["actual"] <= group["high"])
        width = group["high"] - group["low"]
        relative = width / group["point"].abs().clip(lower=iu.INTERVAL_UTILITY_EPSILON)
        rows.append({
            "split": split,
            "segment_type": segment_type,
            "segment": segment,
            "n": int(len(group)),
            "coverage": float(covered.mean()),
            "mean_width": float(width.mean()),
            "median_width": float(width.median()),
            "median_relative_width": float(relative.median()),
            "p90_relative_width": float(relative.quantile(0.90)),
            "interval_utility_warning_rate": float(
                (relative > iu.INTERVAL_UTILITY_THRESHOLD).mean()
            ),
            "underestimation_rate": float((group["point"] < group["actual"]).mean()),
            "model_version": pb.MODEL_VERSION,
            "calibration_version": pb.CALIBRATION_VERSION,
            "validation_version": pb.VALIDATION_VERSION,
        })
    return rows


def _tier_metric_row(
    split: str,
    tier: str,
    group: pd.DataFrame,
    *,
    evaluation_kind: str,
) -> dict[str, Any]:
    actual = group["actual"].to_numpy(float)
    point = group["point"].to_numpy(float)
    absolute = np.abs(actual - point)
    tail_cut = float(np.quantile(actual, 0.90))
    tail = actual >= tail_cut
    width = group["high"] - group["low"]
    relative = width / group["point"].abs().clip(lower=iu.INTERVAL_UTILITY_EPSILON)
    covered = (group["actual"] >= group["low"]) & (group["actual"] <= group["high"])
    return {
        "evaluation_kind": evaluation_kind,
        "split": split,
        "evidence_tier": tier,
        "n": int(len(group)),
        "unique_properties": int(group["property_id"].dropna().astype(str).nunique()),
        "n_categories": int(group["category"].nunique()),
        "n_subcategories": int(group["subcategory"].nunique()),
        "mae": float(absolute.mean()),
        "median_absolute_error": float(np.median(absolute)),
        "underestimation_rate": float(np.mean(point < actual)),
        "high_cost_tail_miss_rate": float(np.mean(point[tail] < actual[tail])),
        "interval_coverage": float(covered.mean()),
        "mean_interval_width": float(width.mean()),
        "median_interval_width": float(width.median()),
        "median_relative_interval_width": float(relative.median()),
        "p90_relative_interval_width": float(relative.quantile(0.90)),
        "interval_utility_warning_rate": float(
            (relative > iu.INTERVAL_UTILITY_THRESHOLD).mean()
        ),
        "model_version": pb.MODEL_VERSION,
        "calibration_version": pb.CALIBRATION_VERSION,
        "validation_version": pb.VALIDATION_VERSION,
    }


def evaluate_intervals(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    interval_rows: list[dict[str, Any]] = []
    fallback_rows: list[dict[str, Any]] = []
    tier_rows: list[dict[str, Any]] = []
    utility_rows: list[dict[str, Any]] = []
    stress_rows: list[dict[str, Any]] = []
    for split, folds in hard_splits(frame).items():
        parts: list[pd.DataFrame] = []
        parent_stress_parts: list[pd.DataFrame] = []
        global_stress_parts: list[pd.DataFrame] = []
        for train_idx, test_idx in folds:
            train, test = frame.iloc[train_idx], frame.iloc[test_idx]
            estimator = pb.fit_positive_billing_estimator(
                train,
                data_snapshot_date=data_snapshot_date,
            )
            rows: list[dict[str, Any]] = []
            parent_stress: list[dict[str, Any]] = []
            global_stress: list[dict[str, Any]] = []
            for _, record in test.iterrows():
                prediction = estimator.predict(record["_category"], record["_subcategory"])
                base = {
                    "actual": float(record["_cost"]),
                    "category": record["_category"],
                    "subcategory": record["_subcategory"],
                    "property_id": record.get("property_id"),
                }
                rows.append({
                    **base,
                    "point": prediction.point_estimate,
                    "low": prediction.interval_low,
                    "high": prediction.interval_high,
                    "fallback": prediction.fallback_level,
                    "evidence_tier": prediction.evidence_tier.value,
                })
                parent = estimator.predict(record["_category"], None)
                parent_stress.append({
                    **base,
                    "point": parent.point_estimate,
                    "low": parent.interval_low,
                    "high": parent.interval_high,
                    "evidence_tier": parent.evidence_tier.value,
                })
                global_prediction = estimator.predict("__controlled_masked_category__", None)
                global_stress.append({
                    **base,
                    "point": global_prediction.point_estimate,
                    "low": global_prediction.interval_low,
                    "high": global_prediction.interval_high,
                    "evidence_tier": global_prediction.evidence_tier.value,
                })
            parts.append(pd.DataFrame(rows))
            parent_frame = pd.DataFrame(parent_stress)
            global_frame = pd.DataFrame(global_stress)
            parent_stress_parts.append(parent_frame)
            global_stress_parts.append(global_frame)
        pooled = pd.concat(parts, ignore_index=True)
        interval_rows.extend(_interval_rows(split, pooled))
        for fallback, group in pooled.groupby("fallback"):
            fallback_rows.append(_metric_row(split, str(fallback), group["actual"].to_numpy(float), group["point"].to_numpy(float), group))
        for tier, group in pooled.groupby("evidence_tier"):
            tier_rows.append(
                _tier_metric_row(
                    split,
                    str(tier),
                    group,
                    evaluation_kind="natural_outer_holdout",
                )
            )
        stress_rows.append(
            _tier_metric_row(
                split,
                pb.EvidenceTier.parent_category_fallback.value,
                pd.concat(parent_stress_parts, ignore_index=True),
                evaluation_kind="controlled_subcategory_masking_stress",
            )
        )
        stress_rows.append(
            _tier_metric_row(
                split,
                pb.EvidenceTier.global_fallback.value,
                pd.concat(global_stress_parts, ignore_index=True),
                evaluation_kind="controlled_category_masking_stress",
            )
        )
        relative = (pooled["high"] - pooled["low"]) / pooled["point"].abs().clip(
            lower=iu.INTERVAL_UTILITY_EPSILON
        )
        for threshold in (2.0, 3.0, 5.0):
            utility_rows.append({
                "split": split,
                "threshold": threshold,
                "n": int(len(pooled)),
                "warning_rate": float((relative > threshold).mean()),
                "threshold_version": iu.INTERVAL_UTILITY_THRESHOLD_VERSION,
                "model_version": pb.MODEL_VERSION,
                "calibration_version": pb.CALIBRATION_VERSION,
                "validation_version": pb.VALIDATION_VERSION,
            })
    return (
        pd.DataFrame(interval_rows),
        pd.DataFrame(fallback_rows),
        pd.DataFrame(tier_rows),
        pd.DataFrame(utility_rows),
        pd.DataFrame(stress_rows),
    )


def run_validation(raw: pd.DataFrame, *, data_snapshot_date: str = "unknown") -> ValidationArtifacts:
    full = pb.prepare_training_frame(raw)
    model_metrics = evaluate_points(full)
    (
        interval_metrics,
        fallback_metrics,
        tier_metrics,
        utility_sensitivity,
        controlled_stress,
    ) = evaluate_intervals(full, data_snapshot_date=data_snapshot_date)
    sensitivity_rows: list[pd.DataFrame] = []
    lanes = {"with_promoted_receipts": raw}
    if "source_type" in raw:
        lanes["without_promoted_receipts"] = raw[
            raw["source_type"].astype(str).str.lower() != "internal_realbooks"
        ]
    for lane, lane_frame in lanes.items():
        metrics = evaluate_points(pb.prepare_training_frame(lane_frame))
        metrics = metrics[metrics["model_name"].isin(["service_category_median", "partial_pool_subcategory"])].copy()
        metrics.insert(0, "lane", lane)
        sensitivity_rows.append(metrics)
    return ValidationArtifacts(
        model_metrics=model_metrics,
        interval_metrics=interval_metrics,
        fallback_metrics=fallback_metrics,
        source_sensitivity=pd.concat(sensitivity_rows, ignore_index=True),
        evidence_tier_metrics=tier_metrics,
        interval_utility_sensitivity=utility_sensitivity,
        controlled_fallback_stress=controlled_stress,
    )

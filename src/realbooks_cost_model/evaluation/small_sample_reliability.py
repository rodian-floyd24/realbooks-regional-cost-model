"""Small-sample reliability research for the governed billing estimator.

This module deliberately separates research diagnostics from production
serving.  Complete properties are the primary resampling unit.  Row-level
resampling is rejected because repeated billing events from one property are
not independent observations.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from time import perf_counter
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb


RESEARCH_SCHEMA_VERSION = "small-sample-reliability-research.v1"
RESEARCH_ARTIFACT_KIND = "research_only_not_service_loadable"
DEFAULT_SEED = 20_260_723
DEFAULT_BOOTSTRAP_REPLICATES = 200
TIER_CALIBRATION_MIN_ROWS = 30
TIER_CALIBRATION_MIN_PROPERTIES = 3
CATEGORY_SPECIFIC_MIN_ROWS = 50
CATEGORY_SPECIFIC_MIN_PROPERTIES = 5


@dataclass(frozen=True)
class ClusterBootstrapSample:
    """One complete-property bootstrap draw and its out-of-bag properties."""

    replicate: int
    sampled_properties: tuple[str, ...]
    sampled_row_positions: tuple[int, ...]
    out_of_bag_properties: tuple[str, ...]


def stable_cluster_id(value: Any) -> str:
    """Return a stable non-reversible identifier suitable for tracked reports."""

    return sha256(str(value).encode("utf-8")).hexdigest()[:12]


def assert_governed_resampling_unit(unit: str) -> None:
    """Reject invalid row-level inference explicitly."""

    normalized = str(unit).strip().lower()
    if normalized in {"row", "rows", "billing_event", "observation"}:
        raise ValueError(
            "REJECTED_INVALID_RESAMPLING_UNIT: use complete property clusters"
        )
    if normalized != "property":
        raise ValueError(f"unsupported governed resampling unit: {unit!r}")


def complete_property_splits(
    frame: pd.DataFrame,
) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Return deterministic leave-one-property-out positions."""

    assert_governed_resampling_unit("property")
    if "property_id" not in frame:
        raise ValueError("property_id is required for governed resampling")
    properties = frame["property_id"].astype("string")
    if properties.isna().any():
        raise ValueError("property_id must be complete for cluster inference")
    positions = np.arange(len(frame))
    return [
        (
            str(property_id),
            positions[(properties != property_id).to_numpy()],
            positions[(properties == property_id).to_numpy()],
        )
        for property_id in sorted(properties.unique().tolist())
    ]


def cluster_bootstrap_samples(
    frame: pd.DataFrame,
    *,
    n_replicates: int = DEFAULT_BOOTSTRAP_REPLICATES,
    seed: int = DEFAULT_SEED,
) -> list[ClusterBootstrapSample]:
    """Sample complete properties with replacement using deterministic seeds."""

    assert_governed_resampling_unit("property")
    if n_replicates < 1:
        raise ValueError("n_replicates must be positive")
    if "property_id" not in frame:
        raise ValueError("property_id is required for cluster bootstrap")
    groups = frame["property_id"].astype("string")
    if groups.isna().any():
        raise ValueError("property_id must be complete for cluster bootstrap")
    properties = np.asarray(sorted(groups.unique().tolist()), dtype=object)
    positions_by_property = {
        str(value): np.flatnonzero((groups == value).to_numpy())
        for value in properties
    }
    rng = np.random.default_rng(seed)
    samples: list[ClusterBootstrapSample] = []
    all_properties = set(map(str, properties))
    for replicate in range(n_replicates):
        sampled = tuple(
            map(str, rng.choice(properties, size=len(properties), replace=True).tolist())
        )
        sampled_positions = tuple(
            int(position)
            for property_id in sampled
            for position in positions_by_property[property_id]
        )
        samples.append(
            ClusterBootstrapSample(
                replicate=replicate,
                sampled_properties=sampled,
                sampled_row_positions=sampled_positions,
                out_of_bag_properties=tuple(sorted(all_properties.difference(sampled))),
            )
        )
    return samples


def resampling_unit_audit(frame: pd.DataFrame) -> pd.DataFrame:
    """Summarize dependence identifiers without exposing their raw values."""

    candidates: tuple[tuple[str, str, str], ...] = (
        ("property_id", "primary", "complete_property_cluster"),
        ("property_source_cohort", "secondary", "property_plus_source_sensitivity"),
        ("property_time_block", "secondary", "property_plus_time_sensitivity"),
        ("vendor_id", "diagnostic_only", "cross_property_vendor_dependence"),
        ("project_id", "blocked", "identity_missing"),
        ("source_type", "diagnostic_only", "source_cohort"),
        ("canonical_event_date", "diagnostic_only", "time"),
        ("service_category", "stratification_only", "controlled_scope"),
        ("sub_category", "stratification_only", "controlled_scope"),
        ("zip_code", "diagnostic_only", "seven_observed_zips"),
        ("metro_area", "diagnostic_only", "labels_need_normalization"),
    )
    work = frame.copy()
    if {"property_id", "source_type"}.issubset(work):
        work["property_source_cohort"] = (
            work["property_id"].astype("string")
            + "|"
            + work["source_type"].astype("string")
        )
    time_column = next(
        (
            name
            for name in ("time_block", "canonical_event_date", "transaction_date")
            if name in work
        ),
        None,
    )
    if "property_id" in work and time_column is not None:
        time_values = (
            work[time_column].astype("string")
            if time_column == "time_block"
            else pd.to_datetime(work[time_column], errors="coerce")
            .dt.to_period("Q")
            .astype("string")
        )
        work["property_time_block"] = (
            work["property_id"].astype("string") + "|" + time_values
        )
    rows: list[dict[str, Any]] = []
    for column, role, interpretation in candidates:
        if column not in work:
            rows.append(
                {
                    "unit": column,
                    "role": role,
                    "available_rows": 0,
                    "coverage": 0.0,
                    "unique_groups": 0,
                    "largest_group_row_share": np.nan,
                    "interpretation": interpretation,
                }
            )
            continue
        values = work[column].dropna().astype(str)
        counts = values.value_counts()
        rows.append(
            {
                "unit": column,
                "role": role,
                "available_rows": int(len(values)),
                "coverage": float(len(values) / len(work)) if len(work) else 0.0,
                "unique_groups": int(values.nunique()),
                "largest_group_row_share": (
                    float(counts.max() / len(work)) if len(counts) and len(work) else np.nan
                ),
                "interpretation": interpretation,
            }
        )
    rows.append(
        {
            "unit": "individual_row",
            "role": "rejected",
            "available_rows": int(len(work)),
            "coverage": 1.0 if len(work) else 0.0,
            "unique_groups": int(len(work)),
            "largest_group_row_share": float(1 / len(work)) if len(work) else np.nan,
            "interpretation": "REJECTED_INVALID_RESAMPLING_UNIT",
        }
    )
    return pd.DataFrame(rows)


def _point_predictions_with_strengths(
    model: pb.PointModel,
    frame: pd.DataFrame,
    category_strengths: Mapping[str, float],
) -> tuple[np.ndarray, list[str]]:
    predictions: list[float] = []
    tiers: list[str] = []
    for category, subcategory in frame[["_category", "_subcategory"]].itertuples(
        index=False, name=None
    ):
        category = str(category)
        subcategory = str(subcategory)
        parent = model.category_stats.get(category)
        if parent is None:
            predictions.append(model.global_median)
            tiers.append(pb.EvidenceTier.global_fallback.value)
            continue
        child = model.subcategory_stats.get(pb._subcategory_key(category, subcategory))
        if child is None or subcategory == pb.UNKNOWN_SUBCATEGORY:
            predictions.append(parent.median)
            tiers.append(pb.EvidenceTier.parent_category_fallback.value)
            continue
        strength = float(category_strengths.get(category, model.shrinkage_strength))
        weight = child.n_events / (child.n_events + strength)
        predictions.append(weight * child.median + (1.0 - weight) * parent.median)
        tiers.append(
            pb.EvidenceTier.supported_subcategory.value
            if child.n_events >= pb.SUPPORTED_SUBCATEGORY_MIN_EVENTS
            else pb.EvidenceTier.partially_pooled_subcategory.value
        )
    return np.asarray(predictions, dtype=float), tiers


def _select_shrinkage_fast(
    frame: pd.DataFrame,
    grid: Sequence[float] = pb.DEFAULT_SHRINKAGE_GRID,
) -> float:
    """Equivalent research selector that reuses fold support statistics."""

    candidates = tuple(float(value) for value in grid if float(value) > 0)
    if not candidates:
        raise ValueError("shrinkage grid has no positive candidates")
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    if "property_id" in frame:
        folds.extend(pb._grouped_folds(frame["property_id"], n_folds=3))
    time_train, time_test = pb._chronological_split(frame, 0.75)
    if len(time_train) and len(time_test):
        folds.append((time_train, time_test))
    if not folds:
        return candidates[0]
    losses = {strength: [] for strength in candidates}
    for train_idx, test_idx in folds:
        train = frame.iloc[train_idx]
        test = frame.iloc[test_idx]
        base = pb.fit_point_model(train, candidates[0])
        actual = test["_cost"].to_numpy(float)
        for strength in candidates:
            predicted, _ = pb.predict_point_model(
                replace(base, shrinkage_strength=strength), test
            )
            losses[strength].append(float(np.mean(np.abs(actual - predicted))))
    return min(
        candidates,
        key=lambda strength: (float(np.mean(losses[strength])), strength),
    )


def _fit_estimator_fast(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
) -> pb.PositiveBillingEstimator:
    """Refit the exact incumbent specification while caching support statistics."""

    work = pb.prepare_training_frame(frame)
    point_idx, calibration_idx = pb._chronological_split(work, 0.80)
    point_fit = work.iloc[point_idx].reset_index(drop=True)
    calibration = work.iloc[calibration_idx].reset_index(drop=True)
    if len(point_fit) < 2 or len(calibration) < 2:
        raise ValueError("insufficient rows for point-fit/calibration separation")
    strength = _select_shrinkage_fast(point_fit)
    point_model = pb.fit_point_model(point_fit, strength)
    calibrator = pb.fit_calibrator(point_model, calibration)
    global_range, category_ranges, subcategory_ranges = pb._historical_ranges(work)
    point_dates = point_fit["_date"].dropna()
    calibration_dates = calibration["_date"].dropna()
    estimator = pb.PositiveBillingEstimator(
        point_model=point_model,
        calibrator=calibrator,
        historical_category_ranges=category_ranges,
        historical_subcategory_ranges=subcategory_ranges,
        historical_global_range=global_range,
        n_point_fit=int(len(point_fit)),
        n_calibration=int(len(calibration)),
        point_fit_end=(
            point_dates.max().date().isoformat() if not point_dates.empty else None
        ),
        calibration_start=(
            calibration_dates.min().date().isoformat()
            if not calibration_dates.empty
            else None
        ),
        calibration_end=(
            calibration_dates.max().date().isoformat()
            if not calibration_dates.empty
            else None
        ),
        data_snapshot_date=str(data_snapshot_date),
    )
    estimator.artifact_id = estimator.to_dict()["artifact_id"]
    return estimator


def select_category_specific_strengths(
    frame: pd.DataFrame,
    *,
    grid: Sequence[float] = pb.DEFAULT_SHRINKAGE_GRID,
) -> tuple[float, dict[str, float], pd.DataFrame]:
    """Select strongly gated category-specific pooling inside one training set."""

    global_strength = _select_shrinkage_fast(frame, grid)
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    if "property_id" in frame:
        folds.extend(pb._grouped_folds(frame["property_id"], n_folds=3))
    time_train, time_test = pb._chronological_split(frame, 0.75)
    if len(time_train) and len(time_test):
        folds.append((time_train, time_test))
    candidates = tuple(float(value) for value in grid if float(value) > 0)
    # Fit each fold/strength combination once.  The same held-out predictions
    # are then scored by category, avoiding scientifically redundant refits.
    losses: list[pd.DataFrame] = []
    for fold_id, (train_idx, test_idx) in enumerate(folds):
        train = frame.iloc[train_idx]
        test = frame.iloc[test_idx]
        actual = test["_cost"].to_numpy(float)
        base = pb.fit_point_model(train, candidates[0])
        for strength in candidates:
            model = replace(base, shrinkage_strength=strength)
            predicted, _ = pb.predict_point_model(model, test)
            losses.append(
                pd.DataFrame(
                    {
                        "fold_id": fold_id,
                        "category": test["_category"].astype(str).to_numpy(),
                        "strength": strength,
                        "absolute_error": np.abs(actual - predicted),
                    }
                )
            )
    loss_frame = (
        pd.concat(losses, ignore_index=True)
        if losses
        else pd.DataFrame(
            columns=("fold_id", "category", "strength", "absolute_error")
        )
    )
    rows: list[dict[str, Any]] = []
    strengths: dict[str, float] = {}
    for category, category_frame in frame.groupby("_category"):
        category = str(category)
        n_rows = int(len(category_frame))
        n_properties = int(
            category_frame.get("property_id", pd.Series(dtype="object"))
            .dropna()
            .astype(str)
            .nunique()
        )
        eligible = (
            n_rows >= CATEGORY_SPECIFIC_MIN_ROWS
            and n_properties >= CATEGORY_SPECIFIC_MIN_PROPERTIES
            and bool(folds)
        )
        category_losses = loss_frame[loss_frame["category"].eq(category)]
        valid = (
            category_losses.groupby("strength")["absolute_error"].mean().to_dict()
            if eligible and not category_losses.empty
            else {}
        )
        selected = min(valid, key=lambda value: (valid[value], value)) if valid else global_strength
        strengths[category] = float(selected)
        rows.append(
            {
                "service_category": category,
                "n_rows": n_rows,
                "n_properties": n_properties,
                "eligible": bool(eligible and valid),
                "selected_strength": float(selected),
                "global_strength": float(global_strength),
                "selection_loss": valid.get(float(selected), np.nan),
                "fallback_reason": (
                    ""
                    if eligible and valid
                    else "insufficient rows/properties or validation support; global k retained"
                ),
            }
        )
    return float(global_strength), strengths, pd.DataFrame(rows)


def _category_baseline(
    model: pb.PointModel, frame: pd.DataFrame
) -> np.ndarray:
    return np.asarray(
        [
            model.category_stats.get(str(value), model.global_support).median
            for value in frame["_category"]
        ],
        dtype=float,
    )


def _metric_values(
    actual: np.ndarray,
    point: np.ndarray,
    *,
    low: np.ndarray | None = None,
    high: np.ndarray | None = None,
) -> dict[str, float]:
    absolute = np.abs(actual - point)
    tail_cut = float(np.quantile(actual, 0.90))
    tail = actual >= tail_cut
    values: dict[str, float] = {
        "mae": float(np.mean(absolute)),
        "median_absolute_error": float(np.median(absolute)),
        "log_mae": float(np.mean(np.abs(np.log(actual) - np.log(point)))),
        "signed_bias": float(np.mean(point - actual)),
        "underestimation_rate": float(np.mean(point < actual)),
        "high_cost_tail_mae": float(np.mean(absolute[tail])),
        "high_cost_tail_miss_rate": float(np.mean(point[tail] < actual[tail])),
        "worst_decile_absolute_error": float(np.quantile(absolute, 0.90)),
    }
    if low is not None and high is not None:
        width = high - low
        relative = width / np.clip(np.abs(point), iu.INTERVAL_UTILITY_EPSILON, None)
        shortfall = np.maximum.reduce((low - actual, actual - high, np.zeros(len(actual))))
        values.update(
            {
                "coverage": float(np.mean((actual >= low) & (actual <= high))),
                "mean_interval_width": float(np.mean(width)),
                "median_interval_width": float(np.median(width)),
                "median_interval_to_point": float(np.median(relative)),
                "interval_warning_rate": float(
                    np.mean(relative > iu.INTERVAL_UTILITY_THRESHOLD)
                ),
                "excessive_width_rate_v2": float(np.mean(relative > 5.0)),
                "undercoverage_severity": float(np.mean(shortfall)),
                "upper_tail_interval_miss_rate": float(np.mean(high[tail] < actual[tail])),
            }
        )
    return values


def _predict_estimator(
    estimator: pb.PositiveBillingEstimator, test: pd.DataFrame
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for _, record in test.iterrows():
        prediction = estimator.predict(record["_category"], record["_subcategory"])
        rows.append(
            {
                "actual": float(record["_cost"]),
                "point": float(prediction.point_estimate),
                "low": float(prediction.interval_low),
                "high": float(prediction.interval_high),
                "evidence_tier": prediction.evidence_tier.value,
                "category": str(record["_category"]),
                "subcategory": str(record["_subcategory"]),
                "property_id": str(record.get("property_id", "")),
                "source_type": str(record.get("source_type", "unknown")),
                "date": record.get("_date"),
            }
        )
    return pd.DataFrame(rows)


def _property_crossfit(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
    n_folds: int = 5,
    include_category_specific: bool = True,
) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    folds = pb._grouped_folds(frame["property_id"], n_folds=n_folds)
    for fold_id, (train_idx, test_idx) in enumerate(folds):
        train = frame.iloc[train_idx].reset_index(drop=True)
        test = frame.iloc[test_idx].reset_index(drop=True)
        estimator = _fit_estimator_fast(
            train, data_snapshot_date=data_snapshot_date
        )
        predicted = _predict_estimator(estimator, test)
        predicted["category_point"] = _category_baseline(estimator.point_model, test)
        predicted["selected_strength"] = estimator.point_model.shrinkage_strength
        if include_category_specific:
            point_idx, _ = pb._chronological_split(
                pb.prepare_training_frame(train), 0.80
            )
            point_fit = pb.prepare_training_frame(train).iloc[point_idx].reset_index(
                drop=True
            )
            global_strength, strengths, _ = select_category_specific_strengths(point_fit)
            model = pb.fit_point_model(point_fit, global_strength)
            challenger, _ = _point_predictions_with_strengths(model, test, strengths)
            predicted["category_specific_point"] = challenger
        predicted["fold_id"] = fold_id
        parts.append(predicted)
    return pd.concat(parts, ignore_index=True)


def _crossfit_metrics(predictions: pd.DataFrame) -> dict[str, float]:
    actual = predictions["actual"].to_numpy(float)
    incumbent = predictions["point"].to_numpy(float)
    values = {
        f"incumbent_{key}": value
        for key, value in _metric_values(
            actual,
            incumbent,
            low=predictions["low"].to_numpy(float),
            high=predictions["high"].to_numpy(float),
        ).items()
    }
    category = _metric_values(actual, predictions["category_point"].to_numpy(float))
    values.update({f"category_{key}": value for key, value in category.items()})
    values["incumbent_minus_category_mae"] = (
        values["incumbent_mae"] - values["category_mae"]
    )
    if "category_specific_point" in predictions:
        challenger = _metric_values(
            actual, predictions["category_specific_point"].to_numpy(float)
        )
        values.update(
            {f"category_specific_{key}": value for key, value in challenger.items()}
        )
        values["category_specific_minus_incumbent_mae"] = (
            values["category_specific_mae"] - values["incumbent_mae"]
        )
    return values


def property_cluster_jackknife(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run delete-one-property refits and paired performance jackknife."""

    work = pb.prepare_training_frame(frame)
    full_predictions = _property_crossfit(
        work, data_snapshot_date=data_snapshot_date, include_category_specific=True
    )
    full_metrics = _crossfit_metrics(full_predictions)
    full_estimator = _fit_estimator_fast(
        work, data_snapshot_date=data_snapshot_date
    )
    full_general_contractor = full_estimator.predict(
        "contractor_labor", "general_contractor"
    )
    full_reference = {
        **full_metrics,
        "selected_strength": full_estimator.point_model.shrinkage_strength,
        "general_contractor_point": full_general_contractor.point_estimate,
        "general_contractor_low": full_general_contractor.interval_low,
        "general_contractor_high": full_general_contractor.interval_high,
    }
    result_rows: list[dict[str, Any]] = []
    support_rows: list[dict[str, Any]] = []
    for property_id, retained_idx, _ in complete_property_splits(work):
        retained = work.iloc[retained_idx].reset_index(drop=True)
        start = perf_counter()
        predictions = _property_crossfit(
            retained,
            data_snapshot_date=data_snapshot_date,
            include_category_specific=True,
        )
        metrics = _crossfit_metrics(predictions)
        estimator = _fit_estimator_fast(
            retained, data_snapshot_date=data_snapshot_date
        )
        general_contractor = estimator.predict(
            "contractor_labor", "general_contractor"
        )
        result_rows.append(
            {
                "omitted_property_hash": stable_cluster_id(property_id),
                "n_rows_retained": int(len(retained)),
                "n_properties_retained": int(retained["property_id"].nunique()),
                "selected_strength": estimator.point_model.shrinkage_strength,
                "general_contractor_point": general_contractor.point_estimate,
                "general_contractor_low": general_contractor.interval_low,
                "general_contractor_high": general_contractor.interval_high,
                "general_contractor_tier": general_contractor.evidence_tier.value,
                "general_contractor_support_n": general_contractor.subcategory_support_n,
                "runtime_seconds": perf_counter() - start,
                **metrics,
            }
        )
        for key, stat in sorted(estimator.point_model.category_stats.items()):
            support_rows.append(
                {
                    "omitted_property_hash": stable_cluster_id(property_id),
                    "level": "service_category",
                    "scope": key,
                    "median": stat.median,
                    "n_events": stat.n_events,
                    "n_properties": stat.n_properties,
                    "pooling_weight": np.nan,
                }
            )
        for key, stat in sorted(estimator.point_model.subcategory_stats.items()):
            category = key.split("/", 1)[0]
            support_rows.append(
                {
                    "omitted_property_hash": stable_cluster_id(property_id),
                    "level": "subcategory",
                    "scope": key,
                    "median": stat.median,
                    "n_events": stat.n_events,
                    "n_properties": stat.n_properties,
                    "pooling_weight": stat.n_events
                    / (stat.n_events + estimator.point_model.shrinkage_strength),
                    "evidence_tier": (
                        pb.EvidenceTier.supported_subcategory.value
                        if stat.n_events >= pb.SUPPORTED_SUBCATEGORY_MIN_EVENTS
                        else pb.EvidenceTier.partially_pooled_subcategory.value
                    ),
                    "parent_category": category,
                }
            )
    estimates = pd.DataFrame(result_rows)
    summary_rows: list[dict[str, Any]] = []
    numeric_metrics = [
        column
        for column in estimates
        if column.startswith(("incumbent_", "category_", "category_specific_"))
        and column not in {"incumbent_minus_category_mae"}
    ] + [
        "incumbent_minus_category_mae",
        "category_specific_minus_incumbent_mae",
        "selected_strength",
        "general_contractor_point",
        "general_contractor_low",
        "general_contractor_high",
    ]
    g = len(estimates)
    for metric in dict.fromkeys(numeric_metrics):
        if metric not in estimates:
            continue
        values = pd.to_numeric(estimates[metric], errors="coerce").dropna().to_numpy()
        if not len(values):
            continue
        full = (
            float(full_reference[metric])
            if metric in full_reference and full_reference[metric] is not None
            else np.nan
        )
        mean = float(np.mean(values))
        se = float(np.sqrt(((g - 1) / g) * np.sum((values - mean) ** 2)))
        summary_rows.append(
            {
                "metric": metric,
                "full_data_estimate": full,
                "jackknife_mean": mean,
                "jackknife_bias": float((g - 1) * (mean - full))
                if np.isfinite(full)
                else np.nan,
                "jackknife_standard_error": se,
                "minimum": float(np.min(values)),
                "maximum": float(np.max(values)),
                "sign_changes": bool(
                    np.isfinite(full)
                    and ((np.min(values) < 0 < np.max(values)) or np.any(values == 0))
                ),
            }
        )
    return (
        estimates.sort_values("omitted_property_hash").reset_index(drop=True),
        pd.DataFrame(summary_rows),
        pd.DataFrame(support_rows),
    )


def property_cluster_bootstrap(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
    n_replicates: int = DEFAULT_BOOTSTRAP_REPLICATES,
    seed: int = DEFAULT_SEED,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run deterministic complete-property bootstrap with OOB evaluation."""

    work = pb.prepare_training_frame(frame)
    rows: list[dict[str, Any]] = []
    for sample in cluster_bootstrap_samples(
        work, n_replicates=n_replicates, seed=seed
    ):
        if not sample.out_of_bag_properties:
            continue
        training = work.iloc[list(sample.sampled_row_positions)].reset_index(drop=True)
        test = work[
            work["property_id"].astype(str).isin(sample.out_of_bag_properties)
        ].reset_index(drop=True)
        start = perf_counter()
        estimator = _fit_estimator_fast(
            training, data_snapshot_date=data_snapshot_date
        )
        predicted = _predict_estimator(estimator, test)
        predicted["category_point"] = _category_baseline(estimator.point_model, test)
        metrics = _crossfit_metrics(predicted)
        rows.append(
            {
                "replicate": sample.replicate,
                "seed": seed,
                "n_property_draws": len(sample.sampled_properties),
                "n_unique_sampled_properties": len(set(sample.sampled_properties)),
                "n_oob_properties": len(sample.out_of_bag_properties),
                "n_oob_rows": len(test),
                "selected_strength": estimator.point_model.shrinkage_strength,
                "runtime_seconds": perf_counter() - start,
                **metrics,
            }
        )
    replicates = pd.DataFrame(rows)
    metric_columns = [
        column
        for column in replicates
        if column.startswith(("incumbent_", "category_"))
        or column in {"incumbent_minus_category_mae", "selected_strength"}
    ]
    summary_rows = []
    for metric in metric_columns:
        values = pd.to_numeric(replicates[metric], errors="coerce").dropna()
        summary_rows.append(
            {
                "metric": metric,
                "replicates": int(len(values)),
                "mean": float(values.mean()),
                "median": float(values.median()),
                "percentile_2_5": float(values.quantile(0.025)),
                "percentile_97_5": float(values.quantile(0.975)),
            }
        )
    return replicates, pd.DataFrame(summary_rows)


def _finite_sample_quantile(
    values: np.ndarray, probability: float, *, side: str
) -> float:
    clean = np.sort(values[np.isfinite(values)])
    if not len(clean):
        raise ValueError("interval construction received no finite candidates")
    probability = min(1.0, max(0.0, probability))
    rank = (
        int(np.floor((len(clean) + 1) * probability))
        if side == "lower"
        else int(np.ceil((len(clean) + 1) * probability))
    )
    rank = max(1, min(len(clean), rank))
    return float(clean[rank - 1])


def grouped_cv_plus_intervals(
    training: pd.DataFrame,
    test: pd.DataFrame,
    *,
    n_folds: int,
    coverage_level: float = pb.COVERAGE_LEVEL,
) -> pd.DataFrame:
    """Construct signed-log grouped CV+ intervals from complete-property folds."""

    train = pb.prepare_training_frame(training)
    evaluation = pb.prepare_training_frame(test)
    folds = pb._grouped_folds(train["property_id"], n_folds=n_folds)
    if len(folds) < 2:
        raise ValueError("grouped CV+ requires at least two property folds")
    residual_sets: list[np.ndarray] = []
    test_log_predictions: list[np.ndarray] = []
    fold_membership: list[tuple[str, ...]] = []
    for train_idx, validation_idx in folds:
        proper = train.iloc[train_idx]
        validation = train.iloc[validation_idx]
        strength = _select_shrinkage_fast(proper)
        model = pb.fit_point_model(proper, strength)
        validation_point, _ = pb.predict_point_model(model, validation)
        test_point, _ = pb.predict_point_model(model, evaluation)
        residual_sets.append(
            np.log(validation["_cost"].to_numpy(float) / validation_point)
        )
        test_log_predictions.append(np.log(test_point))
        fold_membership.append(
            tuple(
                sorted(
                    stable_cluster_id(value)
                    for value in validation["property_id"].astype(str).unique()
                )
            )
        )
    full_strength = _select_shrinkage_fast(train)
    full_model = pb.fit_point_model(train, full_strength)
    point, tiers = pb.predict_point_model(full_model, evaluation)
    alpha = 1.0 - coverage_level
    lows: list[float] = []
    highs: list[float] = []
    for row_index in range(len(evaluation)):
        candidates = np.concatenate(
            [
                test_log_predictions[fold_index][row_index] + residuals
                for fold_index, residuals in enumerate(residual_sets)
            ]
        )
        lows.append(
            float(
                np.exp(
                    _finite_sample_quantile(
                        candidates, alpha / 2.0, side="lower"
                    )
                )
            )
        )
        highs.append(
            float(
                np.exp(
                    _finite_sample_quantile(
                        candidates, 1.0 - alpha / 2.0, side="upper"
                    )
                )
            )
        )
    result = pd.DataFrame(
        {
            "actual": evaluation["_cost"].to_numpy(float),
            "point": point,
            "low": lows,
            "high": highs,
            "evidence_tier": tiers,
            "category": evaluation["_category"].astype(str).to_numpy(),
            "subcategory": evaluation["_subcategory"].astype(str).to_numpy(),
            "property_id": evaluation.get(
                "property_id", pd.Series([""] * len(evaluation))
            )
            .astype(str)
            .to_numpy(),
            "source_type": evaluation.get(
                "source_type", pd.Series(["unknown"] * len(evaluation))
            )
            .astype(str)
            .to_numpy(),
            "date": evaluation["_date"].to_numpy(),
        }
    )
    result.attrs["fold_membership"] = fold_membership
    result.attrs["selected_strength"] = full_strength
    return result


def _grouped_split_calibrator(
    training: pd.DataFrame,
    *,
    seed: int,
    coverage_level: float,
    tier_policy: str,
) -> tuple[pb.PointModel, Mapping[str, pb.CalibrationBounds], dict[str, Any]]:
    train = pb.prepare_training_frame(training)
    properties = np.asarray(
        sorted(train["property_id"].astype(str).unique()), dtype=object
    )
    if len(properties) < 4:
        raise ValueError("grouped split conformal requires at least four properties")
    rng = np.random.default_rng(seed)
    shuffled = properties.copy()
    rng.shuffle(shuffled)
    n_calibration = max(2, int(np.ceil(0.25 * len(shuffled))))
    calibration_properties = set(map(str, shuffled[:n_calibration]))
    calibration_mask = train["property_id"].astype(str).isin(calibration_properties)
    proper = train.loc[~calibration_mask].reset_index(drop=True)
    calibration = train.loc[calibration_mask].reset_index(drop=True)
    strength = _select_shrinkage_fast(proper)
    model = pb.fit_point_model(proper, strength)
    calibration_point, tiers = pb.predict_point_model(model, calibration)
    scores = np.log(calibration["_cost"].to_numpy(float) / calibration_point)
    global_bounds = pb._fixed_tail_bounds(scores, coverage_level)
    bounds: dict[str, pb.CalibrationBounds] = {"__global__": global_bounds}
    if tier_policy != "global":
        work = pd.DataFrame(
            {
                "score": scores,
                "tier": tiers,
                "property_id": calibration["property_id"].astype(str).to_numpy(),
            }
        )
        if tier_policy == "supported_vs_nonsupported":
            work["pool"] = np.where(
                work["tier"].eq(pb.EvidenceTier.supported_subcategory.value),
                "supported",
                "nonsupported",
            )
        elif tier_policy == "supported_sparse_fallback":
            work["pool"] = work["tier"].map(
                {
                    pb.EvidenceTier.supported_subcategory.value: "supported",
                    pb.EvidenceTier.partially_pooled_subcategory.value: "sparse",
                    pb.EvidenceTier.parent_category_fallback.value: "fallback",
                    pb.EvidenceTier.global_fallback.value: "fallback",
                }
            )
        else:
            raise ValueError(f"unknown tier policy: {tier_policy}")
        for pool, group in work.groupby("pool"):
            if (
                len(group) >= TIER_CALIBRATION_MIN_ROWS
                and group["property_id"].nunique() >= TIER_CALIBRATION_MIN_PROPERTIES
            ):
                bounds[str(pool)] = pb._fixed_tail_bounds(
                    group["score"].to_numpy(float), coverage_level
                )
    metadata = {
        "proper_property_hashes": sorted(
            stable_cluster_id(value)
            for value in proper["property_id"].astype(str).unique()
        ),
        "calibration_property_hashes": sorted(
            stable_cluster_id(value) for value in calibration_properties
        ),
        "selected_strength": strength,
        "calibration_rows": int(len(calibration)),
        "calibration_properties": int(len(calibration_properties)),
        "tier_policy": tier_policy,
    }
    return model, bounds, metadata


def repeated_grouped_split_intervals(
    training: pd.DataFrame,
    test: pd.DataFrame,
    *,
    seed: int,
    tier_policy: str = "global",
    coverage_level: float = pb.COVERAGE_LEVEL,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fit a property-grouped proper/calibration split and predict intervals."""

    model, bounds, metadata = _grouped_split_calibrator(
        training,
        seed=seed,
        coverage_level=coverage_level,
        tier_policy=tier_policy,
    )
    evaluation = pb.prepare_training_frame(test)
    point, tiers = pb.predict_point_model(model, evaluation)
    lows: list[float] = []
    highs: list[float] = []
    calibration_pools: list[str] = []
    for value, tier in zip(point, tiers, strict=True):
        if tier_policy == "global":
            pool = "__global__"
        elif tier_policy == "supported_vs_nonsupported":
            pool = (
                "supported"
                if tier == pb.EvidenceTier.supported_subcategory.value
                else "nonsupported"
            )
        else:
            pool = {
                pb.EvidenceTier.supported_subcategory.value: "supported",
                pb.EvidenceTier.partially_pooled_subcategory.value: "sparse",
                pb.EvidenceTier.parent_category_fallback.value: "fallback",
                pb.EvidenceTier.global_fallback.value: "fallback",
            }[tier]
        chosen = bounds.get(pool, bounds["__global__"])
        calibration_pools.append(pool if pool in bounds else "__global__")
        lows.append(max(0.0, float(value) * chosen.lower_factor))
        highs.append(float(value) * chosen.upper_factor)
    result = pd.DataFrame(
        {
            "actual": evaluation["_cost"].to_numpy(float),
            "point": point,
            "low": lows,
            "high": highs,
            "evidence_tier": tiers,
            "calibration_pool": calibration_pools,
            "category": evaluation["_category"].astype(str).to_numpy(),
            "subcategory": evaluation["_subcategory"].astype(str).to_numpy(),
            "property_id": evaluation.get(
                "property_id", pd.Series([""] * len(evaluation))
            )
            .astype(str)
            .to_numpy(),
            "source_type": evaluation.get(
                "source_type", pd.Series(["unknown"] * len(evaluation))
            )
            .astype(str)
            .to_numpy(),
            "date": evaluation["_date"].to_numpy(),
        }
    )
    metadata["available_pools"] = sorted(bounds)
    return result, metadata


def interval_metric_rows(
    predictions: pd.DataFrame,
    *,
    method: str,
    split: str,
    configuration: str,
) -> list[dict[str, Any]]:
    """Aggregate interval behavior overall and by prespecified subgroups."""

    work = predictions.copy()
    actual = work["actual"].to_numpy(float)
    median, q90 = np.quantile(actual, [0.50, 0.90])
    work["cost_magnitude"] = np.where(
        actual >= q90,
        "high_top_10pct",
        np.where(actual >= median, "middle_40pct", "lower_50pct"),
    )
    dates = pd.to_datetime(work.get("date"), errors="coerce")
    if dates.notna().any():
        work["time_period"] = dates.dt.to_period("Q").astype("string")
    groups: list[tuple[str, str, pd.DataFrame]] = [
        ("overall", "__overall__", work)
    ]
    for group_type, column in (
        ("evidence_tier", "evidence_tier"),
        ("cost_magnitude", "cost_magnitude"),
        ("source_cohort", "source_type"),
        ("time_period", "time_period"),
        ("category", "category"),
        ("subcategory", "subcategory"),
    ):
        if column not in work:
            continue
        groups.extend(
            (group_type, str(value), group)
            for value, group in work.groupby(column)
            if len(group) >= 20
        )
    rows = []
    for group_type, group_value, group in groups:
        values = _metric_values(
            group["actual"].to_numpy(float),
            group["point"].to_numpy(float),
            low=group["low"].to_numpy(float),
            high=group["high"].to_numpy(float),
        )
        rows.append(
            {
                "method": method,
                "split": split,
                "configuration": configuration,
                "group_type": group_type,
                "group": group_value,
                "n": int(len(group)),
                "unique_properties": int(
                    group["property_id"].dropna().astype(str).nunique()
                ),
                **values,
            }
        )
    return rows


def _research_outer_splits(
    frame: pd.DataFrame,
) -> dict[str, list[tuple[np.ndarray, np.ndarray]]]:
    work = pb.prepare_training_frame(frame)
    splits: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {
        "property_held_out": pb._grouped_folds(work["property_id"], n_folds=5),
        "zip_held_out_diagnostic": pb._grouped_folds(work["zip_code"], n_folds=7),
    }
    time_train, time_test = pb._chronological_split(work, 0.80)
    splits["future_time"] = [(time_train, time_test)]
    if "source_type" in work and work["source_type"].nunique() >= 2:
        # Hold out a complete source cohort, then purge every test property
        # from training.  The reverse 33-row-receipt -> historical direction
        # becomes empty after this purge and is correctly treated as
        # unsupported rather than leaking properties across the split.
        positions = np.arange(len(work))
        source_folds: list[tuple[np.ndarray, np.ndarray]] = []
        for source in sorted(work["source_type"].astype(str).unique()):
            test_mask = work["source_type"].astype(str).eq(source).to_numpy()
            test_properties = set(
                work.loc[test_mask, "property_id"].dropna().astype(str)
            )
            train_mask = (
                ~test_mask
                & ~work["property_id"].astype(str).isin(test_properties).to_numpy()
            )
            source_folds.append((positions[train_mask], positions[test_mask]))
        splits["source_held_out_diagnostic"] = source_folds
    return {
        key: [
            (train_idx, test_idx)
            for train_idx, test_idx in folds
            if len(train_idx) >= 20 and len(test_idx) > 0
        ]
        for key, folds in splits.items()
    }


def compare_interval_methods(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str,
    repeated_seeds: Sequence[int] = (
        DEFAULT_SEED,
        DEFAULT_SEED + 1,
        DEFAULT_SEED + 2,
    ),
    cv_fold_grid: Sequence[int] = (4, 5, 7),
    include_lopo_jackknife_plus: bool = True,
    split_names: Sequence[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare split conformal, grouped split, CV+, and optional LOPO J+."""

    work = pb.prepare_training_frame(frame)
    metric_rows: list[dict[str, Any]] = []
    membership_rows: list[dict[str, Any]] = []
    outer_splits = _research_outer_splits(work)
    if split_names is not None:
        wanted = set(split_names)
        outer_splits = {
            split: folds for split, folds in outer_splits.items() if split in wanted
        }
    for split, folds in outer_splits.items():
        current_parts: list[pd.DataFrame] = []
        repeated_parts: dict[tuple[int, str], list[pd.DataFrame]] = {}
        cv_parts: dict[int, list[pd.DataFrame]] = {}
        lopo_parts: list[pd.DataFrame] = []
        for outer_fold, (train_idx, test_idx) in enumerate(folds):
            training = work.iloc[train_idx].reset_index(drop=True)
            test = work.iloc[test_idx].reset_index(drop=True)
            estimator = _fit_estimator_fast(
                training, data_snapshot_date=data_snapshot_date
            )
            current_parts.append(_predict_estimator(estimator, test))
            for seed in repeated_seeds:
                for policy in (
                    "global",
                    "supported_vs_nonsupported",
                    "supported_sparse_fallback",
                ):
                    prediction, metadata = repeated_grouped_split_intervals(
                        training, test, seed=seed, tier_policy=policy
                    )
                    repeated_parts.setdefault((seed, policy), []).append(prediction)
                    for role in ("proper_property_hashes", "calibration_property_hashes"):
                        for property_hash in metadata[role]:
                            membership_rows.append(
                                {
                                    "method": "repeated_grouped_split",
                                    "split": split,
                                    "outer_fold": outer_fold,
                                    "configuration": f"seed={seed};policy={policy}",
                                    "inner_fold": 0,
                                    "role": role.removesuffix("_hashes"),
                                    "property_hash": property_hash,
                                }
                            )
            for n_folds in cv_fold_grid:
                if training["property_id"].nunique() < n_folds:
                    continue
                prediction = grouped_cv_plus_intervals(
                    training, test, n_folds=n_folds
                )
                cv_parts.setdefault(n_folds, []).append(prediction)
                for inner_fold, members in enumerate(
                    prediction.attrs["fold_membership"]
                ):
                    membership_rows.extend(
                        {
                            "method": "grouped_cv_plus",
                            "split": split,
                            "outer_fold": outer_fold,
                            "configuration": f"folds={n_folds}",
                            "inner_fold": inner_fold,
                            "role": "validation_property",
                            "property_hash": property_hash,
                        }
                        for property_hash in members
                    )
            if (
                include_lopo_jackknife_plus
                and split == "property_held_out"
                and training["property_id"].nunique() >= 4
            ):
                prediction = grouped_cv_plus_intervals(
                    training,
                    test,
                    n_folds=int(training["property_id"].nunique()),
                )
                lopo_parts.append(prediction)
        if current_parts:
            metric_rows.extend(
                interval_metric_rows(
                    pd.concat(current_parts, ignore_index=True),
                    method="current_log_split_conformal",
                    split=split,
                    configuration="production_specification",
                )
            )
        for (seed, policy), parts in repeated_parts.items():
            metric_rows.extend(
                interval_metric_rows(
                    pd.concat(parts, ignore_index=True),
                    method=(
                        "repeated_property_grouped_split_conformal"
                        if policy == "global"
                        else "tier_aware_grouped_split_conformal"
                    ),
                    split=split,
                    configuration=f"seed={seed};policy={policy}",
                )
            )
        for n_folds, parts in cv_parts.items():
            if len(parts) != len(folds):
                continue
            metric_rows.extend(
                interval_metric_rows(
                    pd.concat(parts, ignore_index=True),
                    method="property_grouped_cv_plus_signed_log",
                    split=split,
                    configuration=f"folds={n_folds}",
                )
            )
        if lopo_parts:
            metric_rows.extend(
                interval_metric_rows(
                    pd.concat(lopo_parts, ignore_index=True),
                    method="leave_one_property_out_jackknife_plus_signed_log",
                    split=split,
                    configuration="complete_property_lopo",
                )
            )
    return pd.DataFrame(metric_rows), pd.DataFrame(membership_rows)


def evaluate_category_specific_pooling(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare single-k and category-specific-k point models on hard splits."""

    work = pb.prepare_training_frame(frame)
    metric_rows: list[dict[str, Any]] = []
    selection_rows: list[dict[str, Any]] = []
    for split, folds in _research_outer_splits(work).items():
        actual_parts: list[np.ndarray] = []
        incumbent_parts: list[np.ndarray] = []
        challenger_parts: list[np.ndarray] = []
        category_parts: list[np.ndarray] = []
        audit_parts: list[pd.DataFrame] = []
        for fold_id, (train_idx, test_idx) in enumerate(folds):
            training = work.iloc[train_idx]
            test = work.iloc[test_idx]
            global_strength, strengths, selection = select_category_specific_strengths(
                training
            )
            model = pb.fit_point_model(training, global_strength)
            incumbent, _ = pb.predict_point_model(model, test)
            challenger, _ = _point_predictions_with_strengths(
                model, test, strengths
            )
            actual_parts.append(test["_cost"].to_numpy(float))
            incumbent_parts.append(incumbent)
            challenger_parts.append(challenger)
            category_parts.append(_category_baseline(model, test))
            audit_parts.append(test)
            selection["split"] = split
            selection["fold_id"] = fold_id
            selection_rows.extend(selection.to_dict(orient="records"))
        if not actual_parts:
            continue
        actual = np.concatenate(actual_parts)
        audit = pd.concat(audit_parts, ignore_index=True)
        predictions = {
            "service_category_median": np.concatenate(category_parts),
            "single_k_partial_pool": np.concatenate(incumbent_parts),
            "category_specific_k_partial_pool": np.concatenate(challenger_parts),
        }
        for model_name, prediction in predictions.items():
            values = _metric_values(actual, prediction)
            metric_rows.append(
                {
                    "split": split,
                    "model": model_name,
                    "n": int(len(actual)),
                    "unique_properties": int(
                        audit["property_id"].dropna().astype(str).nunique()
                    ),
                    **values,
                }
            )
        incumbent_mae = _metric_values(
            actual, predictions["single_k_partial_pool"]
        )["mae"]
        category_mae = _metric_values(
            actual, predictions["service_category_median"]
        )["mae"]
        for row in metric_rows[-3:]:
            row["mae_delta_vs_incumbent"] = row["mae"] - incumbent_mae
            row["mae_delta_vs_category"] = row["mae"] - category_mae
    return pd.DataFrame(metric_rows), pd.DataFrame(selection_rows)


def percentile_summary(
    frame: pd.DataFrame, columns: Iterable[str]
) -> pd.DataFrame:
    """Return compact deterministic percentile summaries."""

    rows = []
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        rows.append(
            {
                "metric": column,
                "n": int(len(values)),
                "mean": float(values.mean()),
                "median": float(values.median()),
                "p2_5": float(values.quantile(0.025)),
                "p97_5": float(values.quantile(0.975)),
            }
        )
    return pd.DataFrame(rows)


def paired_metric_difference(
    challenger: Sequence[float], incumbent: Sequence[float]
) -> np.ndarray:
    """Return row-aligned challenger-minus-incumbent metric differences."""

    challenger_values = np.asarray(challenger, dtype=float)
    incumbent_values = np.asarray(incumbent, dtype=float)
    if challenger_values.shape != incumbent_values.shape:
        raise ValueError("paired metrics must have identical shapes")
    if np.any(~np.isfinite(challenger_values)) or np.any(
        ~np.isfinite(incumbent_values)
    ):
        raise ValueError("paired metrics must be finite")
    return challenger_values - incumbent_values

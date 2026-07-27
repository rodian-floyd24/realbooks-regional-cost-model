"""Controlled real-held-out evaluation of empirical synthetic training arms.

The experiment keeps the incumbent's two request-time features and transparent
hierarchical median architecture.  Synthetic data may influence fitted
locations only.  It can never increase real support, change evidence tiers,
enter calibration, or enter outer validation/test partitions.

The large all-data synthetic artifact is intentionally not accepted here.
Every outer fold fits a fresh empirical generator on that fold's real
proper-training rows only.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing.geographic_support import (
    exclude_non_observed_sources,
)
from realbooks_cost_model.synthetic.empirical_generator import (
    EmpiricalGeneratorConfig,
    fit_empirical_distribution,
    generate_empirical_synthetic,
)

EXPERIMENT_VERSION = "empirical-synthetic-training-arms.v1"
ARM_LABELS = {
    "A": "real_only_canonical",
    "B": "synthetic_only",
    "C": "synthetic_pretrain_real_finetune",
    "D": "real_plus_low_weight_synthetic",
    "E": "real_plus_full_weight_synthetic",
}
ERROR_METRICS = (
    "mae",
    "median_absolute_error",
    "wape",
    "underestimation_rate",
    "p90_tail_mae",
    "p90_tail_underestimation_rate",
    "p95_tail_mae",
    "p95_tail_underestimation_rate",
)
INTERVAL_METRICS = (
    "interval_coverage",
    "mean_interval_width",
    "median_interval_width",
    "mean_relative_interval_width",
)
SUMMARY_METRICS = ERROR_METRICS + INTERVAL_METRICS


@dataclass(frozen=True)
class TrainingArmConfig:
    """Controlled experiment configuration."""

    n_splits: int = 20
    outer_test_fraction: float = 0.20
    calibration_fraction: float = 0.20
    synthetic_multiplier: float = 5.0
    minimum_synthetic_rows: int = 5_000
    low_synthetic_weight: float = 0.05
    pretrain_prior_weight: float = 5.0
    coverage_level: float = pb.COVERAGE_LEVEL
    seed: int = 20260727

    def validate(self) -> None:
        if self.n_splits < 2:
            raise ValueError("n_splits must be at least 2")
        for name, value in (
            ("outer_test_fraction", self.outer_test_fraction),
            ("calibration_fraction", self.calibration_fraction),
        ):
            if not 0 < value < 0.5:
                raise ValueError(f"{name} must be between 0 and 0.5")
        if self.synthetic_multiplier <= 0:
            raise ValueError("synthetic_multiplier must be positive")
        if self.minimum_synthetic_rows <= 0:
            raise ValueError("minimum_synthetic_rows must be positive")
        if not 0 < self.low_synthetic_weight < 1:
            raise ValueError("low_synthetic_weight must be between 0 and 1")
        if self.pretrain_prior_weight <= 0:
            raise ValueError("pretrain_prior_weight must be positive")
        if not 0 < self.coverage_level < 1:
            raise ValueError("coverage_level must be between 0 and 1")


@dataclass(frozen=True)
class TrainingArmResults:
    """All aggregate and row-level outputs from the controlled experiment."""

    fold_audit: pd.DataFrame
    predictions: pd.DataFrame
    segment_metrics: pd.DataFrame
    segment_summary: pd.DataFrame
    overall_summary: pd.DataFrame
    paired_comparisons: pd.DataFrame


def prepare_real_population(raw: pd.DataFrame) -> pd.DataFrame:
    """Return the governed positive real population with stable row hashes."""
    observed = exclude_non_observed_sources(raw).copy()
    if "source_type" in observed:
        synthetic = (
            observed["source_type"].fillna("").astype(str).str.lower().eq("synthetic")
        )
        if synthetic.any():
            raise ValueError("synthetic rows remain in the real population")
    prepared = pb.prepare_training_frame(observed)
    tokens = _row_tokens(prepared)
    prepared["_evaluation_row_hash"] = [
        sha256(token.encode("utf-8")).hexdigest()[:16] for token in tokens
    ]
    if prepared["_evaluation_row_hash"].duplicated().any():
        prepared["_evaluation_row_hash"] = [
            sha256(f"{token}:{index}".encode("utf-8")).hexdigest()[:16]
            for index, token in enumerate(tokens)
        ]
    if "property_id" not in prepared or prepared["property_id"].isna().any():
        raise ValueError("complete property_id is required for controlled folds")
    if prepared["property_id"].nunique() < 5:
        raise ValueError("at least five independent properties are required")
    return prepared.reset_index(drop=True)


def repeated_property_splits(
    frame: pd.DataFrame,
    config: TrainingArmConfig,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Create the one shared sequence of repeated real property splits."""
    config.validate()
    splitter = GroupShuffleSplit(
        n_splits=config.n_splits,
        test_size=config.outer_test_fraction,
        random_state=config.seed,
    )
    groups = frame["property_id"].astype(str).to_numpy()
    splits = [
        (np.sort(train_index), np.sort(test_index))
        for train_index, test_index in splitter.split(frame, groups=groups)
    ]
    for train_index, test_index in splits:
        train_groups = set(groups[train_index])
        test_groups = set(groups[test_index])
        if train_groups.intersection(test_groups):
            raise AssertionError("outer property split leaked groups")
    return splits


def run_training_arm_experiment(
    raw: pd.DataFrame,
    *,
    config: TrainingArmConfig | None = None,
) -> TrainingArmResults:
    """Run Arms A-E on identical repeated, real-only outer folds."""
    cfg = config or TrainingArmConfig()
    cfg.validate()
    real = prepare_real_population(raw)
    prediction_parts: list[pd.DataFrame] = []
    audit_rows: list[dict[str, Any]] = []

    for fold_id, (outer_train_index, outer_test_index) in enumerate(
        repeated_property_splits(real, cfg)
    ):
        outer_train = real.iloc[outer_train_index].reset_index(drop=True)
        outer_test = real.iloc[outer_test_index].reset_index(drop=True)
        point_fit, calibration = _proper_training_calibration_split(
            outer_train,
            seed=cfg.seed + 10_000 + fold_id,
            calibration_fraction=cfg.calibration_fraction,
        )
        _assert_real_evaluation(calibration, label="calibration")
        _assert_real_evaluation(outer_test, label="outer test")

        shrinkage_strength = pb.select_shrinkage_strength(point_fit)
        synthetic_rows = max(
            cfg.minimum_synthetic_rows,
            int(np.ceil(cfg.synthetic_multiplier * len(point_fit))),
        )
        fold_source_digest = _membership_hash(point_fit["_evaluation_row_hash"])
        generator_config = EmpiricalGeneratorConfig(
            n_rows=synthetic_rows,
            seed=cfg.seed + fold_id,
        )
        generator_fit = fit_empirical_distribution(
            point_fit,
            source_snapshot_sha256=fold_source_digest,
            config=generator_config,
        )
        synthetic_raw = generate_empirical_synthetic(
            generator_fit,
            config=generator_config,
        )
        synthetic_fit = pb.prepare_training_frame(synthetic_raw)
        if len(synthetic_fit) != synthetic_rows:
            raise AssertionError("synthetic point-fit rows were unexpectedly dropped")

        models = _fit_arms(
            real_point_fit=point_fit,
            synthetic_point_fit=synthetic_fit,
            shrinkage_strength=shrinkage_strength,
            config=cfg,
        )
        test_membership_hash = _membership_hash(
            outer_test["_evaluation_row_hash"]
        )
        calibration_membership_hash = _membership_hash(
            calibration["_evaluation_row_hash"]
        )
        p50, p90, p95 = np.quantile(
            outer_train["_cost"].to_numpy(dtype=float),
            [0.50, 0.90, 0.95],
        )
        arm_predictions: list[pd.DataFrame] = []
        for arm, model in models.items():
            calibrator = pb.fit_calibrator(
                model,
                calibration,
                coverage_level=cfg.coverage_level,
            )
            predicted = _predict_fold(
                model,
                calibrator,
                outer_test,
                fold_id=fold_id,
                arm=arm,
                test_membership_hash=test_membership_hash,
                job_size_p50=float(p50),
                tail_p90=float(p90),
                tail_p95=float(p95),
            )
            arm_predictions.append(predicted)
        fold_predictions = pd.concat(arm_predictions, ignore_index=True)
        _assert_fold_identity(fold_predictions)
        prediction_parts.append(fold_predictions)

        audit_rows.append(
            {
                "experiment_version": EXPERIMENT_VERSION,
                "fold_id": fold_id,
                "outer_train_real_rows": int(len(outer_train)),
                "point_fit_real_rows": int(len(point_fit)),
                "calibration_real_rows": int(len(calibration)),
                "outer_test_real_rows": int(len(outer_test)),
                "synthetic_point_fit_rows": int(len(synthetic_fit)),
                "synthetic_calibration_rows": 0,
                "synthetic_outer_test_rows": 0,
                "outer_train_properties": int(outer_train["property_id"].nunique()),
                "point_fit_properties": int(point_fit["property_id"].nunique()),
                "calibration_properties": int(calibration["property_id"].nunique()),
                "outer_test_properties": int(outer_test["property_id"].nunique()),
                "point_calibration_property_overlap": int(
                    len(
                        set(point_fit["property_id"].astype(str)).intersection(
                            set(calibration["property_id"].astype(str))
                        )
                    )
                ),
                "outer_train_test_property_overlap": int(
                    len(
                        set(outer_train["property_id"].astype(str)).intersection(
                            set(outer_test["property_id"].astype(str))
                        )
                    )
                ),
                "test_membership_hash": test_membership_hash,
                "calibration_membership_hash": calibration_membership_hash,
                "generator_source_membership_hash": fold_source_digest,
                "generator_source_real_rows": int(len(point_fit)),
                "selected_shrinkage_strength": float(shrinkage_strength),
                "low_synthetic_weight": cfg.low_synthetic_weight,
                "pretrain_prior_weight": cfg.pretrain_prior_weight,
                "tail_p90_training_threshold": float(p90),
                "tail_p95_training_threshold": float(p95),
            }
        )

    predictions = pd.concat(prediction_parts, ignore_index=True)
    metrics = _segment_metrics(predictions)
    segment_summary = _summarize_segments(metrics)
    overall_summary = _summarize_overall(metrics)
    paired = _paired_comparisons(metrics)
    fold_audit = pd.DataFrame(audit_rows)
    if int(fold_audit["synthetic_calibration_rows"].sum()) != 0:
        raise AssertionError("synthetic rows entered calibration")
    if int(fold_audit["synthetic_outer_test_rows"].sum()) != 0:
        raise AssertionError("synthetic rows entered outer evaluation")
    return TrainingArmResults(
        fold_audit=fold_audit,
        predictions=predictions,
        segment_metrics=metrics,
        segment_summary=segment_summary,
        overall_summary=overall_summary,
        paired_comparisons=paired,
    )


def _proper_training_calibration_split(
    outer_train: pd.DataFrame,
    *,
    seed: int,
    calibration_fraction: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=calibration_fraction,
        random_state=seed,
    )
    groups = outer_train["property_id"].astype(str).to_numpy()
    point_index, calibration_index = next(
        splitter.split(outer_train, groups=groups)
    )
    point_fit = outer_train.iloc[np.sort(point_index)].reset_index(drop=True)
    calibration = outer_train.iloc[np.sort(calibration_index)].reset_index(
        drop=True
    )
    if set(point_fit["property_id"]).intersection(set(calibration["property_id"])):
        raise AssertionError("point-fit/calibration properties overlap")
    if len(point_fit) < 2 or len(calibration) < 2:
        raise ValueError("insufficient fold rows for real-only calibration")
    return point_fit, calibration


def _fit_arms(
    *,
    real_point_fit: pd.DataFrame,
    synthetic_point_fit: pd.DataFrame,
    shrinkage_strength: float,
    config: TrainingArmConfig,
) -> dict[str, pb.PointModel]:
    support_model = pb.fit_point_model(real_point_fit, shrinkage_strength)
    real_weighted = real_point_fit.assign(_sample_weight=1.0)
    synthetic_full = synthetic_point_fit.assign(_sample_weight=1.0)
    synthetic_low = synthetic_point_fit.assign(
        _sample_weight=config.low_synthetic_weight
    )

    arm_a = support_model
    arm_b = _model_with_weighted_locations(
        support_model,
        synthetic_full,
    )
    arm_c = _fine_tune_from_pretrained_locations(
        support_model,
        real_point_fit,
        pretrained=arm_b,
        prior_weight=config.pretrain_prior_weight,
    )
    arm_d = _model_with_weighted_locations(
        support_model,
        pd.concat([real_weighted, synthetic_low], ignore_index=True),
    )
    arm_e = _model_with_weighted_locations(
        support_model,
        pd.concat([real_weighted, synthetic_full], ignore_index=True),
    )
    return {
        "A": arm_a,
        "B": arm_b,
        "C": arm_c,
        "D": arm_d,
        "E": arm_e,
    }


def _model_with_weighted_locations(
    support_model: pb.PointModel,
    weighted: pd.DataFrame,
) -> pb.PointModel:
    global_location = _weighted_median(
        weighted["_cost"].to_numpy(dtype=float),
        weighted["_sample_weight"].to_numpy(dtype=float),
    )
    category_locations = _location_map(
        weighted,
        ["_category"],
    )
    subcategory_locations = _location_map(
        weighted,
        ["_category", "_subcategory"],
    )
    category_stats = {
        category: replace(
            support,
            median=float(category_locations.get((category,), global_location)),
        )
        for category, support in support_model.category_stats.items()
    }
    subcategory_stats: dict[str, pb.SupportStat] = {}
    for key, support in support_model.subcategory_stats.items():
        category, subcategory = key.split("/", 1)
        location = subcategory_locations.get((category, subcategory))
        if location is None:
            location = category_stats[category].median
        subcategory_stats[key] = replace(support, median=float(location))
    return replace(
        support_model,
        global_median=float(global_location),
        global_support=replace(
            support_model.global_support,
            median=float(global_location),
        ),
        category_stats=category_stats,
        subcategory_stats=subcategory_stats,
    )


def _fine_tune_from_pretrained_locations(
    support_model: pb.PointModel,
    real: pd.DataFrame,
    *,
    pretrained: pb.PointModel,
    prior_weight: float,
) -> pb.PointModel:
    def fine_tuned(values: pd.Series, prior: float) -> float:
        return _weighted_median(
            np.append(values.to_numpy(dtype=float), prior),
            np.append(np.ones(len(values), dtype=float), prior_weight),
        )

    global_location = fine_tuned(real["_cost"], pretrained.global_median)
    category_stats: dict[str, pb.SupportStat] = {}
    for category, support in support_model.category_stats.items():
        values = real.loc[real["_category"].eq(category), "_cost"]
        prior = pretrained.category_stats.get(
            category,
            pretrained.global_support,
        ).median
        category_stats[category] = replace(
            support,
            median=fine_tuned(values, prior),
        )
    subcategory_stats: dict[str, pb.SupportStat] = {}
    for key, support in support_model.subcategory_stats.items():
        category, subcategory = key.split("/", 1)
        mask = real["_category"].eq(category) & real["_subcategory"].eq(
            subcategory
        )
        prior = pretrained.subcategory_stats.get(
            key,
            pretrained.category_stats.get(category, pretrained.global_support),
        ).median
        subcategory_stats[key] = replace(
            support,
            median=fine_tuned(real.loc[mask, "_cost"], prior),
        )
    return replace(
        support_model,
        global_median=global_location,
        global_support=replace(
            support_model.global_support,
            median=global_location,
        ),
        category_stats=category_stats,
        subcategory_stats=subcategory_stats,
    )


def _location_map(
    weighted: pd.DataFrame,
    group_columns: list[str],
) -> dict[tuple[str, ...], float]:
    locations: dict[tuple[str, ...], float] = {}
    grouping: str | list[str] = (
        group_columns[0] if len(group_columns) == 1 else group_columns
    )
    for key, group in weighted.groupby(grouping, dropna=False):
        key_tuple = key if isinstance(key, tuple) else (key,)
        locations[tuple(str(value) for value in key_tuple)] = _weighted_median(
            group["_cost"].to_numpy(dtype=float),
            group["_sample_weight"].to_numpy(dtype=float),
        )
    return locations


def _weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    valid = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    if not valid.any():
        raise ValueError("weighted median needs at least one positive weight")
    values = values[valid]
    weights = weights[valid]
    order = np.argsort(values, kind="stable")
    ordered_values = values[order]
    ordered_weights = weights[order]
    cutoff = 0.5 * float(ordered_weights.sum())
    index = int(np.searchsorted(np.cumsum(ordered_weights), cutoff, side="left"))
    return float(ordered_values[min(index, len(ordered_values) - 1)])


def _predict_fold(
    model: pb.PointModel,
    calibrator: pb.SplitConformalCalibrator,
    test: pd.DataFrame,
    *,
    fold_id: int,
    arm: str,
    test_membership_hash: str,
    job_size_p50: float,
    tail_p90: float,
    tail_p95: float,
) -> pd.DataFrame:
    point, tiers = pb.predict_point_model(model, test)
    lower: list[float] = []
    upper: list[float] = []
    calibration_level: list[str] = []
    for category, subcategory, tier, estimate in zip(
        test["_category"],
        test["_subcategory"],
        tiers,
        point,
        strict=True,
    ):
        bounds = calibrator.global_bounds
        level = "global"
        sub_key = pb._subcategory_key(str(category), str(subcategory))
        if (
            tier
            in {
                pb.EvidenceTier.supported_subcategory.value,
                pb.EvidenceTier.partially_pooled_subcategory.value,
            }
            and sub_key in calibrator.subcategory_bounds
        ):
            bounds = calibrator.subcategory_bounds[sub_key]
            level = "subcategory"
        elif str(category) in calibrator.category_bounds:
            bounds = calibrator.category_bounds[str(category)]
            level = "service_category"
        lower.append(max(0.0, float(estimate) * bounds.lower_factor))
        upper.append(float(estimate) * bounds.upper_factor)
        calibration_level.append(level)

    actual = test["_cost"].to_numpy(dtype=float)
    job_size = np.where(
        actual >= tail_p90,
        "high_top_10pct",
        np.where(actual >= job_size_p50, "middle_40pct", "lower_50pct"),
    )
    source_type = (
        test["source_type"].fillna("unknown").astype(str).to_numpy()
        if "source_type" in test
        else np.repeat("observed_real", len(test))
    )
    return pd.DataFrame(
        {
            "experiment_version": EXPERIMENT_VERSION,
            "fold_id": fold_id,
            "arm": arm,
            "arm_label": ARM_LABELS[arm],
            "evaluation_row_hash": test["_evaluation_row_hash"].to_numpy(),
            "test_membership_hash": test_membership_hash,
            "property_hash": [
                sha256(str(value).encode("utf-8")).hexdigest()[:12]
                for value in test["property_id"]
            ],
            "service_category": test["_category"].astype(str).to_numpy(),
            "sub_category": test["_subcategory"].astype(str).to_numpy(),
            "evidence_tier": tiers,
            "job_size_stratum": job_size,
            "actual": actual,
            "point": point,
            "interval_low": np.asarray(lower, dtype=float),
            "interval_high": np.asarray(upper, dtype=float),
            "calibration_level": calibration_level,
            "tail_p90_training_threshold": tail_p90,
            "tail_p95_training_threshold": tail_p95,
            "evaluation_source_type": source_type,
            "synthetic_evaluation_row": False,
        }
    )


def _metric_record(
    group: pd.DataFrame,
    *,
    fold_id: int,
    arm: str,
    segment_type: str,
    segment: str,
) -> dict[str, Any]:
    actual = group["actual"].to_numpy(dtype=float)
    point = group["point"].to_numpy(dtype=float)
    absolute = np.abs(point - actual)
    width = (
        group["interval_high"].to_numpy(dtype=float)
        - group["interval_low"].to_numpy(dtype=float)
    )
    covered = (
        (actual >= group["interval_low"].to_numpy(dtype=float))
        & (actual <= group["interval_high"].to_numpy(dtype=float))
    )
    p90_threshold = float(group["tail_p90_training_threshold"].iloc[0])
    p95_threshold = float(group["tail_p95_training_threshold"].iloc[0])
    p90_mask = actual >= p90_threshold
    p95_mask = actual >= p95_threshold

    def tail_metric(mask: np.ndarray, metric: Callable[[np.ndarray], float]) -> float:
        return float(metric(mask)) if mask.any() else float("nan")

    return {
        "experiment_version": EXPERIMENT_VERSION,
        "fold_id": fold_id,
        "arm": arm,
        "arm_label": ARM_LABELS[arm],
        "segment_type": segment_type,
        "segment": segment,
        "n": int(len(group)),
        "unique_properties": int(group["property_hash"].nunique()),
        "mae": float(absolute.mean()),
        "median_absolute_error": float(np.median(absolute)),
        "wape": float(absolute.sum() / actual.sum()),
        "underestimation_rate": float(np.mean(point < actual)),
        "p90_tail_n": int(p90_mask.sum()),
        "p90_tail_mae": tail_metric(
            p90_mask,
            lambda mask: np.mean(absolute[mask]),
        ),
        "p90_tail_underestimation_rate": tail_metric(
            p90_mask,
            lambda mask: np.mean(point[mask] < actual[mask]),
        ),
        "p95_tail_n": int(p95_mask.sum()),
        "p95_tail_mae": tail_metric(
            p95_mask,
            lambda mask: np.mean(absolute[mask]),
        ),
        "p95_tail_underestimation_rate": tail_metric(
            p95_mask,
            lambda mask: np.mean(point[mask] < actual[mask]),
        ),
        "interval_coverage": float(covered.mean()),
        "mean_interval_width": float(width.mean()),
        "median_interval_width": float(np.median(width)),
        "mean_relative_interval_width": float(
            np.mean(width / np.maximum(np.abs(point), 1e-9))
        ),
    }


def _segment_metrics(predictions: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for (fold_id, arm), fold in predictions.groupby(["fold_id", "arm"]):
        rows.append(
            _metric_record(
                fold,
                fold_id=int(fold_id),
                arm=str(arm),
                segment_type="overall",
                segment="__overall__",
            )
        )
        for column, segment_type in (
            ("service_category", "service_category"),
            ("evidence_tier", "evidence_tier"),
            ("job_size_stratum", "job_size_stratum"),
        ):
            for segment, group in fold.groupby(column):
                rows.append(
                    _metric_record(
                        group,
                        fold_id=int(fold_id),
                        arm=str(arm),
                        segment_type=segment_type,
                        segment=str(segment),
                    )
                )
    return pd.DataFrame(rows).sort_values(
        ["segment_type", "segment", "fold_id", "arm"]
    ).reset_index(drop=True)


def _summarize_overall(metrics: pd.DataFrame) -> pd.DataFrame:
    overall = metrics[metrics["segment_type"].eq("overall")]
    rows: list[dict[str, Any]] = []
    for arm, group in overall.groupby("arm"):
        for metric in SUMMARY_METRICS:
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            rows.append(
                {
                    "experiment_version": EXPERIMENT_VERSION,
                    "arm": arm,
                    "arm_label": ARM_LABELS[str(arm)],
                    "metric": metric,
                    "folds": int(len(values)),
                    "mean": float(values.mean()),
                    "std_across_splits": float(values.std(ddof=1)),
                    "median": float(values.median()),
                    "p10": float(values.quantile(0.10)),
                    "p90": float(values.quantile(0.90)),
                }
            )
    return pd.DataFrame(rows).sort_values(["metric", "arm"]).reset_index(
        drop=True
    )


def _summarize_segments(metrics: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for (arm, segment_type, segment), group in metrics.groupby(
        ["arm", "segment_type", "segment"]
    ):
        row: dict[str, Any] = {
            "experiment_version": EXPERIMENT_VERSION,
            "arm": arm,
            "arm_label": ARM_LABELS[str(arm)],
            "segment_type": segment_type,
            "segment": segment,
            "folds": int(group["fold_id"].nunique()),
            "mean_fold_n": float(group["n"].mean()),
            "minimum_fold_n": int(group["n"].min()),
        }
        for metric in SUMMARY_METRICS:
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            row[f"{metric}_mean"] = (
                float(values.mean()) if len(values) else float("nan")
            )
            row[f"{metric}_std_across_splits"] = (
                float(values.std(ddof=1)) if len(values) > 1 else float("nan")
            )
        rows.append(row)
    return pd.DataFrame(rows).sort_values(
        ["segment_type", "segment", "arm"]
    ).reset_index(drop=True)


def _paired_comparisons(metrics: pd.DataFrame) -> pd.DataFrame:
    overall = metrics[metrics["segment_type"].eq("overall")]
    baseline = overall[overall["arm"].eq("A")].set_index("fold_id")
    rows: list[dict[str, Any]] = []
    for arm in ("B", "C", "D", "E"):
        candidate = overall[overall["arm"].eq(arm)].set_index("fold_id")
        shared = baseline.index.intersection(candidate.index)
        for metric in SUMMARY_METRICS:
            candidate_values = candidate.loc[shared, metric].astype(float)
            baseline_values = baseline.loc[shared, metric].astype(float)
            delta = candidate_values - baseline_values
            if metric == "interval_coverage":
                wins = (
                    (candidate_values - pb.COVERAGE_LEVEL).abs()
                    < (baseline_values - pb.COVERAGE_LEVEL).abs()
                )
            else:
                wins = candidate_values < baseline_values
            rows.append(
                {
                    "experiment_version": EXPERIMENT_VERSION,
                    "arm": arm,
                    "arm_label": ARM_LABELS[arm],
                    "metric": metric,
                    "paired_folds": int(len(shared)),
                    "mean_arm_minus_A": float(delta.mean()),
                    "median_arm_minus_A": float(delta.median()),
                    "std_arm_minus_A": float(delta.std(ddof=1)),
                    "win_rate_vs_A": float(wins.mean()),
                }
            )
    return pd.DataFrame(rows).sort_values(["metric", "arm"]).reset_index(
        drop=True
    )


def _assert_real_evaluation(frame: pd.DataFrame, *, label: str) -> None:
    if "source_type" in frame:
        sources = frame["source_type"].fillna("").astype(str).str.lower()
        if sources.eq("synthetic").any():
            raise AssertionError(f"synthetic rows entered {label}")
    if "synthetic" in frame:
        flags = frame["synthetic"].fillna(False).astype(bool)
        if flags.any():
            raise AssertionError(f"synthetic flags entered {label}")


def _assert_fold_identity(predictions: pd.DataFrame) -> None:
    expected_arms = set(ARM_LABELS)
    if set(predictions["arm"]) != expected_arms:
        raise AssertionError("a fold is missing one or more training arms")
    membership = predictions.groupby("arm")["evaluation_row_hash"].apply(
        lambda values: tuple(sorted(values))
    )
    if len(set(membership)) != 1:
        raise AssertionError("arms do not share identical real test rows")
    tier_count = predictions.groupby("evaluation_row_hash")[
        "evidence_tier"
    ].nunique()
    if not tier_count.eq(1).all():
        raise AssertionError("synthetic data changed real-support evidence tiers")
    if predictions["synthetic_evaluation_row"].any():
        raise AssertionError("synthetic rows entered evaluation predictions")


def _membership_hash(values: pd.Series) -> str:
    canonical = "\n".join(sorted(values.astype(str).tolist()))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _row_tokens(frame: pd.DataFrame) -> list[str]:
    for column in ("canonical_transaction_id", "observation_id"):
        if column in frame and frame[column].notna().all():
            return frame[column].astype(str).tolist()
    return [
        "|".join(
            [
                str(row.get("property_id", "")),
                str(row.get("_date", "")),
                str(row.get("_category", "")),
                str(row.get("_subcategory", "")),
                f"{float(row.get('_cost', 0.0)):.2f}",
            ]
        )
        for row in frame.to_dict(orient="records")
    ]

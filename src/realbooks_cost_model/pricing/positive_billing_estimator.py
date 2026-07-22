"""Authoritative estimator for positive RealBooks billing-event amounts.

Scientific target
-----------------

``P(cost amount | a positive billing event occurred, request-time scope)``

The source book contains observed positive billing events only.  This module
therefore does not model whether an event occurs, event timing, renovation
project totals, or horizon spend.  The production point uses only controlled
service category and subcategory.  Geography is deliberately absent from the
feature contract until it clears the repository's promotion gates.

Sparse subcategories are partially pooled toward their service-category
parent.  The shrinkage strength is selected using training-only property and
time validation.  Predictive intervals use a fixed-tail, log-scale split
conformal calibrator fitted for this exact point estimator.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd


TARGET_DEFINITION = (
    "positive billing-event cost conditional on a recorded event and "
    "controlled request-time scope"
)
MODEL_VERSION = "positive-billing-partial-pool.v2"
CALIBRATION_VERSION = "positive-billing-log-split-conformal.v2"
VALIDATION_VERSION = "positive-billing-hard-holdout.v2"
ARTIFACT_SCHEMA_VERSION = "positive-billing-artifact.v2"
CANONICAL_SUBCATEGORY_COLUMN = "sub_category"
UNKNOWN_SUBCATEGORY = "__unknown__"
COVERAGE_LEVEL = 0.90
DEFAULT_SHRINKAGE_GRID = (0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 25.0)
CONDITIONAL_CATEGORY_CALIBRATION_MIN = 50
CONDITIONAL_SUBCATEGORY_CALIBRATION_MIN = 30
HISTORICAL_RANGE_MIN = 5
SUPPORTED_SUBCATEGORY_MIN_EVENTS = 30


class EvidenceTier(StrEnum):
    """Controlled estimate-basis vocabulary derived from fitted support only."""

    supported_subcategory = "supported_subcategory"
    partially_pooled_subcategory = "partially_pooled_subcategory"
    parent_category_fallback = "parent_category_fallback"
    global_fallback = "global_fallback"

# These are the only columns the authoritative point model is allowed to read.
OFFICIAL_REQUEST_TIME_FEATURES = ("service_category", CANONICAL_SUBCATEGORY_COLUMN)

# Explicitly denied even if a future dataframe happens to contain them.
DEPLOYMENT_INVALID_FEATURES = frozenset(
    {
        "amount",
        "observed_cost",
        "realized_cost",
        "vendor_id",
        "vendor_name",
        "property_id",
        "project_id",
        "source_type",
        "job_size",
        "n_line_items",
        "n_distinct_vendors",
        "duration_days",
        "median_line_amount",
        "max_line_amount",
        "episode_start",
        "episode_end",
        "job_total_amount",
        "labor_cost_index",
        "material_cost_index",
        "demand_pressure_index",
        "zip_code",
        "metro_area",
        "county",
        "state",
    }
)


def normalize_scope_token(value: Any, *, unknown: str | None = None) -> str | None:
    """Normalize a controlled category value without creating ``"nan"`` labels."""

    if value is None or pd.isna(value):
        return unknown
    text = str(value).strip().lower()
    if not text or text in {"nan", "none", "null", "unknown", UNKNOWN_SUBCATEGORY}:
        return unknown
    return text


def canonical_request_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Return the complete and exclusive production feature frame.

    The function is intentionally independent of row count, future records,
    property history, geography, provenance, and the realized amount.
    """

    missing = [column for column in OFFICIAL_REQUEST_TIME_FEATURES if column not in frame]
    if missing:
        raise ValueError(f"missing request-time feature columns: {missing}")
    return pd.DataFrame(
        {
            "service_category": frame["service_category"].map(normalize_scope_token),
            CANONICAL_SUBCATEGORY_COLUMN: frame[CANONICAL_SUBCATEGORY_COLUMN].map(
                lambda value: normalize_scope_token(value, unknown=UNKNOWN_SUBCATEGORY)
            ),
        },
        index=frame.index,
    )


def assert_official_feature_contract(columns: Iterable[str]) -> None:
    """Fail if an official challenger attempts to use an invalid feature."""

    supplied = tuple(columns)
    invalid = sorted(set(supplied) & DEPLOYMENT_INVALID_FEATURES)
    if invalid:
        raise ValueError(f"deployment-invalid official features: {invalid}")
    unexpected = sorted(set(supplied) - set(OFFICIAL_REQUEST_TIME_FEATURES))
    if unexpected:
        raise ValueError(f"unapproved official request-time features: {unexpected}")


def prepare_training_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return positive billing-event labels plus audit-only split columns."""

    cost_col = next(
        (column for column in ("amount", "observed_cost", "realized_cost") if column in frame),
        None,
    )
    if cost_col is None:
        raise ValueError("positive billing estimator needs amount/observed_cost")
    features = canonical_request_features(frame)
    work = frame.copy()
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work["_category"] = features["service_category"]
    work["_subcategory"] = features[CANONICAL_SUBCATEGORY_COLUMN]
    date_col = next(
        (
            column
            for column in (
                "canonical_event_date",
                "transaction_date",
                "project_date",
                "date",
            )
            if column in work
        ),
        None,
    )
    work["_date"] = pd.to_datetime(work[date_col], errors="coerce") if date_col else pd.NaT
    work = work[
        work["_cost"].notna()
        & (work["_cost"] > 0)
        & work["_category"].notna()
    ].copy()
    return work.reset_index(drop=True)


@dataclass(frozen=True)
class SupportStat:
    median: float
    n_events: int
    n_properties: int
    n_vendors: int
    largest_property_row_share: float
    largest_vendor_row_share: float
    largest_observation_dollar_share: float
    date_span_days: int


@dataclass(frozen=True)
class PointModel:
    global_median: float
    global_support: SupportStat
    shrinkage_strength: float
    category_stats: dict[str, SupportStat]
    subcategory_stats: dict[str, SupportStat]


@dataclass(frozen=True)
class CalibrationBounds:
    lower_log_residual: float
    upper_log_residual: float
    n: int

    @property
    def lower_factor(self) -> float:
        return float(np.exp(self.lower_log_residual))

    @property
    def upper_factor(self) -> float:
        return float(np.exp(self.upper_log_residual))


@dataclass(frozen=True)
class SplitConformalCalibrator:
    coverage_level: float
    global_bounds: CalibrationBounds
    category_bounds: dict[str, CalibrationBounds]
    subcategory_bounds: dict[str, CalibrationBounds]


@dataclass(frozen=True)
class HistoricalRange:
    low: float
    high: float
    n: int
    level: str


@dataclass(frozen=True)
class PositiveBillingPrediction:
    point_estimate: float | None
    interval_low: float | None
    interval_high: float | None
    fallback_level: str
    evidence_tier: EvidenceTier
    fallback_reason: str
    estimate_basis: str
    subcategory_support_n: int
    category_support_n: int
    category_unique_properties: int
    support: SupportStat | None
    confidence: str
    calibration_level: str | None
    calibration_n: int
    historical_range: HistoricalRange | None
    subcategory_weight: float
    warnings: tuple[str, ...] = ()


@dataclass
class PositiveBillingEstimator:
    point_model: PointModel
    calibrator: SplitConformalCalibrator
    historical_category_ranges: dict[str, HistoricalRange]
    historical_subcategory_ranges: dict[str, HistoricalRange]
    historical_global_range: HistoricalRange
    n_point_fit: int
    n_calibration: int
    point_fit_end: str | None
    calibration_start: str | None
    calibration_end: str | None
    data_snapshot_date: str
    target_definition: str = TARGET_DEFINITION
    model_version: str = MODEL_VERSION
    calibration_version: str = CALIBRATION_VERSION
    validation_version: str = VALIDATION_VERSION
    schema_version: str = ARTIFACT_SCHEMA_VERSION
    artifact_id: str = ""

    def predict(self, service_category: Any, sub_category: Any = None) -> PositiveBillingPrediction:
        """Predict one positive billing-event amount from controlled scope."""

        category = normalize_scope_token(service_category)
        subcategory = normalize_scope_token(sub_category, unknown=UNKNOWN_SUBCATEGORY)
        if category is None or category not in self.point_model.category_stats:
            support = self.point_model.global_support
            bounds = self.calibrator.global_bounds
            point = self.point_model.global_median
            return PositiveBillingPrediction(
                point_estimate=float(point),
                interval_low=max(0.0, float(point) * bounds.lower_factor),
                interval_high=float(point) * bounds.upper_factor,
                fallback_level=EvidenceTier.global_fallback.value,
                evidence_tier=EvidenceTier.global_fallback,
                fallback_reason=(
                    "global fallback used because the service category was missing "
                    "or absent from fitted support"
                ),
                estimate_basis="global positive-billing distribution",
                subcategory_support_n=0,
                category_support_n=0,
                category_unique_properties=0,
                support=support,
                confidence="low",
                calibration_level="global",
                calibration_n=bounds.n,
                historical_range=self.historical_global_range,
                subcategory_weight=0.0,
                warnings=("Global fallback used because the category has no fitted support.",),
            )

        parent = self.point_model.category_stats[category]
        support = parent
        point = parent.median
        weight = 0.0
        evidence_tier = EvidenceTier.parent_category_fallback
        fallback_reason = (
            "subcategory was missing or unknown; parent category supplied the estimate"
            if subcategory == UNKNOWN_SUBCATEGORY
            else "subcategory was absent from fitted support; parent category supplied the estimate"
        )
        estimate_basis = "service-category median"
        subcategory_support_n = 0
        sub_key = _subcategory_key(category, subcategory)
        sub_stat = self.point_model.subcategory_stats.get(sub_key)
        if subcategory != UNKNOWN_SUBCATEGORY and sub_stat is not None:
            weight = sub_stat.n_events / (
                sub_stat.n_events + self.point_model.shrinkage_strength
            )
            point = weight * sub_stat.median + (1.0 - weight) * parent.median
            support = sub_stat
            subcategory_support_n = sub_stat.n_events
            if sub_stat.n_events >= SUPPORTED_SUBCATEGORY_MIN_EVENTS:
                evidence_tier = EvidenceTier.supported_subcategory
                fallback_reason = (
                    "recognized subcategory meets the governed support threshold; "
                    "the selected partial-pooling formula remains applied"
                )
            else:
                evidence_tier = EvidenceTier.partially_pooled_subcategory
                fallback_reason = (
                    "recognized subcategory is below the governed support threshold "
                    "and borrows from its parent category"
                )
            estimate_basis = "subcategory median partially pooled toward service category"

        bounds = self.calibrator.global_bounds
        calibration_level = "global"
        if (
            sub_key in self.calibrator.subcategory_bounds
            and evidence_tier
            in {
                EvidenceTier.supported_subcategory,
                EvidenceTier.partially_pooled_subcategory,
            }
        ):
            bounds = self.calibrator.subcategory_bounds[sub_key]
            calibration_level = "subcategory"
        elif category in self.calibrator.category_bounds:
            bounds = self.calibrator.category_bounds[category]
            calibration_level = "service_category"

        low = max(0.0, float(point) * bounds.lower_factor)
        high = float(point) * bounds.upper_factor
        confidence = _confidence(support, bounds.n)
        historical = self.historical_subcategory_ranges.get(sub_key)
        if historical is None:
            historical = self.historical_category_ranges.get(category)
        warnings: list[str] = []
        if evidence_tier == EvidenceTier.parent_category_fallback and subcategory != UNKNOWN_SUBCATEGORY:
            warnings.append("Subcategory was unseen in point-fit data; category fallback used.")
        if support.n_properties <= 1:
            warnings.append("Support is concentrated in one property; confidence remains low.")
        return PositiveBillingPrediction(
            point_estimate=float(point),
            interval_low=low,
            interval_high=high,
            fallback_level=evidence_tier.value,
            evidence_tier=evidence_tier,
            fallback_reason=fallback_reason,
            estimate_basis=estimate_basis,
            subcategory_support_n=subcategory_support_n,
            category_support_n=parent.n_events,
            category_unique_properties=parent.n_properties,
            support=support,
            confidence=confidence,
            calibration_level=calibration_level,
            calibration_n=bounds.n,
            historical_range=historical,
            subcategory_weight=float(weight),
            warnings=tuple(warnings),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the fitted estimator without exposing row-level data."""

        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "target_definition": self.target_definition,
            "model_version": self.model_version,
            "calibration_version": self.calibration_version,
            "validation_version": self.validation_version,
            "request_time_features": list(OFFICIAL_REQUEST_TIME_FEATURES),
            "evidence_policy": {
                "supported_subcategory_min_events": SUPPORTED_SUBCATEGORY_MIN_EVENTS,
                "source": "serialized_point_fit_support_only",
            },
            "data_snapshot_date": self.data_snapshot_date,
            "n_point_fit": self.n_point_fit,
            "n_calibration": self.n_calibration,
            "point_fit_end": self.point_fit_end,
            "calibration_start": self.calibration_start,
            "calibration_end": self.calibration_end,
            "point_model": {
                "global_median": self.point_model.global_median,
                "global_support": asdict(self.point_model.global_support),
                "shrinkage_strength": self.point_model.shrinkage_strength,
                "category_stats": {
                    key: asdict(value) for key, value in self.point_model.category_stats.items()
                },
                "subcategory_stats": {
                    key: asdict(value) for key, value in self.point_model.subcategory_stats.items()
                },
            },
            "calibrator": {
                "coverage_level": self.calibrator.coverage_level,
                "global_bounds": asdict(self.calibrator.global_bounds),
                "category_bounds": {
                    key: asdict(value) for key, value in self.calibrator.category_bounds.items()
                },
                "subcategory_bounds": {
                    key: asdict(value) for key, value in self.calibrator.subcategory_bounds.items()
                },
            },
            "historical_category_ranges": {
                key: asdict(value) for key, value in self.historical_category_ranges.items()
            },
            "historical_subcategory_ranges": {
                key: asdict(value) for key, value in self.historical_subcategory_ranges.items()
            },
            "historical_global_range": asdict(self.historical_global_range),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        payload["artifact_id"] = sha256(canonical.encode("utf-8")).hexdigest()[:16]
        return payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PositiveBillingEstimator":
        """Rehydrate a validated estimator artifact."""

        if payload.get("schema_version") != ARTIFACT_SCHEMA_VERSION:
            raise ValueError("unsupported positive-billing artifact schema")
        if tuple(payload.get("request_time_features", ())) != OFFICIAL_REQUEST_TIME_FEATURES:
            raise ValueError("artifact request-time feature contract does not match production")
        policy = payload.get("evidence_policy", {})
        if int(policy.get("supported_subcategory_min_events", -1)) != SUPPORTED_SUBCATEGORY_MIN_EVENTS:
            raise ValueError("artifact evidence policy does not match production")
        point = payload["point_model"]
        calibrator = payload["calibrator"]
        return cls(
            point_model=PointModel(
                global_median=float(point["global_median"]),
                global_support=SupportStat(**point["global_support"]),
                shrinkage_strength=float(point["shrinkage_strength"]),
                category_stats={
                    str(key): SupportStat(**value)
                    for key, value in point["category_stats"].items()
                },
                subcategory_stats={
                    str(key): SupportStat(**value)
                    for key, value in point["subcategory_stats"].items()
                },
            ),
            calibrator=SplitConformalCalibrator(
                coverage_level=float(calibrator["coverage_level"]),
                global_bounds=CalibrationBounds(**calibrator["global_bounds"]),
                category_bounds={
                    str(key): CalibrationBounds(**value)
                    for key, value in calibrator["category_bounds"].items()
                },
                subcategory_bounds={
                    str(key): CalibrationBounds(**value)
                    for key, value in calibrator["subcategory_bounds"].items()
                },
            ),
            historical_category_ranges={
                str(key): HistoricalRange(**value)
                for key, value in payload.get("historical_category_ranges", {}).items()
            },
            historical_subcategory_ranges={
                str(key): HistoricalRange(**value)
                for key, value in payload.get("historical_subcategory_ranges", {}).items()
            },
            historical_global_range=HistoricalRange(**payload["historical_global_range"]),
            n_point_fit=int(payload["n_point_fit"]),
            n_calibration=int(payload["n_calibration"]),
            point_fit_end=payload.get("point_fit_end"),
            calibration_start=payload.get("calibration_start"),
            calibration_end=payload.get("calibration_end"),
            data_snapshot_date=str(payload.get("data_snapshot_date", "unknown")),
            target_definition=str(payload.get("target_definition", TARGET_DEFINITION)),
            model_version=str(payload.get("model_version", MODEL_VERSION)),
            calibration_version=str(payload.get("calibration_version", CALIBRATION_VERSION)),
            validation_version=str(payload.get("validation_version", VALIDATION_VERSION)),
            schema_version=str(payload["schema_version"]),
            artifact_id=str(payload.get("artifact_id", "")),
        )


def _subcategory_key(category: str, subcategory: str | None) -> str:
    return f"{category}/{subcategory or UNKNOWN_SUBCATEGORY}"


def _support_stat(group: pd.DataFrame) -> SupportStat:
    n = int(len(group))
    properties = group.get("property_id", pd.Series(index=group.index, dtype="object"))
    vendors = group.get("vendor_id", pd.Series(index=group.index, dtype="object"))

    def concentration(values: pd.Series) -> float:
        usable = values.dropna().astype(str)
        return float(usable.value_counts().max() / n) if n and not usable.empty else 1.0

    dates = group["_date"].dropna()
    span = int((dates.max() - dates.min()).days) if len(dates) > 1 else 0
    dollars = group["_cost"].astype(float)
    total = float(dollars.sum())
    largest_dollar_share = float(dollars.max() / total) if total > 0 else 1.0
    return SupportStat(
        median=float(dollars.median()),
        n_events=n,
        n_properties=int(properties.dropna().astype(str).nunique()),
        n_vendors=int(vendors.dropna().astype(str).nunique()),
        largest_property_row_share=concentration(properties),
        largest_vendor_row_share=concentration(vendors),
        largest_observation_dollar_share=largest_dollar_share,
        date_span_days=span,
    )


def fit_point_model(frame: pd.DataFrame, shrinkage_strength: float) -> PointModel:
    """Fit the hierarchical median model on one proper-training frame."""

    if shrinkage_strength <= 0:
        raise ValueError("shrinkage_strength must be positive")
    category_stats = {
        str(key): _support_stat(group) for key, group in frame.groupby("_category")
    }
    subcategory_stats = {
        _subcategory_key(str(category), str(subcategory)): _support_stat(group)
        for (category, subcategory), group in frame.groupby(
            ["_category", "_subcategory"], dropna=False
        )
        if str(subcategory) != UNKNOWN_SUBCATEGORY
    }
    return PointModel(
        global_median=float(frame["_cost"].median()),
        global_support=_support_stat(frame),
        shrinkage_strength=float(shrinkage_strength),
        category_stats=category_stats,
        subcategory_stats=subcategory_stats,
    )


def predict_point_model(model: PointModel, frame: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    """Vector prediction helper used by evaluation and calibration."""

    predictions: list[float] = []
    fallbacks: list[str] = []
    for category, subcategory in frame[["_category", "_subcategory"]].itertuples(
        index=False, name=None
    ):
        parent = model.category_stats.get(str(category))
        if parent is None:
            predictions.append(model.global_median)
            fallbacks.append(EvidenceTier.global_fallback.value)
            continue
        key = _subcategory_key(str(category), str(subcategory))
        child = model.subcategory_stats.get(key)
        if child is None or str(subcategory) == UNKNOWN_SUBCATEGORY:
            predictions.append(parent.median)
            fallbacks.append(EvidenceTier.parent_category_fallback.value)
            continue
        weight = child.n_events / (child.n_events + model.shrinkage_strength)
        predictions.append(weight * child.median + (1.0 - weight) * parent.median)
        fallbacks.append(
            EvidenceTier.supported_subcategory.value
            if child.n_events >= SUPPORTED_SUBCATEGORY_MIN_EVENTS
            else EvidenceTier.partially_pooled_subcategory.value
        )
    return np.asarray(predictions, dtype=float), fallbacks


def _grouped_folds(groups: pd.Series, n_folds: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    values = groups.astype("string")
    unique = sorted(values.dropna().unique().tolist())
    if len(unique) < 2:
        return []
    n_folds = min(n_folds, len(unique))
    buckets = [unique[index::n_folds] for index in range(n_folds)]
    positions = np.arange(len(values))
    return [
        (positions[~values.isin(bucket).to_numpy()], positions[values.isin(bucket).to_numpy()])
        for bucket in buckets
        if values.isin(bucket).any() and (~values.isin(bucket)).any()
    ]


def _chronological_split(frame: pd.DataFrame, fraction: float) -> tuple[np.ndarray, np.ndarray]:
    dates = pd.to_datetime(frame["_date"], errors="coerce")
    valid = dates.notna().to_numpy()
    positions = np.arange(len(frame))
    usable = positions[valid]
    if len(usable) < 4 or dates.dropna().nunique() < 2:
        cut = max(1, min(len(frame) - 1, int(np.floor(fraction * len(frame)))))
        return positions[:cut], positions[cut:]
    ordered = usable[np.argsort(dates.to_numpy()[usable], kind="stable")]
    cut_position = max(1, min(len(ordered) - 1, int(np.floor(fraction * len(ordered)))))
    cutoff = dates.iloc[ordered[cut_position - 1]]
    train = positions[valid & (dates <= cutoff).to_numpy()]
    test = positions[valid & (dates > cutoff).to_numpy()]
    if not len(test):
        return ordered[:cut_position], ordered[cut_position:]
    return train, test


def select_shrinkage_strength(
    frame: pd.DataFrame,
    grid: Sequence[float] = DEFAULT_SHRINKAGE_GRID,
) -> float:
    """Select shrinkage using only the supplied proper-training rows.

    Property-held-out folds are primary.  One internal future-time split is
    included when dates permit.  The caller must never pass calibration or
    outer-test rows.
    """

    candidates = [float(value) for value in grid if float(value) > 0]
    if not candidates:
        raise ValueError("shrinkage grid has no positive candidates")
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    if "property_id" in frame:
        folds.extend(_grouped_folds(frame["property_id"], n_folds=3))
    time_train, time_test = _chronological_split(frame, 0.75)
    if len(time_train) and len(time_test):
        folds.append((time_train, time_test))
    if not folds:
        return candidates[0]

    scores: list[tuple[float, float]] = []
    for strength in candidates:
        fold_mae: list[float] = []
        for train_idx, test_idx in folds:
            train = frame.iloc[train_idx]
            test = frame.iloc[test_idx]
            model = fit_point_model(train, strength)
            predicted, _ = predict_point_model(model, test)
            fold_mae.append(float(np.mean(np.abs(test["_cost"].to_numpy(float) - predicted))))
        scores.append((float(np.mean(fold_mae)), strength))
    return min(scores)[1]


def _fixed_tail_bounds(scores: Sequence[float], coverage_level: float) -> CalibrationBounds:
    values = np.sort(np.asarray(scores, dtype=float))
    values = values[np.isfinite(values)]
    if values.size < 2:
        raise ValueError("split conformal calibration needs at least two residuals")
    alpha = 1.0 - coverage_level
    alpha_lower = alpha / 2.0
    alpha_upper = alpha / 2.0
    n = values.size
    lower_rank = max(1, int(np.floor((n + 1) * alpha_lower)))
    upper_rank = min(n, int(np.ceil((n + 1) * (1.0 - alpha_upper))))
    return CalibrationBounds(
        lower_log_residual=float(values[lower_rank - 1]),
        upper_log_residual=float(values[upper_rank - 1]),
        n=int(n),
    )


def fit_calibrator(
    model: PointModel,
    calibration: pd.DataFrame,
    *,
    coverage_level: float = COVERAGE_LEVEL,
) -> SplitConformalCalibrator:
    """Calibrate fixed-tail log residuals for the exact supplied point model."""

    predicted, _ = predict_point_model(model, calibration)
    actual = calibration["_cost"].to_numpy(dtype=float)
    scores = np.log(actual / predicted)
    global_bounds = _fixed_tail_bounds(scores, coverage_level)
    work = calibration[["_category", "_subcategory"]].copy()
    work["_score"] = scores
    category_bounds: dict[str, CalibrationBounds] = {}
    for category, group in work.groupby("_category"):
        if len(group) >= CONDITIONAL_CATEGORY_CALIBRATION_MIN:
            category_bounds[str(category)] = _fixed_tail_bounds(group["_score"], coverage_level)
    subcategory_bounds: dict[str, CalibrationBounds] = {}
    for (category, subcategory), group in work.groupby(["_category", "_subcategory"]):
        if (
            str(subcategory) != UNKNOWN_SUBCATEGORY
            and len(group) >= CONDITIONAL_SUBCATEGORY_CALIBRATION_MIN
        ):
            subcategory_bounds[_subcategory_key(str(category), str(subcategory))] = (
                _fixed_tail_bounds(group["_score"], coverage_level)
            )
    return SplitConformalCalibrator(
        coverage_level=coverage_level,
        global_bounds=global_bounds,
        category_bounds=category_bounds,
        subcategory_bounds=subcategory_bounds,
    )


def _historical_ranges(
    frame: pd.DataFrame,
) -> tuple[HistoricalRange, dict[str, HistoricalRange], dict[str, HistoricalRange]]:
    global_low, global_high = np.quantile(frame["_cost"], [0.10, 0.90])
    global_range = HistoricalRange(
        low=float(global_low),
        high=float(global_high),
        n=int(len(frame)),
        level="global",
    )
    categories: dict[str, HistoricalRange] = {}
    for category, group in frame.groupby("_category"):
        if len(group) < HISTORICAL_RANGE_MIN:
            continue
        low, high = np.quantile(group["_cost"], [0.10, 0.90])
        categories[str(category)] = HistoricalRange(
            low=float(low), high=float(high), n=int(len(group)), level="service_category"
        )
    subcategories: dict[str, HistoricalRange] = {}
    for (category, subcategory), group in frame.groupby(["_category", "_subcategory"]):
        if str(subcategory) == UNKNOWN_SUBCATEGORY or len(group) < HISTORICAL_RANGE_MIN:
            continue
        low, high = np.quantile(group["_cost"], [0.10, 0.90])
        subcategories[_subcategory_key(str(category), str(subcategory))] = HistoricalRange(
            low=float(low), high=float(high), n=int(len(group)), level="subcategory"
        )
    return global_range, categories, subcategories


def fit_positive_billing_estimator(
    frame: pd.DataFrame,
    *,
    data_snapshot_date: str = "unknown",
    shrinkage_grid: Sequence[float] = DEFAULT_SHRINKAGE_GRID,
) -> PositiveBillingEstimator:
    """Fit the authoritative point model and untouched calibration partition."""

    work = prepare_training_frame(frame)
    point_idx, calibration_idx = _chronological_split(work, 0.80)
    point_fit = work.iloc[point_idx].reset_index(drop=True)
    calibration = work.iloc[calibration_idx].reset_index(drop=True)
    if len(point_fit) < 2 or len(calibration) < 2:
        raise ValueError("insufficient rows for point-fit/calibration separation")
    strength = select_shrinkage_strength(point_fit, shrinkage_grid)
    point_model = fit_point_model(point_fit, strength)
    calibrator = fit_calibrator(point_model, calibration)
    global_range, category_ranges, subcategory_ranges = _historical_ranges(work)
    point_dates = point_fit["_date"].dropna()
    calibration_dates = calibration["_date"].dropna()
    estimator = PositiveBillingEstimator(
        point_model=point_model,
        calibrator=calibrator,
        historical_category_ranges=category_ranges,
        historical_subcategory_ranges=subcategory_ranges,
        historical_global_range=global_range,
        n_point_fit=int(len(point_fit)),
        n_calibration=int(len(calibration)),
        point_fit_end=(point_dates.max().date().isoformat() if not point_dates.empty else None),
        calibration_start=(
            calibration_dates.min().date().isoformat() if not calibration_dates.empty else None
        ),
        calibration_end=(
            calibration_dates.max().date().isoformat() if not calibration_dates.empty else None
        ),
        data_snapshot_date=str(data_snapshot_date),
    )
    estimator.artifact_id = estimator.to_dict()["artifact_id"]
    return estimator


def save_estimator(estimator: PositiveBillingEstimator, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(estimator.to_dict(), indent=2) + "\n", encoding="utf-8")
    return output


def load_estimator(path: str | Path) -> PositiveBillingEstimator:
    return PositiveBillingEstimator.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _confidence(support: SupportStat, calibration_n: int) -> str:
    adequately_distributed = (
        support.n_events >= 30
        and support.n_properties >= 3
        and support.largest_property_row_share <= 0.50
        and support.date_span_days >= 90
        and calibration_n >= 30
    )
    return "medium" if adequately_distributed else "low"

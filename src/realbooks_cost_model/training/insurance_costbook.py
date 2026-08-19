"""Training controls for the authorized Insurance 2026 Q2 costbook.

The costbook is authoritative for governed base-cost and component targets, but
it is not an observed bid, invoice, transaction, final-paid outcome, or source
of geographic effects.  This module deliberately stays separate from the
positive-billing estimator because the two targets have incompatible grains.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


AUTHORITATIVE_COSTBOOK_ROLE = "authoritative_costbook_training_truth"
COSTBOOK_TARGET_CONTRACT_VERSION = "insurance-costbook-targets.v1"
COSTBOOK_EVALUATION_POLICY_VERSION = "insurance-costbook-grouped-evaluation.v1"
COSTBOOK_MODEL_VERSION = "insurance-costbook-hierarchy-ridge.v1"
DUPLICATE_FAMILY_ALGORITHM_VERSION = "insurance-item-family.v1"

TARGET_COLUMNS: Mapping[str, str] = {
    "unit_cost": "lump_sum_cost",
    "material_cost": "material_cost_per_unit",
    "labor_cost": "labor_cost_per_unit",
    "equipment_cost": "equipment_cost_per_unit",
    "manhours": "manhours_per_unit",
    "embedded_crew_rate": "embedded_hourly_rate",
}

REQUIRED_TRAINING_COLUMNS = frozenset(
    {
        "source_record_id",
        "source_file_sha256",
        "source_role",
        "training_eligible",
        "geography_precision",
        "category_normalized",
        "description_normalized",
        "scope_id",
        "work_action",
        "finish_tier",
        "material_class",
        "normalized_unit",
        "adjustment_semantic",
        "identity_conflict_group_id",
    }
)

_FAMILY_VARIANT_PATTERN = re.compile(
    r"\b(?:economy|standard|high|premium|custom|deluxe|builder|commercial|"
    r"residential|grade|quality|level)\b",
    flags=re.IGNORECASE,
)


class TrainingSafetyError(ValueError):
    """Raised when a frame would violate a training or evaluation firewall."""


def _boolean_series(values: pd.Series, *, field: str) -> pd.Series:
    if pd.api.types.is_bool_dtype(values):
        return values.fillna(False).astype(bool)
    normalized = values.astype("string").str.strip().str.lower()
    unknown = normalized.notna() & ~normalized.isin({"true", "false", "1", "0"})
    if unknown.any():
        examples = sorted(normalized.loc[unknown].dropna().unique().tolist())[:5]
        raise TrainingSafetyError(f"{field} has non-boolean values: {examples}")
    return normalized.isin({"true", "1"})


def _contains_synthetic(frame: pd.DataFrame) -> bool:
    for column in ("source_role", "source_type", "model_role"):
        if column in frame and frame[column].astype(str).str.lower().str.contains("synthetic").any():
            return True
    return False


def validate_costbook_training_rows(
    frame: pd.DataFrame,
    *,
    target: str = "unit_cost",
) -> pd.DataFrame:
    """Return the admitted rows for one compatible costbook target.

    The function fails closed on synthetic data, wrong roles, invented
    geography, unresolved identity conflicts, or a missing target field.  It
    never silently changes a row's eligibility decision.
    """

    if target not in TARGET_COLUMNS:
        raise TrainingSafetyError(f"unknown target: {target!r}")
    missing = REQUIRED_TRAINING_COLUMNS.difference(frame.columns)
    target_column = TARGET_COLUMNS[target]
    if target_column not in frame:
        missing = set(missing) | {target_column}
    if missing:
        raise TrainingSafetyError(f"training frame missing columns: {sorted(missing)}")
    if _contains_synthetic(frame):
        raise TrainingSafetyError("synthetic rows are forbidden in default training and evaluation")

    roles = set(frame["source_role"].dropna().astype(str).unique())
    if roles != {AUTHORITATIVE_COSTBOOK_ROLE}:
        raise TrainingSafetyError(
            "costbook targets require source_role="
            f"{AUTHORITATIVE_COSTBOOK_ROLE!r}; found {sorted(roles)}"
        )
    geo = set(frame["geography_precision"].dropna().astype(str).str.lower().unique())
    if geo != {"unknown"}:
        raise TrainingSafetyError(
            "Insurance costbook rows must retain geography_precision='unknown'; "
            f"found {sorted(geo)}"
        )

    eligible = _boolean_series(frame["training_eligible"], field="training_eligible")
    admitted = frame.loc[eligible].copy()
    if admitted.empty:
        raise TrainingSafetyError(f"no rows are eligible for target {target!r}")
    if admitted["identity_conflict_group_id"].notna().any():
        raise TrainingSafetyError("eligible rows cannot belong to unresolved identity-conflict groups")
    if admitted["normalized_unit"].isna().any():
        raise TrainingSafetyError("eligible rows cannot have unresolved units")
    unresolved_actions = admitted["work_action"].astype("string").str.strip().str.lower()
    if admitted["work_action"].isna().any() or unresolved_actions.isin(
        {"unresolved", "unspecified"}
    ).any():
        raise TrainingSafetyError("eligible rows cannot have unresolved work actions")
    has_scope_or_category = admitted["scope_id"].notna() | admitted[
        "category_normalized"
    ].notna()
    if not has_scope_or_category.all():
        raise TrainingSafetyError("eligible rows require a controlled scope or approved category")

    target_values = pd.to_numeric(admitted[target_column], errors="coerce")
    admitted = admitted.loc[target_values.notna()].copy()
    admitted[target_column] = target_values.loc[admitted.index]
    if target == "unit_cost":
        adjustment = admitted["adjustment_semantic"].fillna("none").astype(str)
        admitted = admitted.loc[
            admitted[target_column].gt(0)
            & ~adjustment.isin(
                {"deduction", "credit", "deduction_or_credit", "negative_adjustment"}
            )
        ].copy()
    if admitted.empty:
        raise TrainingSafetyError(f"no compatible nonmissing values remain for target {target!r}")
    return admitted.reset_index(drop=True)


def _family_label(category: object, description: object) -> str:
    raw = f"{category or ''}|{description or ''}".lower()
    raw = _FAMILY_VARIANT_PATTERN.sub(" ", raw)
    return " ".join(re.sub(r"[^a-z0-9|]+", " ", raw).split())


def stable_family_id(category: object, description: object) -> str:
    """Hash a conservative item family that excludes finish-tier variants."""

    payload = f"{DUPLICATE_FAMILY_ALGORITHM_VERSION}|{_family_label(category, description)}"
    return f"ifam_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:20]}"


def assign_grouped_partitions(
    frame: pd.DataFrame,
    *,
    evaluation_fraction: float = 0.20,
    calibration_fraction: float = 0.10,
) -> pd.DataFrame:
    """Assign deterministic family-level train/calibration/evaluation splits."""

    if not 0 < evaluation_fraction < 1:
        raise ValueError("evaluation_fraction must be between 0 and 1")
    if not 0 <= calibration_fraction < 1:
        raise ValueError("calibration_fraction must be between 0 and 1")
    if evaluation_fraction + calibration_fraction >= 1:
        raise ValueError("evaluation and calibration fractions must sum to less than 1")
    required = {"category_normalized", "description_normalized"}
    missing = required.difference(frame.columns)
    if missing:
        raise TrainingSafetyError(f"cannot build family split without {sorted(missing)}")

    result = frame.copy()
    result["evaluation_group_id"] = [
        stable_family_id(category, description)
        for category, description in zip(
            result["category_normalized"], result["description_normalized"], strict=True
        )
    ]
    evaluation_cutoff = int(round(evaluation_fraction * 10_000))
    calibration_cutoff = evaluation_cutoff + int(round(calibration_fraction * 10_000))

    def partition(family_id: str) -> str:
        bucket = int(hashlib.sha256(family_id.encode("utf-8")).hexdigest()[:8], 16) % 10_000
        if bucket < evaluation_cutoff:
            return "evaluation"
        if bucket < calibration_cutoff:
            return "calibration"
        return "training"

    result["partition"] = result["evaluation_group_id"].map(partition)
    assert_partition_disjoint(result)
    return result


def assert_partition_disjoint(frame: pd.DataFrame) -> None:
    """Raise when any item family appears in multiple partitions."""

    required = {"evaluation_group_id", "partition"}
    missing = required.difference(frame.columns)
    if missing:
        raise TrainingSafetyError(f"partition audit missing columns: {sorted(missing)}")
    split_counts = frame.groupby("evaluation_group_id", dropna=False)["partition"].nunique()
    leaking = split_counts.loc[split_counts.gt(1)]
    if not leaking.empty:
        raise TrainingSafetyError(
            f"duplicate/assembly-family leakage detected in {len(leaking)} groups"
        )


def source_balanced_family_weights(
    frame: pd.DataFrame,
    *,
    source_column: str = "source_file_sha256",
) -> pd.Series:
    """Give every source equal mass and every family equal mass within source.

    Exact/repeated rows divide, rather than multiply, their family's mass.  The
    returned weights sum to one, making the aggregate invariant to row cloning.
    """

    required = {source_column, "evaluation_group_id"}
    missing = required.difference(frame.columns)
    if missing:
        raise TrainingSafetyError(f"weighting frame missing columns: {sorted(missing)}")
    if frame.empty:
        raise TrainingSafetyError("cannot weight an empty frame")
    if frame[source_column].isna().any() or frame["evaluation_group_id"].isna().any():
        raise TrainingSafetyError("source and family identifiers cannot be missing")

    source_count = frame[source_column].nunique()
    families_per_source = frame.groupby(source_column)["evaluation_group_id"].transform("nunique")
    rows_per_family = frame.groupby([source_column, "evaluation_group_id"])[
        "evaluation_group_id"
    ].transform("size")
    weights = 1.0 / (source_count * families_per_source * rows_per_family)
    return weights.astype(float)


def _weighted_median(values: pd.Series, weights: pd.Series) -> float:
    order = np.argsort(values.to_numpy(dtype=float), kind="mergesort")
    ordered_values = values.to_numpy(dtype=float)[order]
    ordered_weights = weights.to_numpy(dtype=float)[order]
    midpoint = ordered_weights.sum() / 2
    position = int(np.searchsorted(np.cumsum(ordered_weights), midpoint, side="left"))
    return float(ordered_values[min(position, len(ordered_values) - 1)])


@dataclass
class HierarchicalCostbookRegressor:
    """Explainable source-unit lookup with deterministic fallback levels."""

    target_column: str = "lump_sum_cost"

    def __post_init__(self) -> None:
        self._tables: list[tuple[str, tuple[str, ...], dict[tuple[str, ...], float]]] = []
        self._global: float | None = None

    @staticmethod
    def _key_frame(frame: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame:
        return frame.loc[:, list(columns)].fillna("<missing>").astype(str)

    def fit(self, frame: pd.DataFrame, weights: pd.Series | None = None) -> "HierarchicalCostbookRegressor":
        if frame.empty:
            raise TrainingSafetyError("cannot fit hierarchy on an empty frame")
        target = pd.to_numeric(frame[self.target_column], errors="coerce")
        if target.isna().any():
            raise TrainingSafetyError(f"{self.target_column} contains missing/non-numeric values")
        fit_weights = (
            pd.Series(np.ones(len(frame)), index=frame.index, dtype=float)
            if weights is None
            else pd.Series(weights, index=frame.index, dtype=float)
        )
        if fit_weights.le(0).any() or not np.isfinite(fit_weights).all():
            raise TrainingSafetyError("training weights must be finite and positive")

        levels: tuple[tuple[str, tuple[str, ...]], ...] = (
            (
                "exact_scope_action_unit_tier_material",
                ("scope_id", "work_action", "normalized_unit", "finish_tier", "material_class"),
            ),
            ("scope_action_unit", ("scope_id", "work_action", "normalized_unit")),
            (
                "category_action_unit",
                ("category_normalized", "work_action", "normalized_unit"),
            ),
            ("action_unit", ("work_action", "normalized_unit")),
            ("unit", ("normalized_unit",)),
        )
        self._tables = []
        working = frame.copy()
        working["__target"] = target
        working["__weight"] = fit_weights
        for name, columns in levels:
            keys = self._key_frame(working, columns)
            keyed = working.assign(**{f"__key_{i}": keys[column] for i, column in enumerate(columns)})
            key_columns = [f"__key_{i}" for i in range(len(columns))]
            table: dict[tuple[str, ...], float] = {}
            for key, group in keyed.groupby(key_columns, sort=True, dropna=False):
                tuple_key = tuple(str(item) for item in (key if isinstance(key, tuple) else (key,)))
                table[tuple_key] = _weighted_median(group["__target"], group["__weight"])
            self._tables.append((name, columns, table))
        self._global = _weighted_median(target, fit_weights)
        return self

    def predict(self, frame: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
        if self._global is None:
            raise TrainingSafetyError("hierarchy must be fitted before prediction")
        predictions: list[float] = []
        levels: list[str] = []
        for _, row in frame.iterrows():
            selected = self._global
            selected_level = "global"
            for name, columns, table in self._tables:
                key = tuple(str(row.get(column, "<missing>")) if pd.notna(row.get(column)) else "<missing>" for column in columns)
                if key in table:
                    selected = table[key]
                    selected_level = name
                    break
            predictions.append(float(selected))
            levels.append(selected_level)
        return np.asarray(predictions, dtype=float), levels


class InterpretableCostbookRidge:
    """Log-linear costbook model that intentionally excludes geography fields."""

    categorical_features = (
        "category_normalized",
        "work_action",
        "normalized_unit",
        "finish_tier",
        "material_class",
        "crew_trade",
    )
    numeric_features = ("manhours_per_unit", "embedded_hourly_rate")

    def __init__(self, *, alpha: float = 10.0) -> None:
        categorical = Pipeline(
            [
                ("impute", SimpleImputer(strategy="constant", fill_value="<missing>")),
                ("encode", OneHotEncoder(handle_unknown="ignore", min_frequency=2)),
            ]
        )
        numeric = Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
            ]
        )
        self.pipeline = Pipeline(
            [
                (
                    "features",
                    ColumnTransformer(
                        [
                            ("categorical", categorical, list(self.categorical_features)),
                            ("numeric", numeric, list(self.numeric_features)),
                        ]
                    ),
                ),
                ("model", Ridge(alpha=alpha)),
            ]
        )

    def _features(self, frame: pd.DataFrame) -> pd.DataFrame:
        result = frame.copy()
        for column in self.categorical_features:
            if column not in result:
                result[column] = pd.NA
            result[column] = result[column].astype("object").where(
                result[column].notna(), np.nan
            )
        for column in self.numeric_features:
            if column not in result:
                result[column] = np.nan
            result[column] = pd.to_numeric(result[column], errors="coerce")
        return result.loc[:, [*self.categorical_features, *self.numeric_features]]

    def fit(
        self,
        frame: pd.DataFrame,
        target: pd.Series,
        weights: pd.Series | None = None,
    ) -> "InterpretableCostbookRidge":
        y = pd.to_numeric(target, errors="raise").to_numpy(dtype=float)
        if np.any(y <= 0):
            raise TrainingSafetyError("log-linear unit-cost training requires positive targets")
        fit_kwargs: dict[str, Any] = {}
        if weights is not None:
            fit_kwargs["model__sample_weight"] = np.asarray(weights, dtype=float)
        self.pipeline.fit(self._features(frame), np.log1p(y), **fit_kwargs)
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        prediction = np.expm1(self.pipeline.predict(self._features(frame)))
        return np.maximum(prediction, 0.0)


def regression_metrics(
    actual: Iterable[float],
    predicted: Iterable[float],
    *,
    weights: Iterable[float] | None = None,
) -> dict[str, float | int]:
    """Return the governed point-error metric set."""

    y = np.asarray(list(actual), dtype=float)
    p = np.asarray(list(predicted), dtype=float)
    if len(y) == 0 or len(y) != len(p):
        raise ValueError("actual and predicted must be equal-length nonempty arrays")
    absolute_error = np.abs(y - p)
    metric_weights = np.ones(len(y), dtype=float) if weights is None else np.asarray(list(weights), dtype=float)
    if len(metric_weights) != len(y) or metric_weights.sum() <= 0:
        raise ValueError("weights must align and have positive total mass")
    return {
        "n": int(len(y)),
        "mae": float(absolute_error.mean()),
        "median_absolute_error": float(np.median(absolute_error)),
        "weighted_mae": float(np.average(absolute_error, weights=metric_weights)),
        "underestimation_rate": float(np.mean(p < y)),
        "p90_absolute_error": float(np.quantile(absolute_error, 0.90)),
        "p95_absolute_error": float(np.quantile(absolute_error, 0.95)),
    }


def segmented_regression_metrics(
    frame: pd.DataFrame,
    actual: pd.Series,
    predicted: Iterable[float],
    weights: pd.Series,
) -> dict[str, dict[str, dict[str, float | int]]]:
    """Return deterministic metrics for every required evaluation segment.

    Conflict status remains visible even though unresolved conflicts are barred
    from the admitted target.  This makes the resulting zero-conflict
    evaluation population an audited fact rather than an implicit filter.
    """

    working = frame.copy()
    working["__actual"] = np.asarray(actual, dtype=float)
    working["__predicted"] = np.asarray(list(predicted), dtype=float)
    working["__weight"] = np.asarray(weights, dtype=float)
    working["cost_range"] = pd.cut(
        working["__actual"],
        bins=[-np.inf, 50, 250, 1000, 5000, np.inf],
        labels=["<=50", "50-250", "250-1000", "1000-5000", ">5000"],
        right=True,
    ).astype("string")
    duplicate = working.get("duplicate_group_id", pd.Series(pd.NA, index=working.index))
    conflict = working.get(
        "identity_conflict_group_id", pd.Series(pd.NA, index=working.index)
    )
    working["duplicate_conflict_status"] = np.select(
        [conflict.notna(), duplicate.notna()],
        ["identity_conflict", "exact_duplicate"],
        default="unique",
    )
    reporting = working.get("reporting_eligible", pd.Series(False, index=working.index))
    working["reporting_eligibility"] = _boolean_series(
        reporting, field="reporting_eligible"
    ).map({True: "eligible", False: "ineligible"})

    dimensions = {
        "scope": working.get("scope_id", pd.Series(pd.NA, index=working.index)),
        "work_action": working["work_action"],
        "unit": working["normalized_unit"],
        "cost_range": working["cost_range"],
        "source": working["source_file_sha256"],
        "duplicate_conflict_status": working["duplicate_conflict_status"],
        "reporting_eligibility": working["reporting_eligibility"],
    }
    result: dict[str, dict[str, dict[str, float | int]]] = {}
    for dimension, values in dimensions.items():
        labels = values.astype("string").fillna("<unresolved>")
        result[dimension] = {}
        for label in sorted(labels.unique().tolist()):
            mask = labels.eq(label).to_numpy()
            result[dimension][str(label)] = regression_metrics(
                working.loc[mask, "__actual"],
                working.loc[mask, "__predicted"],
                weights=working.loc[mask, "__weight"],
            )
    return result


def evaluate_costbook_models(frame: pd.DataFrame) -> dict[str, Any]:
    """Evaluate hierarchy and ridge models on a deterministic family split."""

    admitted = validate_costbook_training_rows(frame, target="unit_cost")
    split = assign_grouped_partitions(admitted)
    training = split.loc[split["partition"].eq("training")].copy()
    evaluation = split.loc[split["partition"].eq("evaluation")].copy()
    if training.empty or evaluation.empty:
        raise TrainingSafetyError("grouped split produced an empty training or evaluation partition")
    training_weights = source_balanced_family_weights(training)
    evaluation_weights = source_balanced_family_weights(evaluation)

    hierarchy = HierarchicalCostbookRegressor().fit(training, training_weights)
    hierarchy_prediction, fallback_levels = hierarchy.predict(evaluation)
    ridge = InterpretableCostbookRidge().fit(
        training,
        training["lump_sum_cost"],
        training_weights,
    )
    ridge_prediction = ridge.predict(evaluation)
    actual = pd.to_numeric(evaluation["lump_sum_cost"], errors="raise")
    assert_partition_disjoint(split)

    hierarchy_segments = segmented_regression_metrics(
        evaluation, actual, hierarchy_prediction, evaluation_weights
    )
    ridge_segments = segmented_regression_metrics(
        evaluation, actual, ridge_prediction, evaluation_weights
    )

    return {
        "target_contract_version": COSTBOOK_TARGET_CONTRACT_VERSION,
        "evaluation_policy_version": COSTBOOK_EVALUATION_POLICY_VERSION,
        "model_version": COSTBOOK_MODEL_VERSION,
        "target": "lump_sum_cost_per_normalized_source_unit",
        "split": {
            "algorithm": DUPLICATE_FAMILY_ALGORITHM_VERSION,
            "row_counts": {str(key): int(value) for key, value in split["partition"].value_counts().sort_index().items()},
            "family_counts": {str(key): int(value) for key, value in split.groupby("partition")["evaluation_group_id"].nunique().sort_index().items()},
            "family_overlap_count": 0,
        },
        "models": {
            "costbook_deterministic_hierarchy": {
                "metrics": regression_metrics(actual, hierarchy_prediction, weights=evaluation_weights),
                "segmented_metrics": hierarchy_segments,
                "fallback_level_counts": {
                    str(key): int(value)
                    for key, value in pd.Series(fallback_levels).value_counts().sort_index().items()
                },
            },
            "costbook_interpretable_ridge": {
                "metrics": regression_metrics(actual, ridge_prediction, weights=evaluation_weights),
                "segmented_metrics": ridge_segments,
                "geography_features": [],
            },
            "existing_catalog_baseline": {
                "status": "not_evaluated_without_unit-consistent_scope_matches",
            },
            "costbook_plus_realbooks_allowance_calibration": {
                "status": "blocked_zero_admitted_realbooks_rows_and_no_approved_unit_bridge",
                "reason": (
                    "The authorized read-only export is available, but the strict adapter "
                    "admits zero rows; all six mapping-reachable historical items also lack "
                    "quantity, and no reviewed unit-compatible taxonomy bridge is approved."
                ),
            },
            "frozen_positive_billing_estimator": {
                "status": "not_scientifically_comparable",
                "reason": "billing-event amounts and source-unit costbook prices are incompatible targets",
            },
        },
        "controls": {
            "synthetic_rows": 0,
            "geographic_features": [],
            "source_balanced_family_weights": True,
            "evaluation_partition_rows_used_for_training": False,
            "reporting_eligibility_used_as_predictor": False,
            "reporting_calculation_outputs_used_for_training": False,
        },
    }

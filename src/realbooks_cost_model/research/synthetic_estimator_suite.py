"""Train, evaluate, serialize, and serve synthetic operational research models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    balanced_accuracy_score,
    brier_score_loss,
    log_loss,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID
from realbooks_cost_model.research.operational_features import (
    FEATURE_CONTRACT_VERSION,
    RESEARCH_MODEL_ROLE,
    ModelDataset,
    OperationalTables,
    prepare_research_datasets,
)
from realbooks_cost_model.synthetic.artifact_manifest import sha256_file

SUITE_VERSION = "operational-synthetic-research-suite.v1"
REGISTRY_VERSION = "synthetic-research-model-registry.v1"
EVALUATION_VERSION = "property-project-disjoint-synthetic-evaluation.v1"
INTERVAL_VERSION = "weighted-conditional-split-conformal.v1"


@dataclass(frozen=True)
class ResearchTrainingConfig:
    """Deterministic training and evaluation controls."""

    n_splits: int = 3
    test_fraction: float = 0.20
    calibration_fraction: float = 0.20
    coverage_level: float = 0.90
    high_cost_quantile: float = 0.90
    minimum_conditional_calibration_rows: int = 40
    max_iter: int = 90
    learning_rate: float = 0.06
    max_leaf_nodes: int = 31
    l2_regularization: float = 1.0
    seed: int = 20260727

    def validate(self) -> None:
        if self.n_splits < 1:
            raise ValueError("n_splits must be positive")
        if not 0 < self.test_fraction < 0.5:
            raise ValueError("test_fraction must be between 0 and 0.5")
        if not 0 < self.calibration_fraction < 0.5:
            raise ValueError("calibration_fraction must be between 0 and 0.5")
        if not 0 < self.coverage_level < 1:
            raise ValueError("coverage_level must be between 0 and 1")
        if not 0.5 < self.high_cost_quantile < 1:
            raise ValueError("high_cost_quantile must be above 0.5 and below 1")
        if self.minimum_conditional_calibration_rows < 10:
            raise ValueError("minimum conditional calibration rows is too small")
        if self.max_iter < 5:
            raise ValueError("max_iter must be at least 5")


@dataclass(frozen=True)
class PropertyProjectSplit:
    """One property-disjoint split expressed as project identifiers."""

    fit_project_ids: frozenset[str]
    calibration_project_ids: frozenset[str]
    test_project_ids: frozenset[str]
    fit_property_ids: frozenset[str]
    calibration_property_ids: frozenset[str]
    test_property_ids: frozenset[str]

    def validate(self) -> None:
        property_sets = (
            self.fit_property_ids,
            self.calibration_property_ids,
            self.test_property_ids,
        )
        project_sets = (
            self.fit_project_ids,
            self.calibration_project_ids,
            self.test_project_ids,
        )
        for sets, label in ((property_sets, "property"), (project_sets, "project")):
            if sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2]:
                raise ValueError(f"{label} split leakage")


@dataclass(frozen=True)
class ConditionalIntervalCalibrator:
    """Weighted absolute-residual split-conformal radii."""

    coverage_level: float
    global_radius: float
    condition_feature: str
    conditional_radii: dict[str, float]
    conditional_support: dict[str, int]
    lower_bound: float | None = 0.0
    version: str = INTERVAL_VERSION

    def interval(
        self,
        point: np.ndarray,
        conditions: pd.Series,
    ) -> tuple[np.ndarray, np.ndarray, list[str]]:
        radii: list[float] = []
        levels: list[str] = []
        for condition in conditions.fillna("unknown").astype(str):
            if condition in self.conditional_radii:
                radii.append(self.conditional_radii[condition])
                levels.append(f"conditional:{condition}")
            else:
                radii.append(self.global_radius)
                levels.append("global")
        radius = np.asarray(radii, dtype=float)
        low = point - radius
        if self.lower_bound is not None:
            low = np.maximum(self.lower_bound, low)
        return (low, point + radius, levels)


@dataclass
class ResearchModelArtifact:
    """One fitted research model with explicit nonproduction metadata."""

    name: str
    grain: str
    task: str
    target_name: str
    target_transform: str
    categorical_features: tuple[str, ...]
    numeric_features: tuple[str, ...]
    condition_feature: str
    pipeline: Pipeline
    model_version: str
    training_rows: int
    calibration_rows: int
    source_snapshot_sha256: str
    classes: tuple[str, ...] = ()
    high_cost_threshold: float | None = None
    calibrator: ConditionalIntervalCalibrator | None = None
    model_role: str = RESEARCH_MODEL_ROLE
    governed_pilot_baseline: str = PILOT_BASELINE_ID

    @property
    def feature_columns(self) -> tuple[str, ...]:
        return self.categorical_features + self.numeric_features

    def predict_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Predict with a stable research response schema."""
        missing = set(self.feature_columns) - set(frame.columns)
        if missing:
            raise ValueError(f"{self.name} missing features: {sorted(missing)}")
        features = frame.loc[:, self.feature_columns].copy()
        if self.task == "regression":
            raw = self.pipeline.predict(features)
            point = _inverse_target(raw, self.target_transform)
            result = pd.DataFrame({"point_estimate": point}, index=frame.index)
            if self.calibrator is not None:
                low, high, levels = self.calibrator.interval(
                    point,
                    frame[self.condition_feature],
                )
                result["interval_low"] = low
                result["interval_high"] = high
                result["interval_level"] = levels
            if self.name == "quote_to_final_adjustment":
                quote = pd.to_numeric(frame["initial_quote_total"], errors="coerce")
                result["predicted_adjustment_factor"] = point / quote.clip(lower=0.01)
            return result

        probability = self.pipeline.predict_proba(features)
        classes = tuple(str(value) for value in self.pipeline.named_steps["model"].classes_)
        result = pd.DataFrame(index=frame.index)
        for index, label in enumerate(classes):
            result[f"probability_{label}"] = probability[:, index]
        result["predicted_class"] = np.asarray(classes)[np.argmax(probability, axis=1)]
        if self.high_cost_threshold is not None:
            result["high_cost_threshold"] = self.high_cost_threshold
        return result


@dataclass(frozen=True)
class ResearchEstimatorSuite:
    """All future-state research models sharing one source snapshot."""

    models: dict[str, ResearchModelArtifact]
    source_snapshot_sha256: str
    training_config: ResearchTrainingConfig
    suite_version: str = SUITE_VERSION
    model_role: str = RESEARCH_MODEL_ROLE
    governed_pilot_baseline: str = PILOT_BASELINE_ID

    def predict(self, model_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        if model_name not in self.models:
            raise KeyError(f"unknown research model: {model_name}")
        return self.models[model_name].predict_frame(frame)


@dataclass(frozen=True)
class ResearchEvaluationResults:
    """Simulation-based model metrics, stress checks, and split audit."""

    metrics: pd.DataFrame
    stress_results: pd.DataFrame
    split_audit: pd.DataFrame
    model_role: str = RESEARCH_MODEL_ROLE
    evaluation_version: str = EVALUATION_VERSION


def property_project_split(
    projects: pd.DataFrame,
    *,
    seed: int,
    test_fraction: float,
    calibration_fraction: float,
) -> PropertyProjectSplit:
    """Create fit/calibration/test partitions with no property or project overlap."""
    required = {"synthetic_property_id", "synthetic_project_id"}
    missing = required - set(projects.columns)
    if missing:
        raise ValueError(f"projects missing split keys: {sorted(missing)}")
    frame = projects.loc[:, sorted(required)].drop_duplicates().reset_index(drop=True)
    groups = frame["synthetic_property_id"].astype(str).to_numpy()
    outer = GroupShuffleSplit(
        n_splits=1,
        test_size=test_fraction,
        random_state=seed,
    )
    development_index, test_index = next(outer.split(frame, groups=groups))
    development = frame.iloc[np.sort(development_index)].reset_index(drop=True)
    test = frame.iloc[np.sort(test_index)].reset_index(drop=True)
    inner_groups = development["synthetic_property_id"].astype(str).to_numpy()
    inner = GroupShuffleSplit(
        n_splits=1,
        test_size=calibration_fraction,
        random_state=seed + 1,
    )
    fit_index, calibration_index = next(
        inner.split(development, groups=inner_groups)
    )
    fit = development.iloc[np.sort(fit_index)]
    calibration = development.iloc[np.sort(calibration_index)]
    split = PropertyProjectSplit(
        fit_project_ids=frozenset(fit["synthetic_project_id"].astype(str)),
        calibration_project_ids=frozenset(
            calibration["synthetic_project_id"].astype(str)
        ),
        test_project_ids=frozenset(test["synthetic_project_id"].astype(str)),
        fit_property_ids=frozenset(fit["synthetic_property_id"].astype(str)),
        calibration_property_ids=frozenset(
            calibration["synthetic_property_id"].astype(str)
        ),
        test_property_ids=frozenset(test["synthetic_property_id"].astype(str)),
    )
    split.validate()
    return split


def evaluate_research_suite(
    tables: OperationalTables,
    *,
    config: ResearchTrainingConfig | None = None,
) -> ResearchEvaluationResults:
    """Evaluate every model on repeated property/project-disjoint synthetic splits."""
    cfg = config or ResearchTrainingConfig()
    cfg.validate()
    datasets = prepare_research_datasets(tables)
    metric_rows: list[dict[str, Any]] = []
    stress_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    source_digest = _source_snapshot_digest(tables.manifest)
    for fold_id in range(cfg.n_splits):
        split = property_project_split(
            tables.projects,
            seed=cfg.seed + fold_id * 101,
            test_fraction=cfg.test_fraction,
            calibration_fraction=cfg.calibration_fraction,
        )
        for name, dataset in datasets.items():
            artifact = fit_research_model(
                dataset,
                split=split,
                config=cfg,
                source_snapshot_sha256=source_digest,
                seed=cfg.seed + fold_id * 101 + _stable_name_seed(name),
            )
            test = _partition(dataset.frame, split.test_project_ids)
            fit = _partition(dataset.frame, split.fit_project_ids)
            if test.empty or fit.empty:
                raise ValueError(f"{name} split produced an empty partition")
            metric_rows.append(
                _evaluate_model(
                    artifact,
                    dataset,
                    fit=fit,
                    test=test,
                    fold_id=fold_id,
                    high_cost_quantile=cfg.high_cost_quantile,
                )
            )
            stress_rows.extend(
                _stress_model(
                    artifact,
                    dataset,
                    test=test,
                    fold_id=fold_id,
                )
            )
        audit_rows.append(_split_audit(split, fold_id=fold_id))
    return ResearchEvaluationResults(
        metrics=pd.DataFrame(metric_rows),
        stress_results=pd.DataFrame(stress_rows),
        split_audit=pd.DataFrame(audit_rows),
    )


def train_research_suite(
    tables: OperationalTables,
    *,
    config: ResearchTrainingConfig | None = None,
) -> ResearchEstimatorSuite:
    """Fit a deployable research suite with a held-out calibration partition."""
    cfg = config or ResearchTrainingConfig()
    cfg.validate()
    datasets = prepare_research_datasets(tables)
    split = property_project_split(
        tables.projects,
        seed=cfg.seed + 50_000,
        test_fraction=cfg.test_fraction,
        calibration_fraction=cfg.calibration_fraction,
    )
    source_digest = _source_snapshot_digest(tables.manifest)
    models = {
        name: fit_research_model(
            dataset,
            split=split,
            config=cfg,
            source_snapshot_sha256=source_digest,
            seed=cfg.seed + 50_000 + _stable_name_seed(name),
        )
        for name, dataset in datasets.items()
    }
    return ResearchEstimatorSuite(
        models=models,
        source_snapshot_sha256=source_digest,
        training_config=cfg,
    )


def fit_research_model(
    dataset: ModelDataset,
    *,
    split: PropertyProjectSplit,
    config: ResearchTrainingConfig,
    source_snapshot_sha256: str,
    seed: int,
) -> ResearchModelArtifact:
    """Fit one point/class model and its disjoint conditional calibrator."""
    fit = _partition(dataset.frame, split.fit_project_ids)
    calibration = _partition(dataset.frame, split.calibration_project_ids)
    if fit.empty or calibration.empty:
        raise ValueError(f"{dataset.name} needs non-empty fit and calibration rows")
    pipeline = _model_pipeline(dataset, config=config, seed=seed)
    y_fit = fit["_target"]
    high_cost_threshold: float | None = None
    if dataset.target_transform == "dynamic_high_cost":
        high_cost_threshold = _weighted_quantile(
            pd.to_numeric(y_fit).to_numpy(dtype=float),
            fit["sample_weight"].to_numpy(dtype=float),
            config.high_cost_quantile,
        )
        y_model = (pd.to_numeric(y_fit) >= high_cost_threshold).astype(int)
    elif dataset.task == "regression":
        y_model = _transform_target(
            pd.to_numeric(y_fit).to_numpy(dtype=float),
            dataset.target_transform,
        )
    else:
        y_model = y_fit
    pipeline.fit(
        fit.loc[:, dataset.feature_columns],
        y_model,
        model__sample_weight=fit["sample_weight"].to_numpy(dtype=float),
    )

    calibrator: ConditionalIntervalCalibrator | None = None
    if dataset.task == "regression":
        raw_calibration = pipeline.predict(
            calibration.loc[:, dataset.feature_columns]
        )
        point_calibration = _inverse_target(
            raw_calibration,
            dataset.target_transform,
        )
        calibrator = _fit_conditional_calibrator(
            actual=pd.to_numeric(calibration["_target"]).to_numpy(dtype=float),
            point=point_calibration,
            conditions=calibration[dataset.condition_feature],
            weights=calibration["sample_weight"].to_numpy(dtype=float),
            config=config,
            condition_feature=dataset.condition_feature,
            lower_bound=(
                None if dataset.target_transform == "signed_log1p" else 0.0
            ),
        )
    classes: tuple[str, ...] = ()
    if dataset.task != "regression":
        classes = tuple(
            str(value) for value in pipeline.named_steps["model"].classes_
        )
    return ResearchModelArtifact(
        name=dataset.name,
        grain=dataset.grain,
        task=dataset.task,
        target_name=dataset.target_name,
        target_transform=dataset.target_transform,
        categorical_features=dataset.categorical_features,
        numeric_features=dataset.numeric_features,
        condition_feature=dataset.condition_feature,
        pipeline=pipeline,
        model_version=f"synthetic-{dataset.name}.v1",
        training_rows=len(fit),
        calibration_rows=len(calibration),
        source_snapshot_sha256=source_snapshot_sha256,
        classes=classes,
        high_cost_threshold=high_cost_threshold,
        calibrator=calibrator,
    )


def save_research_suite(
    suite: ResearchEstimatorSuite,
    output_dir: str | Path,
) -> Path:
    """Serialize trusted-local joblib artifacts and a hash-addressed registry."""
    root = Path(output_dir)
    model_dir = root / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    model_entries: dict[str, dict[str, Any]] = {}
    for name, artifact in sorted(suite.models.items()):
        path = model_dir / f"{name}.joblib"
        joblib.dump(artifact, path, compress=3)
        model_entries[name] = {
            "relative_path": path.relative_to(root).as_posix(),
            "sha256": sha256_file(path),
            "byte_count": path.stat().st_size,
            "model_role": artifact.model_role,
            "model_version": artifact.model_version,
            "grain": artifact.grain,
            "task": artifact.task,
            "target_name": artifact.target_name,
            "feature_contract_version": FEATURE_CONTRACT_VERSION,
            "features": list(artifact.feature_columns),
            "training_rows": artifact.training_rows,
            "calibration_rows": artifact.calibration_rows,
            "interval_version": (
                artifact.calibrator.version if artifact.calibrator else None
            ),
            "high_cost_threshold": artifact.high_cost_threshold,
        }
    interval_path = model_dir / "conditional_interval.joblib"
    interval_payload = {
        name: artifact.calibrator
        for name, artifact in suite.models.items()
        if artifact.calibrator is not None
    }
    joblib.dump(interval_payload, interval_path, compress=3)
    model_entries["conditional_interval"] = {
        "relative_path": interval_path.relative_to(root).as_posix(),
        "sha256": sha256_file(interval_path),
        "byte_count": interval_path.stat().st_size,
        "model_role": RESEARCH_MODEL_ROLE,
        "model_version": INTERVAL_VERSION,
        "grain": "multi_grain",
        "task": "interval_calibration",
        "target_name": "absolute_prediction_residual",
        "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "features": [],
        "training_rows": sum(
            artifact.calibration_rows
            for artifact in suite.models.values()
            if artifact.calibrator is not None
        ),
        "calibration_rows": None,
        "interval_version": INTERVAL_VERSION,
        "high_cost_threshold": None,
    }
    registry = {
        "registry_version": REGISTRY_VERSION,
        "suite_version": suite.suite_version,
        "model_role": suite.model_role,
        "scientific_claim": (
            "Simulation-based engineering evidence only; not observed production accuracy."
        ),
        "governed_pilot_baseline": suite.governed_pilot_baseline,
        "pilot_baseline_unchanged": True,
        "source_snapshot_sha256": suite.source_snapshot_sha256,
        "training_config": asdict(suite.training_config),
        "models": model_entries,
    }
    registry_path = root / "research_model_registry.json"
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return registry_path


def load_research_suite(
    artifact_dir: str | Path,
    *,
    verify_hashes: bool = True,
) -> ResearchEstimatorSuite:
    """Load only correctly labeled research artifacts from a trusted directory."""
    root = Path(artifact_dir)
    registry = json.loads(
        (root / "research_model_registry.json").read_text(encoding="utf-8")
    )
    if registry.get("model_role") != RESEARCH_MODEL_ROLE:
        raise ValueError("registry is not RESEARCH_SYNTHETIC_ONLY")
    if registry.get("governed_pilot_baseline") != PILOT_BASELINE_ID:
        raise ValueError("registry does not preserve the governed pilot baseline")
    models: dict[str, ResearchModelArtifact] = {}
    for name, entry in registry["models"].items():
        path = root / entry["relative_path"]
        if verify_hashes and sha256_file(path) != entry["sha256"]:
            raise ValueError(f"research model hash mismatch: {name}")
        if name == "conditional_interval":
            continue
        artifact = joblib.load(path)
        if not isinstance(artifact, ResearchModelArtifact):
            raise TypeError(f"unexpected artifact type for {name}")
        if artifact.model_role != RESEARCH_MODEL_ROLE:
            raise ValueError(f"{name} lost its research-only label")
        models[name] = artifact
    return ResearchEstimatorSuite(
        models=models,
        source_snapshot_sha256=str(registry["source_snapshot_sha256"]),
        training_config=ResearchTrainingConfig(**registry["training_config"]),
    )


def _model_pipeline(
    dataset: ModelDataset,
    *,
    config: ResearchTrainingConfig,
    seed: int,
) -> Pipeline:
    categorical = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            (
                "encoder",
                OrdinalEncoder(
                    handle_unknown="use_encoded_value",
                    unknown_value=-1,
                    encoded_missing_value=-1,
                ),
            ),
        ]
    )
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median"))])
    preprocessor = ColumnTransformer(
        [
            ("categorical", categorical, list(dataset.categorical_features)),
            ("numeric", numeric, list(dataset.numeric_features)),
        ],
        remainder="drop",
        sparse_threshold=0.0,
    )
    if dataset.task == "regression":
        model: Any = HistGradientBoostingRegressor(
            loss="absolute_error",
            max_iter=config.max_iter,
            learning_rate=config.learning_rate,
            max_leaf_nodes=config.max_leaf_nodes,
            l2_regularization=config.l2_regularization,
            random_state=seed,
        )
    else:
        model = HistGradientBoostingClassifier(
            loss="log_loss",
            max_iter=config.max_iter,
            learning_rate=config.learning_rate,
            max_leaf_nodes=config.max_leaf_nodes,
            l2_regularization=config.l2_regularization,
            random_state=seed,
        )
    return Pipeline([("features", preprocessor), ("model", model)])


def _fit_conditional_calibrator(
    *,
    actual: np.ndarray,
    point: np.ndarray,
    conditions: pd.Series,
    weights: np.ndarray,
    config: ResearchTrainingConfig,
    condition_feature: str,
    lower_bound: float | None,
) -> ConditionalIntervalCalibrator:
    residual = np.abs(actual - point)
    global_radius = _weighted_quantile(
        residual,
        weights,
        config.coverage_level,
    )
    radii: dict[str, float] = {}
    support: dict[str, int] = {}
    condition_values = conditions.fillna("unknown").astype(str).reset_index(drop=True)
    for condition, index in condition_values.groupby(condition_values).groups.items():
        positions = np.asarray(list(index), dtype=int)
        support[str(condition)] = len(positions)
        if len(positions) >= config.minimum_conditional_calibration_rows:
            radii[str(condition)] = _weighted_quantile(
                residual[positions],
                weights[positions],
                config.coverage_level,
            )
    return ConditionalIntervalCalibrator(
        coverage_level=config.coverage_level,
        global_radius=float(global_radius),
        condition_feature=condition_feature,
        conditional_radii=radii,
        conditional_support=support,
        lower_bound=lower_bound,
    )


def _evaluate_model(
    artifact: ResearchModelArtifact,
    dataset: ModelDataset,
    *,
    fit: pd.DataFrame,
    test: pd.DataFrame,
    fold_id: int,
    high_cost_quantile: float,
) -> dict[str, Any]:
    predicted = artifact.predict_frame(test)
    weights = test["sample_weight"].to_numpy(dtype=float)
    row: dict[str, Any] = {
        "model_role": RESEARCH_MODEL_ROLE,
        "evaluation_version": EVALUATION_VERSION,
        "model_name": artifact.name,
        "grain": artifact.grain,
        "task": artifact.task,
        "fold_id": fold_id,
        "test_rows": len(test),
        "test_properties": test["property_id"].nunique(),
        "test_projects": test["project_id"].nunique(),
    }
    if artifact.task == "regression":
        actual = pd.to_numeric(test["_target"]).to_numpy(dtype=float)
        point = predicted["point_estimate"].to_numpy(dtype=float)
        absolute = np.abs(actual - point)
        fit_actual = pd.to_numeric(fit["_target"]).to_numpy(dtype=float)
        fit_weight = fit["sample_weight"].to_numpy(dtype=float)
        p90 = _weighted_quantile(fit_actual, fit_weight, 0.90)
        p95 = _weighted_quantile(fit_actual, fit_weight, 0.95)
        row.update(
            {
                "weighted_mae": _weighted_mean(absolute, weights),
                "unweighted_mae": float(np.mean(absolute)),
                "weighted_median_absolute_error": _weighted_quantile(
                    absolute, weights, 0.50
                ),
                "weighted_wape": float(
                    np.sum(weights * absolute)
                    / max(np.sum(weights * np.abs(actual)), 1e-12)
                ),
                "weighted_underestimation_rate": _weighted_mean(
                    (point < actual).astype(float), weights
                ),
                "p90_tail_mae": _weighted_tail_mean(
                    absolute, actual >= p90, weights
                ),
                "p95_tail_mae": _weighted_tail_mean(
                    absolute, actual >= p95, weights
                ),
                "p90_tail_underestimation_rate": _weighted_tail_mean(
                    (point < actual).astype(float), actual >= p90, weights
                ),
                "p95_tail_underestimation_rate": _weighted_tail_mean(
                    (point < actual).astype(float), actual >= p95, weights
                ),
                "interval_coverage": _weighted_mean(
                    (
                        (actual >= predicted["interval_low"].to_numpy())
                        & (actual <= predicted["interval_high"].to_numpy())
                    ).astype(float),
                    weights,
                ),
                "mean_interval_width": _weighted_mean(
                    (
                        predicted["interval_high"]
                        - predicted["interval_low"]
                    ).to_numpy(dtype=float),
                    weights,
                ),
                "mean_relative_interval_width": _weighted_mean(
                    (
                        (predicted["interval_high"] - predicted["interval_low"])
                        / np.maximum(point, 1.0)
                    ).to_numpy(dtype=float),
                    weights,
                ),
            }
        )
        return row

    if dataset.target_transform == "dynamic_high_cost":
        if artifact.high_cost_threshold is None:
            raise AssertionError("high-cost classifier lacks a threshold")
        actual_class = (
            pd.to_numeric(test["_target"]) >= artifact.high_cost_threshold
        ).astype(int)
    else:
        actual_class = test["_target"]
    classes = [
        column.removeprefix("probability_")
        for column in predicted.columns
        if column.startswith("probability_")
    ]
    probability = predicted[[f"probability_{label}" for label in classes]].to_numpy()
    class_array = np.asarray(classes)
    predicted_class = predicted["predicted_class"].astype(str)
    actual_text = actual_class.astype(str)
    row["balanced_accuracy"] = balanced_accuracy_score(
        actual_text,
        predicted_class,
        sample_weight=weights,
    )
    row["log_loss"] = log_loss(
        actual_text,
        probability,
        labels=classes,
        sample_weight=weights,
    )
    row["expected_calibration_error"] = _expected_calibration_error(
        actual=actual_text.to_numpy(),
        predicted=predicted_class.to_numpy(),
        probability=probability,
        weights=weights,
    )
    if len(classes) == 2:
        positive_label = "1" if "1" in classes else classes[-1]
        positive_index = classes.index(positive_label)
        binary_actual = actual_text.eq(positive_label).astype(int).to_numpy()
        positive_probability = probability[:, positive_index]
        row["roc_auc"] = roc_auc_score(
            binary_actual,
            positive_probability,
            sample_weight=weights,
        )
        row["average_precision"] = _weighted_average_precision(
            binary_actual,
            positive_probability,
            weights,
        )
        row["brier_score"] = brier_score_loss(
            binary_actual,
            positive_probability,
            sample_weight=weights,
        )
    return row


def _stress_model(
    artifact: ResearchModelArtifact,
    dataset: ModelDataset,
    *,
    test: pd.DataFrame,
    fold_id: int,
) -> list[dict[str, Any]]:
    base = artifact.predict_frame(test)
    scenarios: dict[str, pd.DataFrame] = {}
    if any("quantity" in column for column in dataset.numeric_features):
        quantity = test.copy()
        for column in dataset.numeric_features:
            if "quantity" in column:
                quantity[column] = pd.to_numeric(quantity[column]) * 1.25
        scenarios["quantity_plus_25pct"] = quantity
    if "initial_quote_total" in dataset.numeric_features:
        quote = test.copy()
        quote["initial_quote_total"] = (
            pd.to_numeric(quote["initial_quote_total"]) * 1.25
        )
        scenarios["quote_plus_25pct"] = quote
    scope_fields = {
        "room",
        "building_system",
        "physical_scope",
    }.intersection(dataset.categorical_features)
    if scope_fields:
        missing_scope = test.copy()
        for column in scope_fields:
            missing_scope[column] = "unknown"
        scenarios["scope_fields_unknown"] = missing_scope
    if {"labor_line_count", "material_line_count"}.issubset(
        dataset.numeric_features
    ):
        composition = test.copy()
        composition["labor_line_count"] = (
            pd.to_numeric(composition["labor_line_count"]) * 1.50
        )
        composition["labor_material_line_ratio"] = (
            pd.to_numeric(composition["labor_line_count"])
            / pd.to_numeric(composition["material_line_count"]).clip(lower=1)
        )
        scenarios["labor_heavy_composition"] = composition

    rows: list[dict[str, Any]] = []
    for name, scenario in scenarios.items():
        stressed = artifact.predict_frame(scenario)
        if artifact.task == "regression":
            baseline_value = base["point_estimate"].to_numpy(dtype=float)
            stressed_value = stressed["point_estimate"].to_numpy(dtype=float)
        else:
            probability_columns = [
                column for column in base if column.startswith("probability_")
            ]
            baseline_value = base[probability_columns].max(axis=1).to_numpy(dtype=float)
            stressed_value = stressed[probability_columns].max(axis=1).to_numpy(
                dtype=float
            )
        rows.append(
            {
                "model_role": RESEARCH_MODEL_ROLE,
                "model_name": artifact.name,
                "fold_id": fold_id,
                "scenario": name,
                "rows": len(test),
                "finite_prediction_rate": float(np.isfinite(stressed_value).mean()),
                "mean_absolute_prediction_change": float(
                    np.mean(np.abs(stressed_value - baseline_value))
                ),
                "mean_prediction_ratio": float(
                    np.mean(stressed_value / np.maximum(np.abs(baseline_value), 1e-9))
                ),
            }
        )
    return rows


def _transform_target(values: np.ndarray, transform: str) -> np.ndarray:
    if transform == "log1p":
        return np.log1p(np.maximum(values, 0.0))
    if transform == "signed_log1p":
        return np.sign(values) * np.log1p(np.abs(values))
    if transform == "identity":
        return values
    raise ValueError(f"unsupported target transform: {transform}")


def _inverse_target(values: np.ndarray, transform: str) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    if transform == "log1p":
        return np.maximum(0.0, np.expm1(values))
    if transform == "signed_log1p":
        return np.sign(values) * np.expm1(np.abs(values))
    if transform == "identity":
        return values
    raise ValueError(f"unsupported target transform: {transform}")


def _weighted_quantile(
    values: np.ndarray,
    weights: np.ndarray,
    quantile: float,
) -> float:
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if len(values) == 0 or len(values) != len(weights):
        raise ValueError("weighted quantile requires equal non-empty arrays")
    order = np.argsort(values, kind="mergesort")
    cumulative = np.cumsum(weights[order])
    cutoff = quantile * cumulative[-1]
    index = min(
        int(np.searchsorted(cumulative, cutoff, side="left")),
        len(values) - 1,
    )
    return float(values[order][index])


def _weighted_mean(values: np.ndarray, weights: np.ndarray) -> float:
    return float(np.average(np.asarray(values, dtype=float), weights=weights))


def _weighted_tail_mean(
    values: np.ndarray,
    mask: np.ndarray,
    weights: np.ndarray,
) -> float:
    if not np.asarray(mask).any():
        return float("nan")
    return _weighted_mean(np.asarray(values)[mask], np.asarray(weights)[mask])


def _expected_calibration_error(
    *,
    actual: np.ndarray,
    predicted: np.ndarray,
    probability: np.ndarray,
    weights: np.ndarray,
    bins: int = 10,
) -> float:
    confidence = probability.max(axis=1)
    correct = (actual == predicted).astype(float)
    total_weight = float(weights.sum())
    score = 0.0
    for lower in np.linspace(0.0, 1.0, bins, endpoint=False):
        upper = lower + 1.0 / bins
        mask = (confidence >= lower) & (
            confidence <= upper if upper >= 1.0 else confidence < upper
        )
        if not mask.any():
            continue
        bin_weight = float(weights[mask].sum())
        accuracy = _weighted_mean(correct[mask], weights[mask])
        mean_confidence = _weighted_mean(confidence[mask], weights[mask])
        score += bin_weight / total_weight * abs(accuracy - mean_confidence)
    return float(score)


def _weighted_average_precision(
    actual: np.ndarray,
    probability: np.ndarray,
    weights: np.ndarray,
) -> float:
    precision, recall, _ = precision_recall_curve(
        actual,
        probability,
        sample_weight=weights,
    )
    return float(-np.sum(np.diff(recall) * precision[:-1]))


def _partition(frame: pd.DataFrame, project_ids: frozenset[str]) -> pd.DataFrame:
    return frame.loc[frame["project_id"].astype(str).isin(project_ids)].copy()


def _source_snapshot_digest(manifest: Mapping[str, Any]) -> str:
    records = manifest["artifacts"]["tables"]
    payload = "|".join(
        f"{name}:{record['sha256']}"
        for name, record in sorted(records.items())
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _stable_name_seed(name: str) -> int:
    return int(sha256(name.encode("utf-8")).hexdigest()[:6], 16)


def _split_audit(
    split: PropertyProjectSplit,
    *,
    fold_id: int,
) -> dict[str, Any]:
    return {
        "evaluation_version": EVALUATION_VERSION,
        "fold_id": fold_id,
        "fit_properties": len(split.fit_property_ids),
        "calibration_properties": len(split.calibration_property_ids),
        "test_properties": len(split.test_property_ids),
        "fit_projects": len(split.fit_project_ids),
        "calibration_projects": len(split.calibration_project_ids),
        "test_projects": len(split.test_project_ids),
        "property_overlap": 0,
        "project_overlap": 0,
        "synthetic_fit_rows_only": True,
        "synthetic_calibration_rows_only": True,
        "synthetic_test_rows_only": True,
    }

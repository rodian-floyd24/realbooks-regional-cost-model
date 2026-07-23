"""Leakage-safe low-capacity external-feature research utilities.

The production estimator never imports this module.  It exists to make a
future ridge/PCR/PLS experiment reproducible once a vintage-safe,
historical-as-of feature matrix has sufficient coverage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Sequence

import numpy as np
import pandas as pd
from sklearn.cross_decomposition import PLSRegression
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import accuracy_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from realbooks_cost_model.pricing import positive_billing_estimator as pb


ExternalModelKind = Literal["ridge", "pcr", "pls"]
EXTERNAL_RESEARCH_SCHEMA_VERSION = "external-residual-challenger.v1"
MAX_PLS_COMPONENTS = 3


@dataclass(frozen=True)
class ExternalResidualFit:
    """One research-only model and its training-fold selection record."""

    model_kind: ExternalModelKind
    feature_names: tuple[str, ...]
    pipeline: Pipeline
    selected_parameter: float
    selection_results: pd.DataFrame
    n_training_rows: int
    n_training_properties: int
    artifact_kind: str = "research_only_not_service_loadable"
    schema_version: str = EXTERNAL_RESEARCH_SCHEMA_VERSION


def external_matrix_readiness(
    frame: pd.DataFrame,
    feature_names: Sequence[str],
    *,
    minimum_row_coverage: float = 0.50,
    minimum_properties: int = 10,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Audit external-feature coverage without inventing neutral values."""

    rows: list[dict[str, Any]] = []
    for name in feature_names:
        if name not in frame:
            rows.append(
                {
                    "feature": name,
                    "row_coverage": 0.0,
                    "property_coverage": 0.0,
                    "observed_rows": 0,
                    "observed_properties": 0,
                    "variance": np.nan,
                    "eligible": False,
                    "reason": "column_absent",
                }
            )
            continue
        numeric = pd.to_numeric(frame[name], errors="coerce")
        observed = numeric.notna()
        properties = (
            frame.loc[observed, "property_id"].dropna().astype(str).nunique()
            if "property_id" in frame
            else 0
        )
        total_properties = (
            frame["property_id"].dropna().astype(str).nunique()
            if "property_id" in frame
            else 0
        )
        coverage = float(observed.mean()) if len(frame) else 0.0
        property_coverage = (
            float(properties / total_properties) if total_properties else 0.0
        )
        variance = float(numeric.dropna().var(ddof=0)) if observed.sum() > 1 else 0.0
        eligible = (
            coverage >= minimum_row_coverage
            and properties >= minimum_properties
            and variance > 0
        )
        rows.append(
            {
                "feature": name,
                "row_coverage": coverage,
                "property_coverage": property_coverage,
                "observed_rows": int(observed.sum()),
                "observed_properties": int(properties),
                "variance": variance,
                "eligible": eligible,
                "reason": (
                    ""
                    if eligible
                    else "insufficient coverage/properties or zero variance"
                ),
            }
        )
    audit = pd.DataFrame(rows)
    eligible_names = audit.loc[audit["eligible"], "feature"].astype(str).tolist()
    status = (
        "ELIGIBLE_FOR_NESTED_RESEARCH"
        if eligible_names
        else "BLOCKED_NO_HISTORICAL_AS_OF_MATRIX"
    )
    return audit, {
        "status": status,
        "eligible_features": eligible_names,
        "n_eligible_features": len(eligible_names),
        "missing_values_remain_missing": True,
        "neutral_1_0_imputation_prohibited": True,
    }


def _pipeline(model_kind: ExternalModelKind, parameter: float) -> Pipeline:
    steps: list[tuple[str, Any]] = [
        (
            "imputer",
            SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=False),
        ),
        ("scaler", StandardScaler()),
    ]
    if model_kind == "ridge":
        steps.append(("model", Ridge(alpha=float(parameter))))
    elif model_kind == "pcr":
        steps.extend(
            (
                ("pca", PCA(n_components=int(parameter), svd_solver="full")),
                ("model", Ridge(alpha=1.0)),
            )
        )
    elif model_kind == "pls":
        steps.append(
            (
                "model",
                PLSRegression(n_components=int(parameter), scale=False, max_iter=500),
            )
        )
    else:
        raise ValueError(f"unsupported external model kind: {model_kind}")
    return Pipeline(steps)


def _candidate_parameters(
    model_kind: ExternalModelKind,
    *,
    n_features: int,
    n_properties: int,
) -> tuple[float, ...]:
    if model_kind == "ridge":
        return (1.0, 10.0, 100.0)
    upper = min(MAX_PLS_COMPONENTS, n_features, max(1, n_properties - 1))
    return tuple(float(value) for value in range(1, upper + 1))


def fit_external_residual_challenger(
    training_frame: pd.DataFrame,
    *,
    feature_names: Sequence[str],
    governed_scope_prediction: Sequence[float],
    model_kind: ExternalModelKind,
    property_groups: Sequence[Any] | None = None,
) -> ExternalResidualFit:
    """Fit nested grouped ridge/PCR/PLS using training data only.

    The target is the log residual from the governed scope prediction.
    Imputation, scaling, PCA/PLS, and parameter selection are refit inside each
    property fold.  The API accepts no held-out dataframe.
    """

    names = tuple(feature_names)
    if not names:
        raise ValueError("at least one historical-as-of feature is required")
    missing = sorted(set(names).difference(training_frame.columns))
    if missing:
        raise ValueError(f"missing external feature columns: {missing}")
    cost_column = next(
        (
            name
            for name in ("_cost", "amount", "observed_cost", "realized_cost")
            if name in training_frame
        ),
        None,
    )
    if cost_column is None:
        raise ValueError("training outcome is required")
    actual = pd.to_numeric(training_frame[cost_column], errors="coerce").to_numpy(float)
    baseline = np.asarray(governed_scope_prediction, dtype=float)
    if len(actual) != len(baseline):
        raise ValueError("governed_scope_prediction length does not match training rows")
    if np.any(actual <= 0) or np.any(baseline <= 0):
        raise ValueError("log residual modeling requires positive costs and baseline")
    x = training_frame.loc[:, names].apply(pd.to_numeric, errors="coerce")
    if x.notna().sum().eq(0).any():
        empty = x.columns[x.notna().sum().eq(0)].tolist()
        raise ValueError(
            f"training features have no observed values; do not neutral-impute: {empty}"
        )
    if property_groups is None:
        if "property_id" not in training_frame:
            raise ValueError("property groups are required")
        groups = training_frame["property_id"].astype("string")
    else:
        groups = pd.Series(property_groups, dtype="string")
    if groups.isna().any() or len(groups) != len(training_frame):
        raise ValueError("complete property groups are required")
    target = np.log(actual) - np.log(baseline)
    n_properties = int(groups.nunique())
    folds = pb._grouped_folds(groups, n_folds=min(5, n_properties))
    if len(folds) < 2:
        raise ValueError("nested selection requires at least two property folds")
    candidates = _candidate_parameters(
        model_kind, n_features=len(names), n_properties=n_properties
    )
    rows: list[dict[str, Any]] = []
    for parameter in candidates:
        fold_losses: list[float] = []
        for fold_id, (train_idx, validation_idx) in enumerate(folds):
            pipeline = _pipeline(model_kind, parameter)
            pipeline.fit(x.iloc[train_idx], target[train_idx])
            prediction = np.asarray(pipeline.predict(x.iloc[validation_idx])).reshape(-1)
            loss = float(np.mean(np.abs(target[validation_idx] - prediction)))
            fold_losses.append(loss)
            rows.append(
                {
                    "model_kind": model_kind,
                    "parameter": parameter,
                    "fold_id": fold_id,
                    "validation_log_residual_mae": loss,
                    "train_properties": int(groups.iloc[train_idx].nunique()),
                    "validation_properties": int(
                        groups.iloc[validation_idx].nunique()
                    ),
                    "property_overlap": int(
                        len(
                            set(groups.iloc[train_idx].astype(str))
                            & set(groups.iloc[validation_idx].astype(str))
                        )
                    ),
                }
            )
    selection = pd.DataFrame(rows)
    means = (
        selection.groupby("parameter")["validation_log_residual_mae"]
        .mean()
        .sort_values()
    )
    selected = float(means.index[0])
    pipeline = _pipeline(model_kind, selected)
    pipeline.fit(x, target)
    return ExternalResidualFit(
        model_kind=model_kind,
        feature_names=names,
        pipeline=pipeline,
        selected_parameter=selected,
        selection_results=selection,
        n_training_rows=len(training_frame),
        n_training_properties=n_properties,
    )


def predict_external_residual_challenger(
    fit: ExternalResidualFit,
    frame: pd.DataFrame,
    *,
    governed_scope_prediction: Sequence[float],
) -> np.ndarray:
    """Apply a research fit without refitting any preprocessing step."""

    missing = sorted(set(fit.feature_names).difference(frame.columns))
    if missing:
        raise ValueError(f"missing external feature columns: {missing}")
    baseline = np.asarray(governed_scope_prediction, dtype=float)
    if len(frame) != len(baseline) or np.any(baseline <= 0):
        raise ValueError("positive baseline prediction must match evaluation rows")
    residual = np.asarray(
        fit.pipeline.predict(
            frame.loc[:, fit.feature_names].apply(pd.to_numeric, errors="coerce")
        )
    ).reshape(-1)
    return np.exp(np.log(baseline) + residual)


def source_classification_audit(
    frame: pd.DataFrame,
    *,
    feature_names: Sequence[str],
    source_column: str = "source_type",
) -> pd.DataFrame:
    """Measure source-cohort separability under property-grouped validation."""

    if source_column not in frame or frame[source_column].nunique() < 2:
        return pd.DataFrame(
            [
                {
                    "representation": "not_run",
                    "status": "BLOCKED_SINGLE_SOURCE_COHORT",
                    "accuracy": np.nan,
                }
            ]
        )
    names = tuple(feature_names)
    x = frame.loc[:, names].apply(pd.to_numeric, errors="coerce")
    y = frame[source_column].astype(str)
    groups = frame["property_id"].astype("string")
    folds = pb._grouped_folds(groups, n_folds=min(5, groups.nunique()))
    representations = ("raw_plus_missingness", "missingness_only", "pca_scores")
    rows: list[dict[str, Any]] = []
    for representation in representations:
        predictions: list[str] = []
        actual: list[str] = []
        for train_idx, validation_idx in folds:
            if y.iloc[train_idx].nunique() < 2:
                # A source-held-out property fold can legitimately remove the
                # only minority cohort.  That fold is non-identifiable for a
                # classifier and must not be repaired with row leakage.
                continue
            imputer = SimpleImputer(strategy="median", add_indicator=True)
            transformed_train = imputer.fit_transform(x.iloc[train_idx])
            transformed_validation = imputer.transform(x.iloc[validation_idx])
            if representation == "missingness_only":
                transformed_train = x.iloc[train_idx].isna().astype(float).to_numpy()
                transformed_validation = (
                    x.iloc[validation_idx].isna().astype(float).to_numpy()
                )
            elif representation == "pca_scores":
                scaler = StandardScaler()
                scaled_train = scaler.fit_transform(transformed_train)
                scaled_validation = scaler.transform(transformed_validation)
                n_components = min(
                    3, scaled_train.shape[1], max(1, len(train_idx) - 1)
                )
                pca = PCA(n_components=n_components, svd_solver="full")
                transformed_train = pca.fit_transform(scaled_train)
                transformed_validation = pca.transform(scaled_validation)
            if transformed_train.shape[1] == 0:
                continue
            classifier = LogisticRegression(
                penalty="l2", C=1.0, max_iter=500, class_weight="balanced"
            )
            classifier.fit(transformed_train, y.iloc[train_idx])
            predictions.extend(classifier.predict(transformed_validation).tolist())
            actual.extend(y.iloc[validation_idx].tolist())
        rows.append(
            {
                "representation": representation,
                "status": "COMPLETED",
                "accuracy": (
                    float(accuracy_score(actual, predictions)) if actual else np.nan
                ),
                "n": len(actual),
                "unique_properties": int(groups.nunique()),
            }
        )
    return pd.DataFrame(rows)


def temporal_normalize_cost(
    amount: Sequence[float],
    labor_index: Sequence[float],
    material_index: Sequence[float],
    *,
    labor_share: float,
) -> np.ndarray:
    """Return a non-mutating nominal-to-reference-period sensitivity transform."""

    if not 0.0 <= labor_share <= 1.0:
        raise ValueError("labor_share must be between zero and one")
    nominal = np.asarray(amount, dtype=float)
    labor = np.asarray(labor_index, dtype=float)
    material = np.asarray(material_index, dtype=float)
    if nominal.shape != labor.shape or nominal.shape != material.shape:
        raise ValueError("amount and index arrays must have the same shape")
    if (
        np.any(~np.isfinite(nominal))
        or np.any(~np.isfinite(labor))
        or np.any(~np.isfinite(material))
        or np.any(labor <= 0)
        or np.any(material <= 0)
    ):
        raise ValueError("temporal normalization needs finite positive inputs")
    denominator = np.power(labor, labor_share) * np.power(
        material, 1.0 - labor_share
    )
    return nominal / denominator

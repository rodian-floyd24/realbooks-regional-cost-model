"""Leakage-safe job-scope residualization for geography evaluation.

This is the canonical, shared residualization workflow. Downstream geographic
experiments (e.g. ``geo.experimental_candidate_zones``) must reuse these
primitives instead of building a second, divergent residualizer.

Workflow (inside each existing repeated split):

1. Fit a scope baseline — service-category median plus a linear adjustment on
   numeric job-scope proxies — on the **training fold only**.
2. Compute residual cost **out-of-sample** on the held-out fold
   (``residual = actual - scope-baseline prediction``).
3. Evaluate the existing geographic-fallback models on those residuals, with
   the same splits, seed, test size, MAE-primary metrics, log-MAE, paired
   per-row improvement, and bootstrap 95% CIs.

Honest no-op guarantee: with zero usable scope columns the scope baseline
reduces exactly to the service-category median, so the residual workflow
reproduces the raw-cost geography evaluation (within a (category, geography)
cell the median of ``cost - category_median`` is ``median(cost) -
category_median``). Missing scope fields emit warnings, never crashes.

Privacy: raw text/identity fields (notes, vendor, addresses, invoice text)
are rejected as scope proxies. Nothing here reads or exports private text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from realbooks_cost_model.evaluation import statistical_validation as sv


# Numeric job-scope proxies, most-preferred first. Aligned with the optional
# job-scope schema fields (docs/methodology/job_scope_fields.md) plus legacy
# aliases tolerated for forward compatibility with external templates.
NUMERIC_SCOPE_PROXY_COLUMNS: tuple[str, ...] = (
    "scope_quantity",
    "labor_hours",
    "quantity",
    "line_item_count",
    "job_duration_days",
    "square_feet",
    "sqft",
    "area_sqft",
    "linear_feet",
)

# Raw/private fields that must never be used as scope proxies.
PRIVATE_FIELD_BLOCKLIST = frozenset(
    {
        "notes",
        "vendor",
        "vendor_id",
        "property_address",
        "address",
        "invoice_text",
    }
)

# Minimum usable signal for a scope column on a training fold.
MIN_SCOPE_NONNULL = 3

NO_SCOPE_WARNING = (
    "No numeric job-scope proxy was available; residuals reduce to the "
    "service-category baseline residual and geography-on-residual matches "
    "geography-on-raw. Scope confounding remains, especially for "
    "contractor_labor and repairs_maintenance."
)

AFTER_MODEL_GEO = "scope_residual_geographic_fallback"
AFTER_MODEL_CREDIBILITY = "scope_residual_credibility_weighted"
AFTER_MODEL_BASELINE = "scope_baseline"


def reject_private_scope_columns(scope_columns: Iterable[str]) -> None:
    """Raise if any requested scope proxy is a private/raw field."""
    requested = {str(column).strip().lower() for column in scope_columns}
    forbidden = sorted(requested & PRIVATE_FIELD_BLOCKLIST)
    if forbidden:
        raise ValueError(f"Private/raw fields cannot be used as scope proxies: {forbidden}")


def select_usable_scope_columns(
    frame: pd.DataFrame, scope_columns: Iterable[str]
) -> tuple[list[str], pd.DataFrame]:
    """Return scope columns with usable numeric signal, plus coerced values.

    A column is usable when it exists, has at least ``MIN_SCOPE_NONNULL``
    non-null numeric values, and more than one distinct value.
    """
    usable: list[str] = []
    coerced = pd.DataFrame(index=frame.index)
    for column in scope_columns:
        if column not in frame.columns:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        if values.notna().sum() >= MIN_SCOPE_NONNULL and values.nunique(dropna=True) > 1:
            usable.append(column)
            coerced[column] = values
    return usable, coerced


@dataclass(frozen=True)
class ScopeBaseline:
    """Train-fold-only scope baseline: category median + linear scope adjustment."""

    global_median: float
    category_medians: dict[str, float]
    scope_columns: tuple[str, ...]
    impute_values: dict[str, float]
    coefficients: tuple[float, ...]
    intercept: float
    warnings: tuple[str, ...] = ()

    @property
    def is_scope_adjusted(self) -> bool:
        return bool(self.scope_columns)


def fit_scope_baseline(
    train: pd.DataFrame,
    *,
    cost_col: str = "_cost",
    category_col: str = "_category",
    scope_columns: Iterable[str] = NUMERIC_SCOPE_PROXY_COLUMNS,
) -> ScopeBaseline:
    """Fit the scope baseline on a training fold only.

    Never raises for missing scope data: with zero usable scope columns the
    model is the plain service-category median and a warning is recorded.
    """
    reject_private_scope_columns(scope_columns)
    costs = pd.to_numeric(train[cost_col], errors="coerce")
    categories = train[category_col].astype(str)
    global_median = float(costs.median())
    category_medians = costs.groupby(categories).median().to_dict()

    usable, coerced = select_usable_scope_columns(train, scope_columns)
    if not usable:
        return ScopeBaseline(
            global_median=global_median,
            category_medians={str(k): float(v) for k, v in category_medians.items()},
            scope_columns=(),
            impute_values={},
            coefficients=(),
            intercept=0.0,
            warnings=(NO_SCOPE_WARNING,),
        )

    impute_values = {column: float(coerced[column].median()) for column in usable}
    features = coerced[usable].fillna(pd.Series(impute_values))
    residual = costs.to_numpy(dtype=float) - categories.map(category_medians).astype(float).to_numpy()
    model = LinearRegression()
    model.fit(features.to_numpy(dtype=float), residual)
    return ScopeBaseline(
        global_median=global_median,
        category_medians={str(k): float(v) for k, v in category_medians.items()},
        scope_columns=tuple(usable),
        impute_values=impute_values,
        coefficients=tuple(float(c) for c in model.coef_),
        intercept=float(model.intercept_),
        warnings=(),
    )


def predict_scope_baseline(
    model: ScopeBaseline,
    frame: pd.DataFrame,
    *,
    category_col: str = "_category",
) -> np.ndarray:
    """Predict the scope-baseline cost for any frame using train-fit parameters only."""
    categories = frame[category_col].astype(str)
    base = categories.map(model.category_medians).fillna(model.global_median).to_numpy(dtype=float)
    if not model.is_scope_adjusted:
        return base
    feature_matrix = np.column_stack(
        [
            pd.to_numeric(frame.get(column), errors="coerce").fillna(model.impute_values[column]).to_numpy(dtype=float)
            if column in frame.columns
            else np.full(len(frame), model.impute_values[column], dtype=float)
            for column in model.scope_columns
        ]
    )
    adjustment = feature_matrix @ np.asarray(model.coefficients, dtype=float) + model.intercept
    return base + adjustment


def compute_out_of_sample_residuals(
    model: ScopeBaseline,
    frame: pd.DataFrame,
    *,
    cost_col: str = "_cost",
    category_col: str = "_category",
) -> np.ndarray:
    """Residual = actual - train-fit scope-baseline prediction (out-of-sample)."""
    actual = pd.to_numeric(frame[cost_col], errors="coerce").to_numpy(dtype=float)
    return actual - predict_scope_baseline(model, frame, category_col=category_col)


@dataclass
class ScopeResidualValidationResult:
    """Before/after geography evaluation on the shared repeated-split protocol."""

    predictions: pd.DataFrame
    per_split: pd.DataFrame
    overall: pd.DataFrame
    by_category: pd.DataFrame
    scope_columns_used: tuple[str, ...]
    scope_adjustment_active: bool
    warnings: list[str] = field(default_factory=list)
    config: sv.ValidationConfig = field(default_factory=sv.ValidationConfig)


def evaluate_geography_before_after(
    df: pd.DataFrame,
    mapping: sv.ColumnMapping | None = None,
    config: sv.ValidationConfig | None = None,
    *,
    scope_columns: Iterable[str] = NUMERIC_SCOPE_PROXY_COLUMNS,
) -> ScopeResidualValidationResult:
    """Evaluate geography on raw cost and on out-of-sample scope residuals.

    Both passes share the identical repeated splits (same seed/test size), the
    same tier-selection and credibility machinery, and the same metric and
    bootstrap-CI reporting, so the comparison is apples-to-apples against the
    service-category baseline. Nothing here alters the promotion criteria.
    """
    reject_private_scope_columns(scope_columns)
    cfg = config or sv.ValidationConfig()
    resolved_mapping = mapping or sv.infer_column_mapping(df)
    # prepare_frame copies the full frame, so any scope proxy columns in ``df``
    # ride along into the working frame and the train/test folds.
    work = sv.prepare_frame(df, resolved_mapping)

    splits, split_warnings = sv.make_repeated_splits(work, cfg.n_splits, cfg.test_size, cfg.seed)
    warnings = list(split_warnings)

    prediction_frames: list[pd.DataFrame] = []
    per_split_rows: list[dict[str, Any]] = []
    used_columns: set[str] = set()
    any_scope_active = False
    no_scope_warned = False

    for split_id, (train_idx, test_idx) in enumerate(splits):
        train = work.iloc[train_idx].copy()
        test = work.iloc[test_idx].copy()

        # --- BEFORE: raw-cost geography (existing models, train-only fits) ---
        global_median = sv.fit_global_median(train)
        category_medians = sv.fit_service_category_medians(train)
        geo_stats = sv.fit_geographic_medians(train, resolved_mapping)
        before = sv.predict_models_for_test(
            test, resolved_mapping, global_median, category_medians, geo_stats, cfg.k, cfg.min_support
        )

        # --- AFTER: geography on out-of-sample scope residuals ---
        scope_model = fit_scope_baseline(train, scope_columns=scope_columns)
        if scope_model.warnings and not no_scope_warned:
            warnings.extend(scope_model.warnings)
            no_scope_warned = True
        used_columns.update(scope_model.scope_columns)
        any_scope_active = any_scope_active or scope_model.is_scope_adjusted

        scope_pred_train = predict_scope_baseline(scope_model, train)
        scope_pred_test = predict_scope_baseline(scope_model, test)

        train_residual = train.copy()
        train_residual["_cost"] = train["_cost"].to_numpy(dtype=float) - scope_pred_train
        test_residual = test.copy()
        test_residual["_cost"] = test["_cost"].to_numpy(dtype=float) - scope_pred_test

        res_global = sv.fit_global_median(train_residual)
        res_category = sv.fit_service_category_medians(train_residual)
        res_geo_stats = sv.fit_geographic_medians(train_residual, resolved_mapping)
        residual_preds = sv.predict_models_for_test(
            test_residual, resolved_mapping, res_global, res_category, res_geo_stats, cfg.k, cfg.min_support
        )

        merged = before.merge(
            residual_preds[
                ["row_index", "selected_tier", "support_count", sv.MODEL_CATEGORY, sv.MODEL_GEO, sv.MODEL_CREDIBILITY]
            ].rename(
                columns={
                    "selected_tier": "residual_selected_tier",
                    "support_count": "residual_support_count",
                    sv.MODEL_CATEGORY: "_res_category",
                    sv.MODEL_GEO: "_res_geo",
                    sv.MODEL_CREDIBILITY: "_res_credibility",
                }
            ),
            on="row_index",
            how="left",
        )
        scope_by_row = pd.Series(scope_pred_test, index=test["_row_index"].to_numpy())
        merged["scope_baseline_prediction"] = merged["row_index"].map(scope_by_row)
        merged[AFTER_MODEL_BASELINE] = merged["scope_baseline_prediction"] + merged["_res_category"]
        merged[AFTER_MODEL_GEO] = merged["scope_baseline_prediction"] + merged["_res_geo"]
        merged[AFTER_MODEL_CREDIBILITY] = merged["scope_baseline_prediction"] + merged["_res_credibility"]
        merged = merged.drop(columns=["_res_category", "_res_geo", "_res_credibility"])
        merged.insert(0, "split_id", split_id)

        for model_name in _ALL_MODELS:
            merged[f"abs_error_{model_name}"] = np.abs(merged[model_name] - merged["actual"])
        prediction_frames.append(merged)

        for model_name, baseline_name in _MODEL_BASELINES.items():
            metrics = sv.compute_metrics(merged["actual"], merged[model_name])
            row: dict[str, Any] = {
                "split_id": split_id,
                "model_name": model_name,
                "n_test": metrics["n"],
                "mae": metrics["mae"],
                "median_absolute_error": metrics["median_absolute_error"],
                "rmse": metrics["rmse"],
                "log_mae": metrics["log_mae"],
                "bias": metrics["bias"],
            }
            if baseline_name is not None:
                baseline_abs = merged[f"abs_error_{baseline_name}"].to_numpy()
                model_abs = merged[f"abs_error_{model_name}"].to_numpy()
                paired = sv.compute_paired_improvement(baseline_abs, model_abs)
                low, high = sv.bootstrap_mean_improvement(
                    baseline_abs - model_abs, cfg.n_bootstrap, cfg.seed + split_id
                )
                row.update(
                    {
                        "paired_baseline": baseline_name,
                        "mean_improvement_vs_baseline": paired["mean_improvement"],
                        "pct_rows_improved": paired["pct_rows_improved"],
                        "bootstrap_ci_low": low,
                        "bootstrap_ci_high": high,
                    }
                )
            per_split_rows.append(row)

    predictions = pd.concat(prediction_frames, ignore_index=True)
    per_split = pd.DataFrame(per_split_rows)
    overall = _aggregate(predictions, None, cfg)
    by_category = _aggregate(predictions, "service_category", cfg)
    return ScopeResidualValidationResult(
        predictions=predictions,
        per_split=per_split,
        overall=overall,
        by_category=by_category,
        scope_columns_used=tuple(sorted(used_columns)),
        scope_adjustment_active=any_scope_active,
        warnings=warnings,
        config=cfg,
    )


# Model -> the baseline it is paired against. Raw geography compares to the raw
# category median; residual geography compares to the scope baseline, so the
# "after" comparison isolates the residual geographic effect.
_MODEL_BASELINES: dict[str, str | None] = {
    sv.MODEL_CATEGORY: None,
    sv.MODEL_GEO: sv.MODEL_CATEGORY,
    sv.MODEL_CREDIBILITY: sv.MODEL_CATEGORY,
    AFTER_MODEL_BASELINE: None,
    AFTER_MODEL_GEO: AFTER_MODEL_BASELINE,
    AFTER_MODEL_CREDIBILITY: AFTER_MODEL_BASELINE,
}
_ALL_MODELS = tuple(_MODEL_BASELINES)


def _aggregate(predictions: pd.DataFrame, segment_col: str | None, cfg: sv.ValidationConfig) -> pd.DataFrame:
    groups = [("__all__", predictions)] if segment_col is None else list(predictions.groupby(segment_col))
    rows: list[dict[str, Any]] = []
    for value, segment in groups:
        for model_name, baseline_name in _MODEL_BASELINES.items():
            metrics = sv.compute_metrics(segment["actual"], segment[model_name])
            row: dict[str, Any] = {
                **({} if segment_col is None else {segment_col: value}),
                "model_name": model_name,
                "phase": "after_scope_residualization" if model_name.startswith("scope_") else "before_raw_cost",
                "n_rows": int(len(segment)),
                "mae": metrics["mae"],
                "median_absolute_error": metrics["median_absolute_error"],
                "rmse": metrics["rmse"],
                "log_mae": metrics["log_mae"],
            }
            if baseline_name is None:
                row.update(
                    {
                        "mae_improvement_pct_vs_baseline": float("nan"),
                        "mean_improvement_vs_baseline": float("nan"),
                        "pct_rows_improved": float("nan"),
                        "pct_splits_improved": float("nan"),
                        "bootstrap_ci_low": float("nan"),
                        "bootstrap_ci_high": float("nan"),
                        "avg_support_count": float("nan"),
                        "validation_status": sv.STATUS_NOT_APPLICABLE,
                    }
                )
            else:
                baseline_abs = segment[f"abs_error_{baseline_name}"].to_numpy()
                model_abs = segment[f"abs_error_{model_name}"].to_numpy()
                improvement = baseline_abs - model_abs
                baseline_mae = float(np.mean(baseline_abs)) if len(baseline_abs) else float("nan")
                improvement_pct = (
                    (baseline_mae - metrics["mae"]) / baseline_mae * 100.0 if baseline_mae else float("nan")
                )
                low, high = sv.bootstrap_mean_improvement(improvement, cfg.n_bootstrap, cfg.seed)
                support_col = (
                    "support_count" if not model_name.startswith("scope_") else "residual_support_count"
                )
                avg_support = float(pd.to_numeric(segment[support_col], errors="coerce").mean())
                pct_splits = _pct_splits_improved(segment, model_name, baseline_name)
                row.update(
                    {
                        "mae_improvement_pct_vs_baseline": improvement_pct,
                        "mean_improvement_vs_baseline": float(np.mean(improvement)),
                        "pct_rows_improved": float(np.mean(improvement > 0) * 100.0),
                        "pct_splits_improved": pct_splits,
                        "bootstrap_ci_low": low,
                        "bootstrap_ci_high": high,
                        "avg_support_count": avg_support,
                        "validation_status": sv.classify_validation_status(
                            eval_obs=int(len(segment)),
                            avg_support=avg_support,
                            mae_improvement_pct=improvement_pct,
                            pct_splits_improved=pct_splits,
                            bootstrap_ci_low=low,
                        ),
                    }
                )
            rows.append(row)
    return pd.DataFrame(rows)


def _pct_splits_improved(segment: pd.DataFrame, model_name: str, baseline_name: str) -> float:
    improved = 0
    total = 0
    for _, grp in segment.groupby("split_id"):
        total += 1
        if grp[f"abs_error_{model_name}"].mean() < grp[f"abs_error_{baseline_name}"].mean():
            improved += 1
    return (improved / total * 100.0) if total else float("nan")

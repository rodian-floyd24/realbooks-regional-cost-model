"""Baseline-first evaluation for enrichment-derived candidate features.

Tests whether a categorical feature column (flood zone, property type,
land-use bucket, supplier-distance bucket, tract, CBSA, …) improves
out-of-sample cost prediction versus the service-category median baseline,
on the SAME repeated-split protocol as every other evaluation in this repo
(100 splits, test 0.20, seed 42, ``min_support`` 5, ``k`` 25, MAE-primary
with log-MAE, paired per-row improvement, bootstrap 95% CIs).

The same promotion bar applies unchanged: a (category, feature) segment can
at best reach ``meets_statistical_criteria_pending_review`` — never
"validated" — and a weak cost-label source earns a credibility-weight raise
only on demonstrated lift here. If a feature does not beat the baseline,
the honest result is "no lift", reported plainly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import statistical_validation as sv

MODEL_FEATURE = "feature_cell_median"
MODEL_FEATURE_CREDIBILITY = "credibility_weighted_feature"


@dataclass
class FeatureEvaluationResult:
    feature_column: str
    predictions: pd.DataFrame
    per_split: pd.DataFrame
    overall: pd.DataFrame
    by_category: pd.DataFrame
    warnings: list[str] = field(default_factory=list)
    config: sv.ValidationConfig = field(default_factory=sv.ValidationConfig)

    @property
    def beats_baseline(self) -> bool:
        """True only if the credibility-weighted feature model clears the bar."""
        rows = self.overall[self.overall["model_name"] == MODEL_FEATURE_CREDIBILITY]
        return bool(
            (rows["validation_status"] == sv.STATUS_PENDING_REVIEW).any()
        )


def evaluate_candidate_feature(
    df: pd.DataFrame,
    feature_column: str,
    *,
    cost_col: str = "amount",
    category_col: str = "service_category",
    config: sv.ValidationConfig | None = None,
) -> FeatureEvaluationResult:
    """Score one candidate feature column against the category baseline."""
    cfg = config or sv.ValidationConfig()
    if feature_column not in df.columns:
        raise ValueError(f"feature column {feature_column!r} not in frame")

    work = df.copy()
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work["_category"] = work[category_col].astype("string").str.strip().str.lower()
    work["_feature"] = work[feature_column].astype("string").str.strip()
    work = work[work["_cost"].notna() & (work["_cost"] >= 0) & work["_category"].notna()]
    work = work.reset_index(drop=True)
    work["_row_index"] = np.arange(len(work))

    splits, warnings = sv.make_repeated_splits(work, cfg.n_splits, cfg.test_size, cfg.seed)
    coverage = float(work["_feature"].notna().mean()) if len(work) else 0.0
    if coverage < 1.0:
        warnings.append(
            f"feature {feature_column!r} present on {coverage:.0%} of rows; "
            "missing rows fall back to the category baseline"
        )

    prediction_frames: list[pd.DataFrame] = []
    per_split_rows: list[dict[str, Any]] = []
    for split_id, (train_idx, test_idx) in enumerate(splits):
        train, test = work.iloc[train_idx], work.iloc[test_idx]
        global_median = sv.fit_global_median(train)
        category_medians = sv.fit_service_category_medians(train)
        cells = (
            train.dropna(subset=["_feature"])
            .groupby(["_category", "_feature"])["_cost"]
            .agg(["median", "size"])
        )
        cell_lookup = {
            (category, feature): (float(row["median"]), int(row["size"]))
            for (category, feature), row in cells.iterrows()
        }

        records = []
        for _, row in test.iterrows():
            category = str(row["_category"])
            baseline = float(category_medians.get(category, global_median))
            cell = (
                cell_lookup.get((category, str(row["_feature"])))
                if pd.notna(row["_feature"])
                else None
            )
            if cell is not None and cell[1] >= cfg.min_support:
                local, support = cell
                weight = support / (support + cfg.k)
                feature_prediction = local
                credibility_prediction = weight * local + (1 - weight) * baseline
            else:
                support, feature_prediction, credibility_prediction = (
                    0 if cell is None else cell[1]
                ), baseline, baseline
            records.append(
                {
                    "split_id": split_id,
                    "row_index": int(row["_row_index"]),
                    "service_category": category,
                    "feature_value": None if pd.isna(row["_feature"]) else str(row["_feature"]),
                    "support_count": int(support),
                    "actual": float(row["_cost"]),
                    sv.MODEL_CATEGORY: baseline,
                    MODEL_FEATURE: float(feature_prediction),
                    MODEL_FEATURE_CREDIBILITY: float(credibility_prediction),
                }
            )
        preds = pd.DataFrame.from_records(records)
        for model in (sv.MODEL_CATEGORY, MODEL_FEATURE, MODEL_FEATURE_CREDIBILITY):
            preds[f"abs_error_{model}"] = np.abs(preds[model] - preds["actual"])
            metrics = sv.compute_metrics(preds["actual"], preds[model])
            per_split_rows.append(
                {"split_id": split_id, "model_name": model, **{
                    key: metrics[key] for key in ("n", "mae", "median_absolute_error", "rmse", "log_mae", "bias")
                }}
            )
        prediction_frames.append(preds)

    predictions = pd.concat(prediction_frames, ignore_index=True)
    return FeatureEvaluationResult(
        feature_column=feature_column,
        predictions=predictions,
        per_split=pd.DataFrame(per_split_rows),
        overall=_aggregate(predictions, None, cfg),
        by_category=_aggregate(predictions, "service_category", cfg),
        warnings=warnings,
        config=cfg,
    )


def _aggregate(predictions: pd.DataFrame, segment_col: str | None, cfg: sv.ValidationConfig) -> pd.DataFrame:
    groups = [("__all__", predictions)] if segment_col is None else list(predictions.groupby(segment_col))
    rows: list[dict[str, Any]] = []
    for value, segment in groups:
        baseline_abs = segment[f"abs_error_{sv.MODEL_CATEGORY}"].to_numpy()
        baseline_mae = float(np.mean(baseline_abs)) if len(baseline_abs) else float("nan")
        for model in (sv.MODEL_CATEGORY, MODEL_FEATURE, MODEL_FEATURE_CREDIBILITY):
            metrics = sv.compute_metrics(segment["actual"], segment[model])
            if model == sv.MODEL_CATEGORY:
                improvement_pct = float("nan")
                low = high = float("nan")
                pct_splits = float("nan")
                status = sv.STATUS_NOT_APPLICABLE
                mean_improvement = float("nan")
            else:
                model_abs = segment[f"abs_error_{model}"].to_numpy()
                improvement = baseline_abs - model_abs
                mean_improvement = float(np.mean(improvement))
                improvement_pct = (
                    (baseline_mae - metrics["mae"]) / baseline_mae * 100.0 if baseline_mae else float("nan")
                )
                low, high = sv.bootstrap_mean_improvement(improvement, cfg.n_bootstrap, cfg.seed)
                pct_splits = _pct_splits_improved(segment, model)
                status = sv.classify_validation_status(
                    eval_obs=int(len(segment)),
                    avg_support=float(segment["support_count"].mean()),
                    mae_improvement_pct=improvement_pct,
                    pct_splits_improved=pct_splits,
                    bootstrap_ci_low=low,
                )
            rows.append(
                {
                    **({} if segment_col is None else {segment_col: value}),
                    "model_name": model,
                    "n_rows": int(len(segment)),
                    "mae": metrics["mae"],
                    "log_mae": metrics["log_mae"],
                    "rmse": metrics["rmse"],
                    "mae_improvement_pct_vs_category": improvement_pct,
                    "mean_improvement_vs_category": mean_improvement,
                    "pct_splits_improved": pct_splits,
                    "bootstrap_ci_low": low,
                    "bootstrap_ci_high": high,
                    "avg_support_count": float(segment["support_count"].mean()),
                    "validation_status": status,
                }
            )
    return pd.DataFrame(rows)


def _pct_splits_improved(segment: pd.DataFrame, model: str) -> float:
    improved = total = 0
    for _, grp in segment.groupby("split_id"):
        total += 1
        if grp[f"abs_error_{model}"].mean() < grp[f"abs_error_{sv.MODEL_CATEGORY}"].mean():
            improved += 1
    return (improved / total * 100.0) if total else float("nan")

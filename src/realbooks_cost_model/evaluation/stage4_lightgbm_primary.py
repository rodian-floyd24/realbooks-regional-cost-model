"""Stage 4 v2 - LightGBM primary-model promotion test."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import stage3_honest_baseline as s3
from realbooks_cost_model.features import geography_mechanisms as gm

MODEL_LIGHTGBM = "lightgbm_quantile_log"
VERDICT_PROMOTED = "PROMOTED"
VERDICT_BLOCKED = "BLOCKED_NOT_PROMOTED"

# REVIEW: 2% average hard-split MASE improvement is the pre-registered Stage 4
# promotion margin. It is intentionally modest but must hold under hard splits,
# not only random splits.
PROMOTION_MASE_IMPROVEMENT = 0.02


@dataclass(frozen=True)
class Stage4Config:
    stage3_config: s3.Stage3Config = s3.Stage3Config()
    promotion_mase_improvement: float = PROMOTION_MASE_IMPROVEMENT


@dataclass
class Stage4Result:
    by_mode: pd.DataFrame
    hard_split_summary: pd.DataFrame
    verdict: str
    promoted: bool
    warnings: list[str] = field(default_factory=list)
    n_rows: int = 0
    config: Stage4Config = field(default_factory=Stage4Config)


def _make_ohe() -> OneHotEncoder:
    return OneHotEncoder(handle_unknown="ignore", sparse_output=False)


def _prepare_model_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], list[str], list[str]]:
    work = s3.prepare_stage3_frame(df)
    registry = gm.build_geography_mechanisms(df)
    for profile in registry.profiles:
        if profile.feature_column and profile.feature_column in registry.enriched.columns:
            work[profile.feature_column] = registry.enriched[profile.feature_column].to_numpy()

    categorical = [
        c
        for c in [s3.s1.CATEGORY_KEY, "_subcategory_key", "_zip", "metro_area", "property_type", "job_size"]
        if c in work.columns
    ]
    numeric = [
        p.feature_column
        for p in registry.profiles
        if p.information_status == gm.LOAD_BEARING and p.feature_column in work.columns
    ]
    excluded_numeric = [
        p.feature_column
        for p in registry.profiles
        if p.information_status == gm.NON_LOAD_BEARING and p.feature_column
    ]
    return work, categorical, numeric, excluded_numeric


def _fit_lightgbm(train: pd.DataFrame, categorical: list[str], numeric: list[str]) -> Pipeline:
    features = categorical + numeric
    transformers: list[tuple[str, Any, list[str]]] = []
    if categorical:
        transformers.append(("cat", _make_ohe(), categorical))
    if numeric:
        transformers.append(("num", "passthrough", numeric))
    pre = ColumnTransformer(transformers=transformers, remainder="drop")
    model = lgb.LGBMRegressor(
        objective="quantile",
        alpha=0.5,
        n_estimators=120,
        learning_rate=0.04,
        num_leaves=12,
        min_child_samples=25,
        subsample=0.9,
        colsample_bytree=0.9,
        random_state=s3.SEED,
        verbosity=-1,
    )
    pipe = Pipeline([("pre", pre), ("model", model)])
    pipe.fit(train[features], train["log_cost"].to_numpy(dtype=float))
    return pipe


def _mode_rows(
    mode: str,
    actual: np.ndarray,
    baseline_log: np.ndarray,
    lightgbm_log: np.ndarray,
) -> dict[str, float | str | int]:
    baseline_pred = np.exp(baseline_log)
    lightgbm_pred = np.exp(lightgbm_log)
    baseline_mase = s3._mase(actual, baseline_pred)
    lightgbm_mase = s3._mase(actual, lightgbm_pred)
    return {
        "mode": mode,
        "n": int(actual.size),
        "baseline_mae": float(np.mean(np.abs(actual - baseline_pred))),
        "lightgbm_mae": float(np.mean(np.abs(actual - lightgbm_pred))),
        "baseline_mase": baseline_mase,
        "lightgbm_mase": lightgbm_mase,
        "mase_improvement": float(baseline_mase - lightgbm_mase),
        "mase_improvement_pct": float((baseline_mase - lightgbm_mase) / baseline_mase)
        if baseline_mase
        else float("nan"),
        "baseline_log_mae": float(np.mean(np.abs(np.log(actual) - baseline_log))),
        "lightgbm_log_mae": float(np.mean(np.abs(np.log(actual) - lightgbm_log))),
    }


def run_stage4(df: pd.DataFrame, config: Stage4Config | None = None) -> Stage4Result:
    config = config or Stage4Config()
    work, categorical, numeric, excluded_numeric = _prepare_model_frame(df)
    splits, warnings = s3._build_splits(work, config.stage3_config)
    if excluded_numeric:
        warnings.append(
            "Excluded non-load-bearing numeric indices from LightGBM: "
            + ", ".join(sorted(excluded_numeric))
        )

    rows = []
    for mode, mode_splits in splits.items():
        actual_parts: list[np.ndarray] = []
        baseline_parts: list[np.ndarray] = []
        lightgbm_parts: list[np.ndarray] = []
        for train_idx, test_idx in mode_splits:
            train = work.iloc[train_idx].copy()
            test = work.iloc[test_idx].copy()
            actual = test[s3.s1.COST_KEY].to_numpy(dtype=float)
            baseline = s3._fit_log_scope_median(train)
            baseline_log = s3._predict_log_scope_median(baseline, test)
            model = _fit_lightgbm(train, categorical, numeric)
            lightgbm_log = model.predict(test[categorical + numeric])
            actual_parts.append(actual)
            baseline_parts.append(baseline_log)
            lightgbm_parts.append(lightgbm_log)
        rows.append(
            _mode_rows(
                mode,
                np.concatenate(actual_parts),
                np.concatenate(baseline_parts),
                np.concatenate(lightgbm_parts),
            )
        )

    by_mode = pd.DataFrame(rows).sort_values("mode").reset_index(drop=True)
    hard = by_mode[by_mode["mode"] != gv.MODE_RANDOM].copy()
    avg_improvement = float(hard["mase_improvement_pct"].mean()) if not hard.empty else float("nan")
    promoted = bool(np.isfinite(avg_improvement) and avg_improvement >= config.promotion_mase_improvement)
    summary = pd.DataFrame(
        [
            {
                "hard_split_average_mase_improvement_pct": avg_improvement,
                "promotion_threshold": config.promotion_mase_improvement,
                "hard_splits_improved": int((hard["mase_improvement_pct"] > 0).sum()),
                "hard_splits_total": int(len(hard)),
            }
        ]
    )
    return Stage4Result(
        by_mode=by_mode,
        hard_split_summary=summary,
        verdict=VERDICT_PROMOTED if promoted else VERDICT_BLOCKED,
        promoted=promoted,
        warnings=warnings,
        n_rows=int(len(work)),
        config=config,
    )


def _md(df: pd.DataFrame, cols: list[str]) -> str:
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        cells = []
        for col in cols:
            value = row[col]
            if isinstance(value, (float, np.floating)) and np.isfinite(value):
                cells.append(f"{value:,.4f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_stage4_report(result: Stage4Result, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "stage4_lightgbm_primary_summary.md"
    cols = [
        "mode",
        "n",
        "baseline_mae",
        "lightgbm_mae",
        "baseline_mase",
        "lightgbm_mase",
        "mase_improvement_pct",
        "baseline_log_mae",
        "lightgbm_log_mae",
    ]
    content = f"""# Stage 4 - LightGBM Primary Model

Rows evaluated: {result.n_rows:,}

Verdict: `{result.verdict}`.

Promotion rule: average hard-split MASE improvement must be at least
{result.config.promotion_mase_improvement:.1%}. Random-only wins do not count.

## Metrics

{_md(result.by_mode, cols)}

## Promotion Summary

{_md(result.hard_split_summary, list(result.hard_split_summary.columns))}

## Warnings

{chr(10).join(f"- {w}" for w in result.warnings) if result.warnings else "- none"}
"""
    path.write_text(content)
    return path


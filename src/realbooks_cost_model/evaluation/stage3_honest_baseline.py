"""Stage 3 v2 - honest log-cost baselines under hard splits."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import ElasticNet
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from realbooks_cost_model.data import modeling_contract as mc
from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import stage1_baseline as s1
from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo.normalization import normalize_florida_metro
from realbooks_cost_model.pricing import positive_billing_estimator as pb

SEED = 42
FEATURE_VERSION = "stage3-request-time-subcategory.v2"

MODEL_MEDIAN_SCOPE = "log_scope_median"
MODEL_ELASTIC_NET = "elastic_net_log"
MODEL_NAMES = (MODEL_MEDIAN_SCOPE, MODEL_ELASTIC_NET)

MODE_SPATIAL_METRO = "spatial_metro_held_out"


@dataclass(frozen=True)
class Stage3Config:
    seed: int = SEED
    n_random_splits: int = 20
    test_size: float = 0.20
    n_group_folds: int = 5
    time_train_fraction: float = 0.75
    n_bootstrap: int = 500


@dataclass
class Stage3Result:
    by_mode_model: pd.DataFrame
    optimism_gap: pd.DataFrame
    warnings: list[str] = field(default_factory=list)
    n_rows: int = 0
    config: Stage3Config = field(default_factory=Stage3Config)
    feature_version: str = FEATURE_VERSION


def prepare_stage3_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Return a leakage-audited frame with log target and estimate-time features."""
    contract = mc.validate_modeling_frame(df, live_geo=False)
    work = s1.prepare_stage1_frame(contract.validated)
    work["log_cost"] = np.log(work[s1.COST_KEY].astype(float))
    # ``job_size`` remains available on the validated contract as an audit-only
    # historical descriptor.  It is intentionally not copied into the official
    # feature frame: full-book property line counts are unknown at request time.
    if pb.CANONICAL_SUBCATEGORY_COLUMN not in work:
        work[pb.CANONICAL_SUBCATEGORY_COLUMN] = pb.UNKNOWN_SUBCATEGORY
    work[pb.CANONICAL_SUBCATEGORY_COLUMN] = work[
        pb.CANONICAL_SUBCATEGORY_COLUMN
    ].map(lambda value: pb.normalize_scope_token(value, unknown=pb.UNKNOWN_SUBCATEGORY))
    work["_subcategory"] = work[pb.CANONICAL_SUBCATEGORY_COLUMN]
    date_col = next(
        (name for name in ("canonical_event_date", "transaction_date", "date") if name in work),
        None,
    )
    work["_date"] = pd.to_datetime(work[date_col], errors="coerce") if date_col else pd.NaT
    if "metro_area" not in work.columns:
        work["metro_area"] = "unknown"
    work["_metro_key"] = work["metro_area"].map(normalize_florida_metro)
    return work.reset_index(drop=True)


def _build_splits(work: pd.DataFrame, config: Stage3Config) -> tuple[dict[str, list[tuple[np.ndarray, np.ndarray]]], list[str]]:
    splits: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    warnings: list[str] = []

    random_splits, rwarn = sv.make_repeated_splits(
        work, n_splits=config.n_random_splits, test_size=config.test_size, seed=config.seed
    )
    splits[gv.MODE_RANDOM] = random_splits
    warnings.extend(rwarn)

    for mode, col in (
        (gv.MODE_PROPERTY, "property_id"),
        (gv.MODE_VENDOR, "vendor_id"),
        (MODE_SPATIAL_METRO, "_metro_key"),
    ):
        if col not in work.columns:
            warnings.append(f"{mode}: missing {col}; skipped.")
            continue
        try:
            splits[mode] = gv.grouped_kfold_indices(work[col], config.n_group_folds, config.seed)
            for train_idx, test_idx in splits[mode]:
                gv.assert_group_disjoint(work[col], train_idx, test_idx)
        except ValueError as exc:
            warnings.append(f"{mode}: {exc}; skipped.")

    date_col = next((c for c in gv.DATE_COLUMN_CANDIDATES if c in work.columns), None)
    if date_col is None:
        warnings.append(f"{gv.MODE_TIME}: no date column; skipped.")
    else:
        try:
            splits[gv.MODE_TIME] = [gv.time_held_out_split(work[date_col], config.time_train_fraction)]
        except ValueError as exc:
            warnings.append(f"{gv.MODE_TIME}: {exc}; skipped.")

    return splits, warnings


@dataclass
class LogScopeMedianModel:
    per_scope: dict[str, float]
    global_log_median: float


def _fit_log_scope_median(train: pd.DataFrame) -> LogScopeMedianModel:
    per_scope = train.groupby(s1.CATEGORY_KEY)["log_cost"].median().to_dict()
    return LogScopeMedianModel(
        per_scope={str(k): float(v) for k, v in per_scope.items()},
        global_log_median=float(train["log_cost"].median()),
    )


def _predict_log_scope_median(model: LogScopeMedianModel, test: pd.DataFrame) -> np.ndarray:
    return np.asarray(
        [
            model.per_scope.get(str(category), model.global_log_median)
            for category in test[s1.CATEGORY_KEY].astype(str)
        ],
        dtype=float,
    )


def _feature_columns(work: pd.DataFrame) -> tuple[list[str], list[str]]:
    # The official challenger sees the same request-time scope as production.
    # Geography, provenance, property history, and post-outcome descriptors are
    # excluded even when they happen to exist on the input dataframe.
    categorical_candidates = [s1.CATEGORY_KEY, pb.CANONICAL_SUBCATEGORY_COLUMN]
    categorical = [c for c in categorical_candidates if c in work.columns]
    numeric: list[str] = []
    return categorical, numeric


def _make_ohe() -> OneHotEncoder:
    return OneHotEncoder(handle_unknown="ignore", sparse_output=False)


def _fit_elastic_net(train: pd.DataFrame) -> Pipeline:
    categorical, numeric = _feature_columns(train)
    transformers: list[tuple[str, Any, list[str]]] = []
    if categorical:
        transformers.append(("cat", _make_ohe(), categorical))
    if numeric:
        transformers.append(("num", StandardScaler(), numeric))
    pre = ColumnTransformer(transformers=transformers, remainder="drop")
    model = ElasticNet(alpha=0.02, l1_ratio=0.15, random_state=SEED, max_iter=10_000)
    pipe = Pipeline([("pre", pre), ("model", model)])
    pipe.fit(train, train["log_cost"].to_numpy(dtype=float))
    return pipe


def _mase(actual: np.ndarray, predicted: np.ndarray) -> float:
    scale = float(np.mean(np.abs(actual - np.median(actual)))) if actual.size else float("nan")
    mae = float(np.mean(np.abs(actual - predicted))) if actual.size else float("nan")
    return float(mae / scale) if scale and np.isfinite(scale) else float("nan")


def _bootstrap_ci(values: np.ndarray, *, n_bootstrap: int, seed: int) -> tuple[float, float]:
    clean = np.asarray(values, dtype=float)
    clean = clean[np.isfinite(clean)]
    if clean.size <= 1:
        return float("nan"), float("nan")
    rng = np.random.RandomState(seed)
    idx = rng.randint(0, clean.size, size=(n_bootstrap, clean.size))
    means = clean[idx].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _metric_row(mode: str, model_name: str, actual: np.ndarray, pred_log: np.ndarray, config: Stage3Config) -> dict[str, Any]:
    predicted = np.exp(pred_log)
    abs_error = np.abs(actual - predicted)
    log_abs_error = np.abs(np.log(actual) - pred_log)
    mae_low, mae_high = _bootstrap_ci(abs_error, n_bootstrap=config.n_bootstrap, seed=config.seed)
    mase_values = abs_error / np.mean(np.abs(actual - np.median(actual)))
    mase_low, mase_high = _bootstrap_ci(mase_values, n_bootstrap=config.n_bootstrap, seed=config.seed + 1)
    log_low, log_high = _bootstrap_ci(log_abs_error, n_bootstrap=config.n_bootstrap, seed=config.seed + 2)
    return {
        "mode": mode,
        "model_name": model_name,
        "n": int(actual.size),
        "mae_dollar": float(abs_error.mean()),
        "mae_ci_low": mae_low,
        "mae_ci_high": mae_high,
        "mase_cost": _mase(actual, predicted),
        "mase_ci_low": mase_low,
        "mase_ci_high": mase_high,
        "mae_log_cost": float(log_abs_error.mean()),
        "log_mae_ci_low": log_low,
        "log_mae_ci_high": log_high,
        "signed_bias": float(np.mean(predicted - actual)),
    }


def run_stage3(df: pd.DataFrame, config: Stage3Config | None = None) -> Stage3Result:
    config = config or Stage3Config()
    work = prepare_stage3_frame(df)
    splits, warnings = _build_splits(work, config)
    rows: list[dict[str, Any]] = []

    for mode, mode_splits in splits.items():
        pooled: dict[str, list[np.ndarray]] = {
            "actual": [],
            MODEL_MEDIAN_SCOPE: [],
            MODEL_ELASTIC_NET: [],
        }
        for train_idx, test_idx in mode_splits:
            train = work.iloc[train_idx].copy()
            test = work.iloc[test_idx].copy()
            actual = test[s1.COST_KEY].to_numpy(dtype=float)
            median = _fit_log_scope_median(train)
            median_pred = _predict_log_scope_median(median, test)
            elastic = _fit_elastic_net(train)
            elastic_pred = elastic.predict(test)
            pooled["actual"].append(actual)
            pooled[MODEL_MEDIAN_SCOPE].append(median_pred)
            pooled[MODEL_ELASTIC_NET].append(elastic_pred)

        actual_all = np.concatenate(pooled["actual"])
        for model_name in MODEL_NAMES:
            pred_all = np.concatenate(pooled[model_name])
            rows.append(_metric_row(mode, model_name, actual_all, pred_all, config))

    by_mode_model = pd.DataFrame(rows).sort_values(["mode", "model_name"]).reset_index(drop=True)
    random_mae = by_mode_model[by_mode_model["mode"] == gv.MODE_RANDOM].set_index("model_name")["mae_dollar"]
    gap_rows = []
    for _, row in by_mode_model.iterrows():
        if row["mode"] == gv.MODE_RANDOM or row["model_name"] not in random_mae:
            continue
        gap_rows.append(
            {
                "mode": row["mode"],
                "model_name": row["model_name"],
                "random_mae": float(random_mae[row["model_name"]]),
                "hard_split_mae": float(row["mae_dollar"]),
                "optimism_gap": float(row["mae_dollar"] - random_mae[row["model_name"]]),
            }
        )
    return Stage3Result(
        by_mode_model=by_mode_model,
        optimism_gap=pd.DataFrame(gap_rows),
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


def write_stage3_report(result: Stage3Result, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "stage3_honest_baseline_summary.md"
    metric_cols = [
        "mode",
        "model_name",
        "n",
        "mae_dollar",
        "mae_ci_low",
        "mae_ci_high",
        "mase_cost",
        "mase_ci_low",
        "mase_ci_high",
        "mae_log_cost",
        "log_mae_ci_low",
        "log_mae_ci_high",
    ]
    content = f"""# Stage 3 - Honest Baselines

Reproducible: seed={result.config.seed}, feature_version=`{result.feature_version}`.

Both baselines are fit on `log(cost)` using training-fold data only:

- `{MODEL_MEDIAN_SCOPE}`: median log-cost by scope, falling back to global log median.
- `{MODEL_ELASTIC_NET}`: elastic-net regression on estimate-time categorical features.

Rows evaluated: {result.n_rows:,}.

## Metrics With Bootstrap 95% CIs

{_md(result.by_mode_model, metric_cols)}

## Random-vs-Hard-Split Gap

{_md(result.optimism_gap, ["mode", "model_name", "random_mae", "hard_split_mae", "optimism_gap"]) if not result.optimism_gap.empty else "n/a"}

## Warnings

{chr(10).join(f"- {w}" for w in result.warnings) if result.warnings else "- none"}
"""
    path.write_text(content)
    return path

"""Grouped ablation: do free external geographic features improve rehab-cost MAE?

Arms (feature sets over the same estimator and the same grouped CV folds):

* ``baseline``   -- service category only
* ``bls``        -- baseline + category-specific BLS labor index
* ``zhvi``       -- baseline + time-aligned, capped ZHVI covariate
* ``bls_zhvi``   -- baseline + both

Validation is GroupKFold by ``project_id`` so line items from the same project
never straddle train/test. We score out-of-fold predictions, attach paired
cluster-bootstrap (resampling whole ``project_id`` groups, not individual rows)
confidence intervals to MAE and to each arm's MAE *delta* vs baseline, and check
per-category MAE so an aggregate win cannot hide a sparse-category regression.

Promotion rule (encoded in :func:`decide_promotion`): promote an arm only if its
held-out MAE improvement over baseline is credible (the 95% bootstrap CI of the
delta lies entirely below zero) AND no category's MAE deteriorates beyond
``CATEGORY_TOLERANCE``. This is the gate that decides whether evaluating paid
sources (RSMeans / Xactware) is even worthwhile.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from realbooks_cost_model.external.labor_index import attach_labor_index
from realbooks_cost_model.external.zhvi import attach_zhvi_covariate

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
MODELING_PATH = os.path.join(_REPO_ROOT, "data", "processed", "modeling_dataset.csv")
REPORT_PATH = os.path.join(_REPO_ROOT, "reports", "external_feature_ablation.md")
TABLE_PATH = os.path.join(_REPO_ROOT, "reports", "tables", "external_feature_ablation.csv")

CATEGORY_COL = "item_category"
TARGET_COL = "observed_cost"
GROUP_COL = "project_id"

ARMS = {
    "baseline": [],
    "bls": ["bls_labor_index"],
    "zhvi": ["zhvi_index"],
    "bls_zhvi": ["bls_labor_index", "zhvi_index"],
}

N_SPLITS = 5
N_BOOTSTRAP = 2000
RANDOM_STATE = 42
SPARSE_CATEGORY_MAX = 50      # categories with fewer rows are "sparse"
CATEGORY_TOLERANCE = 0.02     # allowed per-category MAE worsening (relative)


@dataclass
class ArmResult:
    name: str
    mae: float
    mae_ci: tuple[float, float]
    delta_vs_baseline: float
    delta_ci: tuple[float, float]
    per_category_mae: dict[str, float]
    promoted: bool = False
    reasons: list[str] = field(default_factory=list)


def load_experiment_frame(path: str | os.PathLike[str] = MODELING_PATH) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"zip_code": "string", GROUP_COL: "string", "record_id": "string"})
    df = df[df[TARGET_COL].notna() & (df[TARGET_COL] > 0)].copy()
    # Every row needs a group; fall back to its own record id so it is not dropped.
    df[GROUP_COL] = df[GROUP_COL].fillna(df["record_id"])
    return df.reset_index(drop=True)


def build_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Attach the external covariates once; arms select columns from the result."""
    out = attach_labor_index(df, zip_column="zip_code", category_column=CATEGORY_COL)
    out = attach_zhvi_covariate(out, date_column="project_date", zip_column="zip_code")
    return out


def _estimator(numeric: list[str]) -> Pipeline:
    transformers = [("cat", OneHotEncoder(handle_unknown="ignore"), [CATEGORY_COL])]
    if numeric:
        transformers.append(("num", "passthrough", numeric))
    return Pipeline(
        steps=[
            ("prep", ColumnTransformer(transformers)),
            ("rf", RandomForestRegressor(n_estimators=300, random_state=RANDOM_STATE, n_jobs=-1)),
        ]
    )


def _oof_predictions(df: pd.DataFrame, numeric: list[str]) -> np.ndarray:
    """Out-of-fold predictions (dollars) under GroupKFold, log-target model."""
    X = df[[CATEGORY_COL] + numeric]
    y = np.log1p(df[TARGET_COL].to_numpy(dtype=float))
    groups = df[GROUP_COL].to_numpy()
    preds = np.full(len(df), np.nan)
    splitter = GroupKFold(n_splits=min(N_SPLITS, df[GROUP_COL].nunique()))
    for train_idx, test_idx in splitter.split(X, y, groups):
        model = _estimator(numeric)
        model.fit(X.iloc[train_idx], y[train_idx])
        preds[test_idx] = np.expm1(model.predict(X.iloc[test_idx]))
    return preds


def _mae(actual: np.ndarray, pred: np.ndarray) -> float:
    return float(np.mean(np.abs(actual - pred)))


def _cluster_boot_samples(groups: np.ndarray, n_boot: int, seed: int) -> list[np.ndarray]:
    """Row indices for ``n_boot`` cluster-bootstrap resamples (groups w/ replacement).

    Resampling whole groups preserves within-group correlation; a row-level
    bootstrap treats correlated line items as independent and understates the CIs.
    """
    unique = np.unique(groups)
    group_rows = [np.where(groups == g)[0] for g in unique]
    n_groups = len(unique)
    rng = np.random.default_rng(seed)
    return [
        np.concatenate([group_rows[i] for i in rng.integers(0, n_groups, size=n_groups)])
        for _ in range(n_boot)
    ]


def _fold_assignment(df: pd.DataFrame) -> np.ndarray:
    """GroupKFold fold id per row, matching the ablation's CV."""
    fold = np.full(len(df), -1)
    splitter = GroupKFold(n_splits=min(N_SPLITS, df[GROUP_COL].nunique()))
    X = df[[CATEGORY_COL]]
    y = np.zeros(len(df))
    for i, (_, test_idx) in enumerate(splitter.split(X, y, df[GROUP_COL].to_numpy())):
        fold[test_idx] = i
    return fold


def bls_coverage(df: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Observed vs imputed BLS labor-index coverage by category, metro, and fold."""
    from realbooks_cost_model.external.labor_index import load_zip_to_metro

    if df is None:
        df = load_experiment_frame()
    feats = build_feature_frame(df)
    zip5 = feats["zip_code"].astype("string").str.split(".").str[0].str.zfill(5)
    feats = feats.assign(
        metro=zip5.map(load_zip_to_metro()).fillna("(no metro / no ZIP)"),
        fold=_fold_assignment(feats),
        observed=~feats["bls_labor_index_imputed"].to_numpy(),
    )

    def _summary(by: str) -> pd.DataFrame:
        g = feats.groupby(by)
        out = pd.DataFrame(
            {
                "rows": g.size(),
                "observed": g["observed"].sum(),
                "imputed": g["bls_labor_index_imputed"].sum(),
            }
        )
        out["pct_observed"] = (100 * out["observed"] / out["rows"]).round(1)
        return out.reset_index()

    return {
        "by_category": _summary(CATEGORY_COL),
        "by_metro": _summary("metro"),
        "by_fold": _summary("fold"),
    }


def _render_coverage(tables: dict[str, pd.DataFrame]) -> str:
    lines = [
        "# BLS Labor-Index Coverage (observed vs imputed)",
        "",
        "Rows whose (category, metro) OEWS wage is available use an *observed* labor "
        "index; rows without a metro/ZIP or a suppressed wage fall back to the neutral "
        "index (*imputed*). Folds match the ablation's GroupKFold by `project_id`.",
        "",
    ]
    for title, key in [("By category", "by_category"), ("By metro", "by_metro"), ("By fold", "by_fold")]:
        lines += [f"## {title}", "", tables[key].to_markdown(index=False), ""]
    return "\n".join(lines)


def run_ablation(df: pd.DataFrame | None = None) -> tuple[list[ArmResult], pd.DataFrame]:
    if df is None:
        df = load_experiment_frame()
    feats = build_feature_frame(df)
    actual = feats[TARGET_COL].to_numpy(dtype=float)
    categories = feats[CATEGORY_COL].to_numpy()

    # Out-of-fold predictions per arm (shared row order).
    oof = {name: _oof_predictions(feats, cols) for name, cols in ARMS.items()}

    # Paired CLUSTER bootstrap: resample whole project groups (shared across arms
    # so per-arm deltas stay paired), not individual rows.
    boot_samples = _cluster_boot_samples(feats[GROUP_COL].to_numpy(), N_BOOTSTRAP, RANDOM_STATE)

    base_pred = oof["baseline"]
    base_abs = np.abs(actual - base_pred)

    results: list[ArmResult] = []
    for name, pred in oof.items():
        arm_abs = np.abs(actual - pred)
        mae = float(arm_abs.mean())
        boot_mae = np.array([arm_abs[s].mean() for s in boot_samples])
        mae_ci = (float(np.percentile(boot_mae, 2.5)), float(np.percentile(boot_mae, 97.5)))

        delta = mae - float(base_abs.mean())
        boot_delta = np.array([(arm_abs[s] - base_abs[s]).mean() for s in boot_samples])
        delta_ci = (float(np.percentile(boot_delta, 2.5)), float(np.percentile(boot_delta, 97.5)))

        per_cat = {
            str(c): _mae(actual[categories == c], pred[categories == c])
            for c in np.unique(categories)
        }
        results.append(
            ArmResult(name, mae, mae_ci, delta, delta_ci, per_cat)
        )

    baseline = next(r for r in results if r.name == "baseline")
    cat_counts = pd.Series(categories).value_counts().to_dict()
    for r in results:
        if r.name != "baseline":
            decide_promotion(r, baseline, cat_counts)

    table = _results_table(results, cat_counts)
    return results, table


def decide_promotion(arm: ArmResult, baseline: ArmResult, cat_counts: dict[str, int]) -> None:
    """Apply the promotion rule, recording the decision and its reasons on ``arm``."""
    reasons: list[str] = []

    credible = arm.delta_ci[1] < 0  # whole 95% CI of (arm - baseline) below zero
    if arm.delta_vs_baseline < 0 and credible:
        reasons.append(f"MAE improves by ${-arm.delta_vs_baseline:,.0f} (95% CI entirely < 0).")
    else:
        reasons.append("MAE improvement is not credible (delta CI includes 0 or is positive).")

    regressed = []
    for cat, base_mae in baseline.per_category_mae.items():
        arm_mae = arm.per_category_mae.get(cat, float("inf"))
        if base_mae > 0 and arm_mae > base_mae * (1 + CATEGORY_TOLERANCE):
            tag = "sparse" if cat_counts.get(cat, 0) < SPARSE_CATEGORY_MAX else "dense"
            regressed.append(f"{cat} ({tag}): {base_mae:,.0f}->{arm_mae:,.0f}")
    if regressed:
        reasons.append("Per-category deterioration: " + "; ".join(regressed) + ".")
    else:
        reasons.append("No category deteriorates beyond tolerance.")

    arm.promoted = bool(credible and arm.delta_vs_baseline < 0 and not regressed)
    arm.reasons = reasons


def _results_table(results: list[ArmResult], cat_counts: dict[str, int]) -> pd.DataFrame:
    rows = []
    for r in results:
        rows.append(
            {
                "arm": r.name,
                "mae": round(r.mae, 2),
                "mae_ci_low": round(r.mae_ci[0], 2),
                "mae_ci_high": round(r.mae_ci[1], 2),
                "delta_vs_baseline": round(r.delta_vs_baseline, 2),
                "delta_ci_low": round(r.delta_ci[0], 2),
                "delta_ci_high": round(r.delta_ci[1], 2),
                "credible_improvement": r.delta_ci[1] < 0 and r.delta_vs_baseline < 0,
                "promoted": r.promoted,
            }
        )
    return pd.DataFrame(rows)


def _render_report(results: list[ArmResult], table: pd.DataFrame, n_rows: int) -> str:
    promoted = [r.name for r in results if r.promoted]
    any_promoted = bool(promoted)
    lines = [
        "# External Feature Ablation: Free-Source Geography",
        "",
        f"Dataset: `data/processed/modeling_dataset.csv` ({n_rows} priced rows, "
        f"grouped by `{GROUP_COL}`). Estimator: RandomForest on `log1p(observed_cost)`, "
        f"GroupKFold ({N_SPLITS} folds). CIs: {N_BOOTSTRAP}× paired cluster bootstrap "
        f"over `{GROUP_COL}` groups.",
        "",
        "## Held-out MAE by arm",
        "",
        table.to_markdown(index=False),
        "",
        "## Promotion decisions",
        "",
    ]
    for r in results:
        if r.name == "baseline":
            continue
        verdict = "PROMOTE" if r.promoted else "DO NOT PROMOTE"
        lines.append(f"### `{r.name}` — {verdict}")
        lines.extend(f"- {reason}" for reason in r.reasons)
        lines.append("")
    lines += [
        "## Decision: evaluate paid sources (RSMeans / Xactware)?",
        "",
        (
            "**Yes — proceed to scope RSMeans/Xactware.** A free-source geographic feature "
            "improved held-out MAE with a credible interval and no sparse-category regression, "
            "so better geography materially helps and finer paid geography is worth pricing."
            if any_promoted
            else
            "**Not yet — do not spend on RSMeans/Xactware.** No free-source geographic feature "
            "produced a credible held-out MAE improvement without category regressions. Better "
            "geography has not yet been shown to materially help on this dataset, so paid finer "
            "geography is not justified until (a) the BLS SW-FL labor coverage is completed and "
            "(b) more geographically diverse observed transactions are available."
        ),
        "",
        "## Status & caveats",
        "",
        "- **Implementation complete; BLS validation pending.** The six-metro OEWS pull "
        "(2025 release) is done; the only imputed BLS rows are those with no ZIP (see "
        "`reports/bls_coverage.md`). Pending validation: independent confirmation of the "
        "OEWS values and a re-test once more geographically diverse observed transactions "
        "exist.",
        "- ZHVI is used only as a capped, time-aligned contextual covariate, never as a "
        "multiplier or target.",
        "- Observed rows span few metros, so geographic contrast is limited by the data, not "
        "only by the features.",
        "",
    ]
    return "\n".join(lines)


COVERAGE_PATH = os.path.join(_REPO_ROOT, "reports", "bls_coverage.md")


def main() -> None:
    df = load_experiment_frame()
    results, table = run_ablation(df)
    os.makedirs(os.path.dirname(TABLE_PATH), exist_ok=True)
    table.to_csv(TABLE_PATH, index=False)
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        fh.write(_render_report(results, table, len(df)))

    coverage = bls_coverage(df)
    with open(COVERAGE_PATH, "w", encoding="utf-8") as fh:
        fh.write(_render_coverage(coverage))

    print(table.to_string(index=False))
    print("\nBLS coverage by category:")
    print(coverage["by_category"].to_string(index=False))
    print(f"\nReport   -> {REPORT_PATH}\nTable    -> {TABLE_PATH}\nCoverage -> {COVERAGE_PATH}")


if __name__ == "__main__":
    main()

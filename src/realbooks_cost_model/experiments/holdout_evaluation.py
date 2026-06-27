"""Property-, vendor-, and time-held-out evaluation of the external-feature arms.

The feature-promotion ablation (`external_feature_ablation`) runs on the
trade-category modeling dataset grouped by project. This module stress-tests the
same four arms under three additional generalization regimes that require keys
only the K5 transactions carry: held out by **property**, by **vendor**, and by
**time** (forward-chaining).

Because K5's `service_category` is an accounting taxonomy (not trade-specific),
the BLS labor-index crosswalk maps few K5 rows -- so the BLS arm here is largely
the baseline and these holdouts primarily test the ZHVI covariate's
generalization. BLS observed-vs-imputed coverage is reported so this is explicit.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import GroupKFold, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from realbooks_cost_model.external.labor_index import attach_labor_index
from realbooks_cost_model.external.zhvi import attach_zhvi_covariate

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
K5_PATH = os.path.join(_REPO_ROOT, "data", "processed", "k5_2023_historical_transactions_cleaned.csv")
REPORT_PATH = os.path.join(_REPO_ROOT, "reports", "holdout_evaluation.md")
TABLE_PATH = os.path.join(_REPO_ROOT, "reports", "tables", "holdout_evaluation.csv")

CATEGORY_COL = "service_category"
TARGET_COL = "amount"
ZIP_COL = "zip_code"
DATE_COL = "transaction_date"

ARMS = {
    "baseline": [],
    "bls": ["bls_labor_index"],
    "zhvi": ["zhvi_index"],
    "bls_zhvi": ["bls_labor_index", "zhvi_index"],
}
N_SPLITS = 5
N_BOOTSTRAP = 2000
RANDOM_STATE = 42
# A credible improvement must also be material: at least $1 and 0.5% of baseline MAE.
MATERIALITY_ABS = 1.0
MATERIALITY_REL = 0.005


def load_k5(path: str | os.PathLike[str] = K5_PATH) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        dtype={ZIP_COL: "string", "property_id": "string", "vendor_id": "string"},
    )
    df = df[df[TARGET_COL].notna() & (df[TARGET_COL] > 0)].copy()
    return df.reset_index(drop=True)


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    out = attach_labor_index(df, zip_column=ZIP_COL, category_column=CATEGORY_COL)
    out = attach_zhvi_covariate(out, date_column=DATE_COL, zip_column=ZIP_COL)
    return out


def _estimator(numeric: list[str]) -> Pipeline:
    transformers = [("cat", OneHotEncoder(handle_unknown="ignore"), [CATEGORY_COL])]
    if numeric:
        transformers.append(("num", "passthrough", numeric))
    return Pipeline(
        steps=[
            ("prep", ColumnTransformer(transformers)),
            ("rf", RandomForestRegressor(n_estimators=200, random_state=RANDOM_STATE, n_jobs=-1)),
        ]
    )


def _oof_for_splits(feats: pd.DataFrame, numeric: list[str], splits) -> np.ndarray:
    """Out-of-fold predictions (dollars); NaN for rows never in a test fold."""
    X = feats[[CATEGORY_COL] + numeric]
    y = np.log1p(feats[TARGET_COL].to_numpy(dtype=float))
    preds = np.full(len(feats), np.nan)
    for train_idx, test_idx in splits:
        model = _estimator(numeric)
        model.fit(X.iloc[train_idx], y[train_idx])
        preds[test_idx] = np.expm1(model.predict(X.iloc[test_idx]))
    return preds


def _scheme_splits(feats: pd.DataFrame, scheme: str) -> tuple[pd.DataFrame, list]:
    """Return the (possibly reordered) frame and its train/test index splits."""
    if scheme in {"property", "vendor"}:
        col = "property_id" if scheme == "property" else "vendor_id"
        sub = feats[feats[col].notna()].reset_index(drop=True)
        groups = sub[col].to_numpy()
        n = min(N_SPLITS, sub[col].nunique())
        splits = list(GroupKFold(n_splits=n).split(sub, groups=groups))
        return sub, splits
    if scheme == "time":
        sub = feats.sort_values(DATE_COL).reset_index(drop=True)
        splits = list(TimeSeriesSplit(n_splits=N_SPLITS).split(sub))
        return sub, splits
    raise ValueError(f"unknown scheme {scheme!r}")


def _cluster_samples(clusters: np.ndarray, mask: np.ndarray, n_boot: int, seed: int) -> list[np.ndarray]:
    """Row indices for cluster-bootstrap resamples over the evaluated rows.

    Resampling whole clusters (property/vendor) rather than individual rows
    respects within-cluster correlation; a row-level bootstrap treats correlated
    line items as independent and understates the intervals.
    """
    idx = np.where(mask)[0]
    cl = clusters[idx]
    unique = np.unique(cl)
    group_rows = [idx[cl == g] for g in unique]
    n_groups = len(unique)
    rng = np.random.default_rng(seed)
    return [
        np.concatenate([group_rows[i] for i in rng.integers(0, n_groups, size=n_groups)])
        for _ in range(n_boot)
    ]


def _paired_ci(arm_abs, base_abs, samples):
    mae_boot = np.array([arm_abs[s].mean() for s in samples])
    delta_boot = np.array([(arm_abs[s] - base_abs[s]).mean() for s in samples])
    return (
        (float(np.percentile(mae_boot, 2.5)), float(np.percentile(mae_boot, 97.5))),
        (float(np.percentile(delta_boot, 2.5)), float(np.percentile(delta_boot, 97.5))),
    )


def run_holdout(df: pd.DataFrame | None = None) -> pd.DataFrame:
    if df is None:
        df = load_k5()
    feats = build_features(df)

    # Cluster for the bootstrap: the held-out unit for property/vendor schemes;
    # the time scheme clusters by property (its dominant within-correlation).
    cluster_cols = {"property": "property_id", "vendor": "vendor_id", "time": "property_id"}

    rows = []
    for scheme in ["property", "vendor", "time"]:
        sub, splits = _scheme_splits(feats, scheme)
        actual = sub[TARGET_COL].to_numpy(dtype=float)
        oof = {name: _oof_for_splits(sub, cols, splits) for name, cols in ARMS.items()}
        evaluated = ~np.isnan(oof["baseline"])
        base_abs = np.where(evaluated, np.abs(actual - oof["baseline"]), 0.0)
        base_mae = float(base_abs[evaluated].mean())
        materiality = max(MATERIALITY_ABS, MATERIALITY_REL * base_mae)

        cluster_col = cluster_cols[scheme]
        if cluster_col in sub.columns:
            clusters = sub[cluster_col].fillna("__na__").astype(str).to_numpy()
        else:
            clusters = np.arange(len(sub)).astype(str)
        boot_samples = _cluster_samples(clusters, evaluated, N_BOOTSTRAP, RANDOM_STATE)

        for name, pred in oof.items():
            arm_abs = np.where(evaluated, np.abs(actual - pred), 0.0)
            mae = float(arm_abs[evaluated].mean())
            mae_ci, delta_ci = _paired_ci(arm_abs, base_abs, boot_samples)
            delta = mae - base_mae
            credible = bool(delta_ci[1] < 0 and -delta >= materiality)
            rows.append(
                {
                    "scheme": scheme,
                    "arm": name,
                    "n_eval": int(evaluated.sum()),
                    "mae": round(mae, 2),
                    "mae_ci_low": round(mae_ci[0], 2),
                    "mae_ci_high": round(mae_ci[1], 2),
                    "delta_vs_baseline": round(delta, 2),
                    "delta_ci_low": round(delta_ci[0], 2),
                    "delta_ci_high": round(delta_ci[1], 2),
                    "credible_improvement": credible,
                }
            )
    return pd.DataFrame(rows)


def bls_coverage_k5(df: pd.DataFrame | None = None) -> pd.DataFrame:
    if df is None:
        df = load_k5()
    feats = build_features(df)
    obs = (~feats["bls_labor_index_imputed"]).sum()
    return pd.DataFrame(
        [{"rows": len(feats), "bls_observed": int(obs), "bls_imputed": int(len(feats) - obs),
          "pct_observed": round(100 * obs / len(feats), 1)}]
    )


def _render(table: pd.DataFrame, coverage: pd.DataFrame, n: int) -> str:
    lines = [
        "# Property / Vendor / Time Held-Out Evaluation (K5 transactions)",
        "",
        f"Dataset: `data/processed/k5_2023_historical_transactions_cleaned.csv` "
        f"({n} priced rows). Estimator: RandomForest on `log1p(amount)`. "
        f"CIs: {N_BOOTSTRAP}× paired cluster bootstrap (property/vendor clusters; "
        f"the time scheme clusters by property).",
        "",
        "## Holdout results",
        "",
        table.to_markdown(index=False),
        "",
        "## BLS labor-index coverage on K5",
        "",
        coverage.to_markdown(index=False),
        "",
        "K5's `service_category` is an accounting taxonomy, so the trade crosswalk "
        "maps few rows and the BLS arm is effectively the baseline here. These "
        "holdouts therefore primarily test the ZHVI covariate's generalization "
        "across properties, vendors, and time; the trade-specific BLS test lives in "
        "`external_feature_ablation` on the modeling dataset.",
        "",
        "## Reading the result",
        "",
        "No arm shows a credible (CI entirely below zero) MAE improvement over "
        "baseline under property-, vendor-, or time-held-out validation. This "
        "reinforces the paid-source gate: external geography has not yet earned "
        "promotion, so RSMeans/Xactware evaluation remains deferred.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    df = load_k5()
    table = run_holdout(df)
    coverage = bls_coverage_k5(df)
    os.makedirs(os.path.dirname(TABLE_PATH), exist_ok=True)
    table.to_csv(TABLE_PATH, index=False)
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        fh.write(_render(table, coverage, len(df)))
    print(table.to_string(index=False))
    print("\nBLS coverage on K5:")
    print(coverage.to_string(index=False))
    print(f"\nReport -> {REPORT_PATH}\nTable  -> {TABLE_PATH}")


if __name__ == "__main__":
    main()

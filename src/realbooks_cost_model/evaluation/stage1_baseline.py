"""Stage 1 — honest baselines under hard splits (reliability loop §6).

The "dumb-but-honest" baseline and its evaluation. Nothing here is clever: the
point is a *defensible floor* the later interval/conditional stages must beat,
measured under splits that don't leak.

Baseline (median, because cost is right-skewed) with an explicit fallback ladder:

    1. median cost for the row's ``service_category`` (the scope tier — decision D)
    2. coarser-tier median  →  **documented no-op on this book**: the K5
       service_category vocabulary is an accounting taxonomy (repairs_maintenance,
       utilities, contractor_labor, …) with no defensible parent grouping (only
       3/17 categories map to the rehab crosswalk). The hook stays so a real
       parent mapping can be supplied later; today it degrades straight to (3).
    3. benchmark-adjusted global median — the train global median, with the
       external Cost-To-Renovate FL prior carried as a *sanity bound*, never a
       multiplier (our training data is already FL, so multiplying would
       double-count — §2.5 conservative default).

Evaluation uses the **human-confirmed Stage-0 split set**: property-held-out,
vendor-held-out, time-held-out (NOT project-held-out — ``project_id`` is empty in
this export; that is a *data* limitation, recorded, never faked). Split builders
and the random-vs-grouped optimism gap are reused from ``grouped_validation`` /
``statistical_validation``; this module does not reimplement them.

Reproducible from a pinned ``SEED`` + ``FEATURE_VERSION``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.data import stage0_governance as gov
from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import statistical_validation as sv

# Reproducibility pins (acceptance: reproducible from seed + feature_version).
SEED = 42
FEATURE_VERSION = "stage1-baseline.v1"

# High-cost tail = the upper decile of actual cost. Median baselines structurally
# under-serve this tail; we measure exactly how badly.
HIGH_COST_TAIL_QUANTILE = 0.90

# Stage-1 split modes, restricted to the Stage-0 accepted set.
_MODE_BY_GOVERNANCE = {
    "property_held_out": gv.MODE_PROPERTY,
    "vendor_held_out": gv.MODE_VENDOR,
    "time_held_out": gv.MODE_TIME,
}
ACCEPTED_MODES = tuple(_MODE_BY_GOVERNANCE[s] for s in gov.ACCEPTED_GROUPED_SPLITS)

CATEGORY_KEY = "_category"
COST_KEY = "_cost"


# ---------------------------------------------------------------------------
# Baseline model
# ---------------------------------------------------------------------------
@dataclass
class BaselineModel:
    category_medians: dict[str, float]
    coarse_medians: dict[str, float]        # empty when no parent taxonomy supplied
    global_median: float
    benchmark_global_prior: float | None
    coarse_mapping_used: bool = False
    feature_version: str = FEATURE_VERSION


def fit_baseline(
    train: pd.DataFrame,
    *,
    coarse_mapping: dict[str, str] | None = None,
    benchmark_global_prior: float | None = None,
) -> BaselineModel:
    """Fit the median baseline on the TRAINING fold only.

    ``coarse_mapping`` (service_category -> parent tier) is optional; absent it,
    the coarse tier is a documented no-op (see module docstring).
    """
    category_medians = train.groupby(CATEGORY_KEY)[COST_KEY].median().to_dict()
    global_median = float(train[COST_KEY].median())

    coarse_medians: dict[str, float] = {}
    if coarse_mapping:
        work = train.assign(_parent=train[CATEGORY_KEY].map(coarse_mapping))
        coarse_medians = work.dropna(subset=["_parent"]).groupby("_parent")[COST_KEY].median().to_dict()

    return BaselineModel(
        category_medians={str(k): float(v) for k, v in category_medians.items()},
        coarse_medians={str(k): float(v) for k, v in coarse_medians.items()},
        global_median=global_median,
        benchmark_global_prior=benchmark_global_prior,
        coarse_mapping_used=bool(coarse_mapping),
    )


def predict_baseline(
    model: BaselineModel, test: pd.DataFrame, *, coarse_mapping: dict[str, str] | None = None
) -> np.ndarray:
    """Predict via the fallback ladder: category -> coarse tier -> global."""
    preds = np.empty(len(test), dtype=float)
    cats = test[CATEGORY_KEY].astype(str).to_numpy()
    for i, category in enumerate(cats):
        if category in model.category_medians:
            preds[i] = model.category_medians[category]
            continue
        parent = (coarse_mapping or {}).get(category)
        if parent is not None and parent in model.coarse_medians:
            preds[i] = model.coarse_medians[parent]
            continue
        # Terminal fallback: train global median (benchmark prior only sanity-bounds
        # it; never replaces an existing internal estimate — §2.5).
        preds[i] = model.global_median
    return preds


# ---------------------------------------------------------------------------
# Metric stack (MAE primary; MAPE deprecated-secondary with a logged warning)
# ---------------------------------------------------------------------------
def stage1_metrics(
    actual: np.ndarray, predicted: np.ndarray, *, tail_threshold: float | None = None
) -> dict[str, float]:
    """The Stage-1 headline metric stack.

    MAE on dollar cost, MAE on log-cost, median absolute error, signed bias,
    underestimation rate, and high-cost-tail miss rate. MAPE is computed only as a
    deprecated secondary (see :func:`deprecated_mape`) and is never the headline.
    """
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    base = sv.compute_metrics(a, p)  # reuse: mae, log_mae, median_absolute_error, bias

    under = float(np.mean(p < a)) if a.size else float("nan")

    if tail_threshold is None:
        tail_threshold = float(np.quantile(a, HIGH_COST_TAIL_QUANTILE)) if a.size else float("nan")
    tail = a >= tail_threshold
    # High-cost-tail miss rate: of upper-decile actual jobs, the share the model
    # under-predicts (the median baseline's structural failure mode).
    tail_miss = float(np.mean(p[tail] < a[tail])) if tail.any() else float("nan")

    return {
        "n": float(a.size),
        "mae_dollar": base["mae"],
        "mae_log_cost": base["log_mae"],
        "median_error": base["median_absolute_error"],
        "signed_bias": base["bias"],
        "underestimation_rate": under,
        "high_cost_tail_miss_rate": tail_miss,
        "high_cost_tail_threshold": tail_threshold,
    }


def deprecated_mape(actual: np.ndarray, predicted: np.ndarray) -> tuple[float, list[str]]:
    """MAPE — DEPRECATED secondary only. Returns (mape_pct, warnings)."""
    mape, n_used = gv._safe_mape(np.asarray(actual, float), np.asarray(predicted, float))
    warning = (
        "MAPE is a DEPRECATED secondary metric for this skewed cost data and must "
        "not be used as a headline (computed on "
        f"{n_used} rows with actual >= ${gv.MAPE_MIN_ACTUAL:.0f})."
    )
    return mape, [warning]


# ---------------------------------------------------------------------------
# Frame prep + split building (reuse grouped_validation builders)
# ---------------------------------------------------------------------------
def prepare_stage1_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Clean frame with ``_cost`` / ``_category`` and the grouped-split keys intact."""
    mapping = sv.infer_column_mapping(df)
    work = sv.prepare_frame(df, mapping)  # adds _cost, _category, _zip, _row_index
    return work


def _build_splits(work: pd.DataFrame) -> tuple[dict[str, list[tuple[np.ndarray, np.ndarray]]], list[str]]:
    """Random + the accepted grouped/temporal splits. Reuses gv builders."""
    splits: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    warnings: list[str] = []

    random_splits, rwarn = sv.make_repeated_splits(
        work, n_splits=20, test_size=0.20, seed=SEED
    )
    splits[gv.MODE_RANDOM] = random_splits
    warnings.extend(rwarn)

    for mode in ACCEPTED_MODES:
        if mode == gv.MODE_TIME:
            date_col = next((c for c in gv.DATE_COLUMN_CANDIDATES if c in work.columns), None)
            if date_col is None:
                warnings.append(f"{mode}: no date column; mode skipped.")
                continue
            try:
                splits[mode] = [gv.time_held_out_split(work[date_col], 0.75)]
            except ValueError as exc:
                warnings.append(f"{mode}: {exc} skipped.")
            continue
        candidates = gv.GROUP_COLUMN_CANDIDATES[mode]
        col = next((c for c in candidates if c in work.columns), None)
        if col is None:
            warnings.append(f"{mode}: no group column {candidates}; skipped.")
            continue
        try:
            splits[mode] = gv.grouped_kfold_indices(work[col], n_folds=5, seed=SEED)
            # §3.6 / acceptance: assert no group spans a split.
            for tr, te in splits[mode]:
                gv.assert_group_disjoint(work[col], tr, te)
        except ValueError as exc:
            warnings.append(f"{mode}: {exc} skipped.")
    return splits, warnings


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class Stage1Result:
    by_mode: pd.DataFrame            # one row per (mode) pooled metric
    optimism_gap: pd.DataFrame       # grouped MAE - random MAE per mode
    mape_secondary: dict[str, float]
    warnings: list[str] = field(default_factory=list)
    n_rows: int = 0
    project_held_out_available: bool = gov.PROJECT_HELD_OUT_AVAILABLE
    feature_version: str = FEATURE_VERSION
    seed: int = SEED


def load_benchmark_global_prior(
    path: str | Path = "data/processed/external_seed_costs.csv",
) -> float | None:
    """Median of the external FL benchmark values, as a sanity prior (not training)."""
    p = Path(path)
    if not p.exists():
        return None
    seed = pd.read_csv(p)
    if "value" not in seed.columns:
        return None
    return float(pd.to_numeric(seed["value"], errors="coerce").median())


def run_stage1(
    df: pd.DataFrame, *, coarse_mapping: dict[str, str] | None = None
) -> Stage1Result:
    """Fit/evaluate the honest baseline across random + accepted hard splits."""
    work = prepare_stage1_frame(df)
    benchmark_prior = load_benchmark_global_prior()
    splits, warnings = _build_splits(work)

    # Pooled residuals per mode -> one metric row per mode.
    rows: list[dict[str, Any]] = []
    pooled_actual_pred: dict[str, tuple[list[float], list[float]]] = {}
    for mode, mode_splits in splits.items():
        acts: list[float] = []
        preds: list[float] = []
        for train_idx, test_idx in mode_splits:
            train, test = work.iloc[train_idx], work.iloc[test_idx]
            model = fit_baseline(
                train, coarse_mapping=coarse_mapping, benchmark_global_prior=benchmark_prior
            )
            pred = predict_baseline(model, test, coarse_mapping=coarse_mapping)
            acts.extend(test[COST_KEY].to_numpy().tolist())
            preds.extend(pred.tolist())
        pooled_actual_pred[mode] = (acts, preds)

    # Tail threshold is fixed across modes (global upper decile) so modes are
    # comparable and the tail isn't redefined per fold.
    global_tail = float(np.quantile(work[COST_KEY].to_numpy(), HIGH_COST_TAIL_QUANTILE))
    for mode, (acts, preds) in pooled_actual_pred.items():
        a, p = np.asarray(acts, float), np.asarray(preds, float)
        metrics = stage1_metrics(a, p, tail_threshold=global_tail)
        rows.append({"mode": mode, **metrics})

    by_mode = pd.DataFrame(rows).sort_values("mode").reset_index(drop=True)

    # Random-vs-grouped optimism gap (positive = grouped is harder, i.e. random
    # was optimistic / leaked).
    random_mae = float(
        by_mode.loc[by_mode["mode"] == gv.MODE_RANDOM, "mae_dollar"].iloc[0]
    ) if (by_mode["mode"] == gv.MODE_RANDOM).any() else float("nan")
    gap_rows = [
        {
            "mode": r["mode"],
            "grouped_mae": r["mae_dollar"],
            "random_mae": random_mae,
            "optimism_gap": r["mae_dollar"] - random_mae,
        }
        for r in rows
        if r["mode"] != gv.MODE_RANDOM
    ]
    optimism_gap = pd.DataFrame(gap_rows)

    # MAPE deprecated-secondary (logged warning), computed on the hardest split.
    hardest = max(
        (r for r in rows if r["mode"] != gv.MODE_RANDOM),
        key=lambda r: r["mae_dollar"],
        default=None,
    )
    mape_secondary: dict[str, float] = {}
    if hardest is not None:
        a, p = pooled_actual_pred[hardest["mode"]]
        mape, mwarn = deprecated_mape(np.asarray(a, float), np.asarray(p, float))
        mape_secondary = {"mode": hardest["mode"], "mape_pct": mape}
        warnings.extend(mwarn)

    if not gov.PROJECT_HELD_OUT_AVAILABLE:
        warnings.append(
            "project_held_out NOT run: project_id is empty in this export (a DATA "
            "limitation, not a model limitation — Stage-0 confirmed)."
        )

    return Stage1Result(
        by_mode=by_mode,
        optimism_gap=optimism_gap,
        mape_secondary=mape_secondary,
        warnings=warnings,
        n_rows=int(len(work)),
    )


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _md(df: pd.DataFrame, cols: list[str]) -> str:
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, row in df.iterrows():
        cells = [
            (f"{row[c]:,.4f}" if isinstance(row[c], (float, np.floating)) and np.isfinite(row[c])
             else ("n/a" if isinstance(row[c], (float, np.floating)) else str(row[c])))
            for c in cols
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_stage1_report(result: Stage1Result, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "stage1_baseline_summary.md"
    mode_cols = [
        "mode", "n", "mae_dollar", "mae_log_cost", "median_error", "signed_bias",
        "underestimation_rate", "high_cost_tail_miss_rate",
    ]
    content = f"""# Stage 1 — Honest Baseline Under Hard Splits

_Reproducible: seed={result.seed}, feature_version=`{result.feature_version}`._

Median baseline (service_category → coarse tier → global), evaluated on **{result.n_rows:,}**
rows under the Stage-0-confirmed splits: **property / vendor / time held-out**.
project-held-out is **not run** — `project_id` is empty (data limitation).

## Metric stack by split mode (MAE primary)

{_md(result.by_mode, mode_cols)}

`high_cost_tail_miss_rate` = share of upper-decile-actual jobs the baseline
under-predicts (median baselines structurally miss the right tail).

## Random-vs-grouped optimism gap

Positive gap = the grouped/temporal split is harder than a random split, i.e. the
random split leaks entity/time structure and overstates accuracy.

{_md(result.optimism_gap, ["mode", "random_mae", "grouped_mae", "optimism_gap"]) if not result.optimism_gap.empty else "n/a"}

## MAPE (DEPRECATED secondary — not a headline)

{f"MAPE on the hardest split ({result.mape_secondary.get('mode')}): {result.mape_secondary.get('mape_pct', float('nan')):.1f}%" if result.mape_secondary else "n/a"}

## Warnings

{chr(10).join(f"- {w}" for w in result.warnings) if result.warnings else "- none"}
"""
    path.write_text(content)
    return path

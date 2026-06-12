"""Grouped out-of-sample validation by property, vendor, time, and ZIP.

Why grouped splits
------------------
Random 80/20 splits are optimistic for this dataset: the same property or
vendor appears on both sides of a random split, so the model is partly tested
on patterns it memorized from the very same entity. Grouped validation holds
out *entire* properties, vendors, time periods, or ZIPs, which is much closer
to the production question: "how well do we estimate a job we have never seen
for an entity we have never seen?"

Models compared (all fit on the training fold only):

- ``global_median`` — sanity floor.
- ``service_category_median`` — the conservative production baseline.
- ``service_subcategory_median`` — additive taxonomy layer: median per
  (category, subcategory), falling back to the category median when the row
  has no subcategory or the cell was unseen in training.
- ``geographic_fallback_median`` — mirror of the resolver's tiered fallback
  (zip -> zone -> county -> cbsa -> state), reused from
  ``evaluation.statistical_validation`` without touching the resolver.
- ``credibility_weighted_geographic`` — EXPERIMENTAL: blends the local
  geography median with the category baseline via ``w = n/(n+k)``.

This module is additive: it changes no estimator, resolver, zone mapping, or
demo behavior, and it never mutates inputs. Candidate pricing zones remain
experimental; nothing here promotes geography.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import statistical_validation as sv

MODEL_SUBCATEGORY = "service_subcategory_median"
GROUPED_MODEL_NAMES = (
    sv.MODEL_GLOBAL,
    sv.MODEL_CATEGORY,
    MODEL_SUBCATEGORY,
    sv.MODEL_GEO,
    sv.MODEL_CREDIBILITY,
)
EXPERIMENTAL_MODELS = (sv.MODEL_CREDIBILITY,)

MODE_RANDOM = "random_80_20"
MODE_PROPERTY = "property_held_out"
MODE_VENDOR = "vendor_held_out"
MODE_TIME = "time_held_out"
MODE_ZIP = "zip_held_out"
GROUPED_MODES = (MODE_PROPERTY, MODE_VENDOR, MODE_TIME, MODE_ZIP)

GROUP_COLUMN_CANDIDATES: dict[str, tuple[str, ...]] = {
    MODE_PROPERTY: ("property_id",),
    MODE_VENDOR: ("vendor_id", "vendor"),
    MODE_ZIP: ("zip_code",),
}
DATE_COLUMN_CANDIDATES = ("transaction_date", "project_date", "date")

# MAPE is only computed where actual cost is comfortably positive; tiny
# denominators turn MAPE into noise.
MAPE_MIN_ACTUAL = 1.0


@dataclass(frozen=True)
class GroupedValidationConfig:
    seed: int = 42
    k: int = sv.DEFAULT_K
    min_support: int = sv.DEFAULT_MIN_SUPPORT
    n_folds: int = 5
    n_random_splits: int = 20
    test_size: float = 0.20
    time_train_fraction: float = 0.75
    sparse_cell_threshold: int = 10


@dataclass
class GroupedValidationResult:
    per_fold: pd.DataFrame
    overall: pd.DataFrame
    residuals: pd.DataFrame
    drop_summary: pd.DataFrame
    by_category_taxonomy: pd.DataFrame
    undersupported_cells: pd.DataFrame
    warnings: list[str] = field(default_factory=list)
    config: GroupedValidationConfig = field(default_factory=GroupedValidationConfig)
    dataset_summary: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Split builders (leakage-checked)
# ---------------------------------------------------------------------------
def grouped_kfold_indices(
    groups: pd.Series, n_folds: int, seed: int
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Grouped K-fold: every group's rows land entirely in train OR test.

    Groups are shuffled deterministically (seeded) and dealt round-robin into
    folds by descending size to keep fold sizes balanced. Raises ValueError if
    fewer than 2 usable groups exist.
    """
    values = groups.astype("string")
    usable = values.dropna()
    unique = sorted(usable.unique().tolist())
    if len(unique) < 2:
        raise ValueError("Grouped split needs at least 2 distinct groups.")
    rng = np.random.RandomState(seed)
    rng.shuffle(unique)
    sizes = usable.value_counts()
    # Stable sort by descending size; the seeded shuffle order breaks ties, so
    # the assignment is balanced AND deterministic for a fixed seed.
    ordered = sorted(unique, key=lambda g: -int(sizes[g]))
    n_folds = min(n_folds, len(unique))
    fold_groups: list[list[str]] = [[] for _ in range(n_folds)]
    fold_sizes = [0] * n_folds
    for group in ordered:
        target = int(np.argmin(fold_sizes))
        fold_groups[target].append(group)
        fold_sizes[target] += int(sizes[group])

    positions = np.arange(len(groups))
    splits: list[tuple[np.ndarray, np.ndarray]] = []
    for members in fold_groups:
        in_test = values.isin(members).to_numpy() & usable.reindex(values.index).notna().to_numpy()
        test_idx = positions[in_test]
        train_idx = positions[~in_test & values.notna().to_numpy()]
        if len(test_idx) == 0 or len(train_idx) == 0:
            continue
        assert_group_disjoint(values, train_idx, test_idx)
        splits.append((train_idx, test_idx))
    if not splits:
        raise ValueError("Could not build any non-empty grouped folds.")
    return splits


def time_held_out_split(
    dates: pd.Series, train_fraction: float
) -> tuple[np.ndarray, np.ndarray]:
    """Chronological split: train strictly earlier than every test date.

    The cutoff date (the date at the train-fraction row quantile) goes to the
    training side in full, so ``max(train dates) < min(test dates)`` always
    holds. Raises ValueError when no usable cutoff exists (e.g. one date).
    """
    parsed = pd.to_datetime(dates, errors="coerce")
    valid = parsed.notna().to_numpy()
    positions = np.arange(len(parsed))
    usable = positions[valid]
    if len(usable) < 4 or parsed.dropna().nunique() < 2:
        raise ValueError("Time-held-out split needs >= 4 dated rows across >= 2 distinct dates.")
    order = usable[np.argsort(parsed.to_numpy()[usable], kind="stable")]
    n_train = max(1, int(np.floor(train_fraction * len(order))))
    cutoff = parsed.iloc[order[n_train - 1]]
    train_mask = valid & (parsed <= cutoff).to_numpy()
    test_mask = valid & (parsed > cutoff).to_numpy()
    train_idx, test_idx = positions[train_mask], positions[test_mask]
    if len(test_idx) == 0:
        raise ValueError("Time-held-out split produced an empty test side (dates too concentrated).")
    assert parsed.iloc[train_idx].max() < parsed.iloc[test_idx].min()
    return train_idx, test_idx


def assert_group_disjoint(groups: pd.Series, train_idx: np.ndarray, test_idx: np.ndarray) -> None:
    """Raise AssertionError if any group value appears in both train and test."""
    train_groups = set(groups.iloc[train_idx].dropna().tolist())
    test_groups = set(groups.iloc[test_idx].dropna().tolist())
    overlap = train_groups & test_groups
    if overlap:
        raise AssertionError(f"Group leakage between train and test: {sorted(overlap)[:5]}")


# ---------------------------------------------------------------------------
# Frame preparation
# ---------------------------------------------------------------------------
SUBCATEGORY_COLUMN_CANDIDATES = ("service_subcategory", "sub_category", "item_subcategory")


def prepare_grouped_frame(df: pd.DataFrame, mapping: sv.ColumnMapping) -> tuple[pd.DataFrame, dict[str, int]]:
    """Clean frame + drop accounting. Adds ``_subcategory_key`` where available."""
    n_input = len(df)
    work = sv.prepare_frame(df, mapping)
    drops = {"rows_input": n_input, "rows_dropped_missing_cost_or_category": n_input - len(work)}

    sub_col = next((c for c in SUBCATEGORY_COLUMN_CANDIDATES if c in work.columns), None)
    if sub_col is not None:
        sub = work[sub_col].astype("string").str.strip().str.lower()
        sub = sub.where(sub.notna() & (sub != ""), other=pd.NA)
        work["_subcategory_key"] = work["_category"].str.cat(sub, sep="/", na_rep="").where(sub.notna(), other=pd.NA)
    else:
        work["_subcategory_key"] = pd.NA
    drops["rows_without_subcategory"] = int(work["_subcategory_key"].isna().sum())
    return work, drops


def _first_present(df: pd.DataFrame, candidates: Sequence[str]) -> str | None:
    return next((c for c in candidates if c in df.columns), None)


# ---------------------------------------------------------------------------
# Fit / predict for one fold
# ---------------------------------------------------------------------------
def _predict_fold(
    train: pd.DataFrame,
    test: pd.DataFrame,
    mapping: sv.ColumnMapping,
    config: GroupedValidationConfig,
) -> pd.DataFrame:
    global_median = sv.fit_global_median(train)
    category_medians = sv.fit_service_category_medians(train)
    geo_stats = sv.fit_geographic_medians(train, mapping)
    preds = sv.predict_models_for_test(
        test, mapping, global_median, category_medians, geo_stats, config.k, config.min_support
    )

    sub_medians = (
        train.dropna(subset=["_subcategory_key"]).groupby("_subcategory_key")["_cost"].median().to_dict()
    )
    sub_pred, sub_used = [], []
    for _, row in test.iterrows():
        key = row["_subcategory_key"]
        category = str(row["_category"])
        fallback = float(category_medians.get(category, global_median))
        if pd.isna(key) or key not in sub_medians:
            sub_pred.append(fallback)
            sub_used.append(False)
        else:
            sub_pred.append(float(sub_medians[key]))
            sub_used.append(True)
    preds[MODEL_SUBCATEGORY] = np.asarray(sub_pred, dtype=float)
    preds["subcategory_prediction_used"] = np.asarray(sub_used, dtype=bool)
    return preds


def _safe_mape(actual: np.ndarray, predicted: np.ndarray) -> tuple[float, int]:
    """MAPE over rows with actual >= MAPE_MIN_ACTUAL only. Returns (mape_pct, n_used)."""
    mask = actual >= MAPE_MIN_ACTUAL
    if not mask.any():
        return float("nan"), 0
    ape = np.abs(predicted[mask] - actual[mask]) / actual[mask]
    return float(np.mean(ape) * 100.0), int(mask.sum())


def _fold_metric_rows(
    preds: pd.DataFrame, mode: str, fold_id: int, n_train: int
) -> list[dict[str, Any]]:
    actual = preds["actual"].to_numpy(dtype=float)
    rows = []
    for model in GROUPED_MODEL_NAMES:
        predicted = preds[model].to_numpy(dtype=float)
        metrics = sv.compute_metrics(actual, predicted)
        mape, mape_n = _safe_mape(actual, predicted)
        rows.append({
            "mode": mode,
            "fold_id": fold_id,
            "model_name": model,
            "experimental": model in EXPERIMENTAL_MODELS,
            "n_train": n_train,
            "n_test": metrics["n"],
            "mae": metrics["mae"],
            "rmse": metrics["rmse"],
            "median_absolute_error": metrics["median_absolute_error"],
            "mape_pct_safe": mape,
            "mape_rows_used": mape_n,
            "subcategory_coverage_pct": float(preds["subcategory_prediction_used"].mean() * 100.0),
            "geo_coverage_pct": float((preds["selected_tier"] != "service_category").mean() * 100.0),
        })
    return rows


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build_mode_splits(
    work: pd.DataFrame, config: GroupedValidationConfig
) -> tuple[dict[str, list[tuple[np.ndarray, np.ndarray]]], dict[str, int], list[str]]:
    """Build splits per validation mode, with per-mode drop counts and warnings."""
    splits_by_mode: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    mode_drops: dict[str, int] = {}
    warnings: list[str] = []

    random_splits, random_warnings = sv.make_repeated_splits(
        work, config.n_random_splits, config.test_size, config.seed
    )
    splits_by_mode[MODE_RANDOM] = random_splits
    mode_drops[MODE_RANDOM] = 0
    warnings.extend(random_warnings)

    for mode, candidates in GROUP_COLUMN_CANDIDATES.items():
        column = _first_present(work, candidates)
        effective = "_zip" if mode == MODE_ZIP and "_zip" in work.columns else column
        if effective is None:
            warnings.append(f"{mode}: no group column found ({candidates}); mode skipped.")
            continue
        groups = work[effective]
        mode_drops[mode] = int(groups.isna().sum())
        try:
            splits_by_mode[mode] = grouped_kfold_indices(groups, config.n_folds, config.seed)
        except ValueError as exc:
            warnings.append(f"{mode}: {exc} Mode skipped.")

    date_col = _first_present(work, DATE_COLUMN_CANDIDATES)
    if date_col is None:
        warnings.append(f"{MODE_TIME}: no date column found ({DATE_COLUMN_CANDIDATES}); mode skipped.")
    else:
        dates = pd.to_datetime(work[date_col], errors="coerce")
        mode_drops[MODE_TIME] = int(dates.isna().sum())
        try:
            splits_by_mode[MODE_TIME] = [time_held_out_split(work[date_col], config.time_train_fraction)]
        except ValueError as exc:
            warnings.append(f"{MODE_TIME}: {exc} Mode skipped.")
    return splits_by_mode, mode_drops, warnings


def run_grouped_validation(df: pd.DataFrame, config: GroupedValidationConfig | None = None) -> GroupedValidationResult:
    """Run all available validation modes and aggregate metrics."""
    config = config or GroupedValidationConfig()
    mapping = sv.infer_column_mapping(df)
    work, drops = prepare_grouped_frame(df, mapping)
    splits_by_mode, mode_drops, warnings = build_mode_splits(work, config)

    per_fold_rows: list[dict[str, Any]] = []
    residual_frames: list[pd.DataFrame] = []
    for mode, splits in splits_by_mode.items():
        for fold_id, (train_idx, test_idx) in enumerate(splits):
            train, test = work.iloc[train_idx], work.iloc[test_idx]
            preds = _predict_fold(train, test, mapping, config)
            preds.insert(0, "fold_id", fold_id)
            preds.insert(0, "mode", mode)
            for model in GROUPED_MODEL_NAMES:
                preds[f"abs_error_{model}"] = np.abs(preds[model].to_numpy() - preds["actual"].to_numpy())
            residual_frames.append(preds)
            per_fold_rows.extend(_fold_metric_rows(preds, mode, fold_id, n_train=len(train)))

    if not residual_frames:
        raise ValueError("No validation mode could be run on this dataset.")
    residuals = pd.concat(residual_frames, ignore_index=True)
    per_fold = pd.DataFrame(per_fold_rows)
    overall = _aggregate_overall(residuals)
    drop_summary = _drop_summary(drops, mode_drops, work)
    by_category_taxonomy = _taxonomy_vs_geography_by_category(residuals)
    undersupported = undersupported_zip_category_cells(work, config.sparse_cell_threshold)

    dataset_summary = {
        "n_rows_used": int(len(work)),
        "n_categories": int(work["_category"].nunique()),
        "n_subcategory_keys": int(work["_subcategory_key"].nunique(dropna=True)),
        "modes_run": sorted(splits_by_mode.keys()),
        "k": config.k,
        "min_support": config.min_support,
        "seed": config.seed,
    }
    return GroupedValidationResult(
        per_fold=per_fold, overall=overall, residuals=residuals, drop_summary=drop_summary,
        by_category_taxonomy=by_category_taxonomy, undersupported_cells=undersupported,
        warnings=warnings, config=config, dataset_summary=dataset_summary,
    )


def _aggregate_overall(residuals: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for mode, segment in residuals.groupby("mode"):
        actual = segment["actual"].to_numpy(dtype=float)
        baseline_abs = segment[f"abs_error_{sv.MODEL_CATEGORY}"].to_numpy()
        for model in GROUPED_MODEL_NAMES:
            predicted = segment[model].to_numpy(dtype=float)
            model_abs = segment[f"abs_error_{model}"].to_numpy()
            improvement = baseline_abs - model_abs
            mape, mape_n = _safe_mape(actual, predicted)
            rows.append({
                "mode": mode,
                "model_name": model,
                "experimental": model in EXPERIMENTAL_MODELS,
                "n_rows": int(len(segment)),
                "mae": float(np.mean(model_abs)),
                "rmse": float(np.sqrt(np.mean((predicted - actual) ** 2))),
                "median_absolute_error": float(np.median(model_abs)),
                "mape_pct_safe": mape,
                "mape_rows_used": mape_n,
                "mae_improvement_vs_category": (
                    float("nan") if model == sv.MODEL_CATEGORY else float(np.mean(improvement))
                ),
                "mae_improvement_pct_vs_category": (
                    float("nan") if model == sv.MODEL_CATEGORY or np.mean(baseline_abs) == 0
                    else float(np.mean(improvement) / np.mean(baseline_abs) * 100.0)
                ),
                "pct_rows_improved_vs_category": (
                    float("nan") if model == sv.MODEL_CATEGORY else float(np.mean(improvement > 0) * 100.0)
                ),
                "subcategory_coverage_pct": float(segment["subcategory_prediction_used"].mean() * 100.0),
                "geo_coverage_pct": float((segment["selected_tier"] != "service_category").mean() * 100.0),
            })
    return pd.DataFrame(rows).sort_values(["mode", "model_name"]).reset_index(drop=True)


def _drop_summary(drops: dict[str, int], mode_drops: dict[str, int], work: pd.DataFrame) -> pd.DataFrame:
    rows = [{"reason": key, "n_rows": value} for key, value in drops.items()]
    rows += [{"reason": f"{mode}: rows with missing group/date field (kept out of that mode's folds)",
              "n_rows": value} for mode, value in mode_drops.items()]
    rows.append({"reason": "rows_used_for_validation", "n_rows": int(len(work))})
    return pd.DataFrame(rows)


def _taxonomy_vs_geography_by_category(residuals: pd.DataFrame) -> pd.DataFrame:
    """Per category (grouped modes only): does subcategory or geography reduce MAE?"""
    grouped = residuals[residuals["mode"] != MODE_RANDOM]
    if grouped.empty:
        grouped = residuals
    rows = []
    for category, segment in grouped.groupby("service_category"):
        base = float(segment[f"abs_error_{sv.MODEL_CATEGORY}"].mean())
        sub = float(segment[f"abs_error_{MODEL_SUBCATEGORY}"].mean())
        geo = float(segment[f"abs_error_{sv.MODEL_GEO}"].mean())
        cred = float(segment[f"abs_error_{sv.MODEL_CREDIBILITY}"].mean())
        rows.append({
            "service_category": category,
            "n_rows": int(len(segment)),
            "category_mae": base,
            "subcategory_mae": sub,
            "geographic_mae": geo,
            "credibility_mae": cred,
            "subcategory_mae_improvement_pct": ((base - sub) / base * 100.0) if base > 0 else float("nan"),
            "geographic_mae_improvement_pct": ((base - geo) / base * 100.0) if base > 0 else float("nan"),
            "credibility_mae_improvement_pct": ((base - cred) / base * 100.0) if base > 0 else float("nan"),
            "subcategory_coverage_pct": float(segment["subcategory_prediction_used"].mean() * 100.0),
        })
    return pd.DataFrame(rows).sort_values("n_rows", ascending=False).reset_index(drop=True)


def undersupported_zip_category_cells(work: pd.DataFrame, threshold: int) -> pd.DataFrame:
    """ZIP x service-category cells below the support threshold (data gaps)."""
    if "_zip" not in work.columns:
        return pd.DataFrame(columns=["zip_code", "service_category", "n", "threshold"])
    cells = (
        work.dropna(subset=["_zip"]).groupby(["_zip", "_category"]).size().reset_index(name="n")
    )
    sparse = cells[cells["n"] < threshold].rename(columns={"_zip": "zip_code", "_category": "service_category"})
    sparse["threshold"] = threshold
    return sparse.sort_values(["n", "zip_code"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Report writers (aggregate-only, demo-safe)
# ---------------------------------------------------------------------------
def write_grouped_validation_csvs(result: GroupedValidationResult, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "per_fold": out / "grouped_validation_per_fold.csv",
        "overall": out / "grouped_validation_overall.csv",
        "by_category_taxonomy": out / "grouped_validation_taxonomy_vs_geography.csv",
        "drop_summary": out / "grouped_validation_drop_summary.csv",
        "undersupported_cells": out / "grouped_validation_undersupported_cells.csv",
    }
    result.per_fold.to_csv(paths["per_fold"], index=False)
    result.overall.to_csv(paths["overall"], index=False)
    result.by_category_taxonomy.to_csv(paths["by_category_taxonomy"], index=False)
    result.drop_summary.to_csv(paths["drop_summary"], index=False)
    result.undersupported_cells.to_csv(paths["undersupported_cells"], index=False)
    return paths


def _md(df: pd.DataFrame, columns: list[str], floatfmt: int = 2, max_rows: int | None = None) -> str:
    view = df[columns] if max_rows is None else df[columns].head(max_rows)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for _, row in view.iterrows():
        cells = []
        for value in (row[c] for c in columns):
            if isinstance(value, (float, np.floating)):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def summarize_optimism_gap(overall: pd.DataFrame) -> pd.DataFrame:
    """Random-split MAE vs grouped-mode MAE per model (positive gap = optimism)."""
    random_mae = overall[overall["mode"] == MODE_RANDOM].set_index("model_name")["mae"]
    rows = []
    for mode in overall["mode"].unique():
        if mode == MODE_RANDOM:
            continue
        segment = overall[overall["mode"] == mode].set_index("model_name")
        for model in GROUPED_MODEL_NAMES:
            if model not in segment.index or model not in random_mae.index:
                continue
            rows.append({
                "mode": mode,
                "model_name": model,
                "random_split_mae": float(random_mae[model]),
                "grouped_mae": float(segment.loc[model, "mae"]),
                "optimism_gap": float(segment.loc[model, "mae"] - random_mae[model]),
            })
    return pd.DataFrame(rows)


def write_grouped_validation_summary(
    result: GroupedValidationResult, output_dir: str | Path, run_command: str = ""
) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    cfg = result.config
    ds = result.dataset_summary
    optimism = summarize_optimism_gap(result.overall)

    overall_cols = ["mode", "model_name", "experimental", "n_rows", "mae", "rmse",
                    "median_absolute_error", "mape_pct_safe", "mape_rows_used",
                    "mae_improvement_pct_vs_category", "pct_rows_improved_vs_category",
                    "subcategory_coverage_pct", "geo_coverage_pct"]
    taxonomy_cols = ["service_category", "n_rows", "category_mae", "subcategory_mae",
                     "geographic_mae", "subcategory_mae_improvement_pct",
                     "geographic_mae_improvement_pct", "subcategory_coverage_pct"]

    grouped_overall = result.overall[result.overall["mode"] != MODE_RANDOM]
    verdict_lines = []
    for mode, segment in grouped_overall.groupby("mode"):
        seg = segment.set_index("model_name")
        base = float(seg.loc[sv.MODEL_CATEGORY, "mae"])
        sub = float(seg.loc[MODEL_SUBCATEGORY, "mae"])
        geo = float(seg.loc[sv.MODEL_GEO, "mae"])
        best = min((sub, "subcategory"), (geo, "geography"), (base, "category baseline"))
        verdict_lines.append(
            f"- **{mode}**: category baseline MAE ${base:,.2f}; subcategory ${sub:,.2f}; "
            f"geographic ${geo:,.2f} — best: {best[1]}."
        )

    content = f"""# Grouped Out-of-Sample Validation — Summary

_Auditable MVP · directional estimates · provisional zones · engineering prior (k={cfg.k}) · nothing here is validated or promoted._

## What this answers

Random 80/20 splits leak property/vendor patterns across train and test, so
they overstate accuracy. This report re-tests the same models under
**property-held-out, vendor-held-out, time-held-out, and ZIP-held-out**
conditions (grouped K-fold; entire entities are excluded from training).
The `credibility_weighted_geographic` model is **experimental**; the
`service_category_median` is the conservative production baseline. No
estimator, resolver, zone mapping, or demo behavior was changed, and no
candidate pricing zone was promoted.

## Dataset

- Rows used: **{ds['n_rows_used']:,}** across **{ds['n_categories']}** categories
  and **{ds['n_subcategory_keys']}** (category, subcategory) keys.
- Modes run: {', '.join(ds['modes_run'])}.
- Config: k={cfg.k}, min_support={cfg.min_support}, folds={cfg.n_folds}, seed={cfg.seed},
  time train fraction={cfg.time_train_fraction:.0%}.

Warnings: {('; '.join(result.warnings) if result.warnings else 'none.')}

## Headline by mode

{chr(10).join(verdict_lines) if verdict_lines else 'No grouped mode could run.'}

## Overall metrics by mode and model

MAE is primary; RMSE secondary; MAPE only where actual >= ${MAPE_MIN_ACTUAL:.0f}
(`mape_rows_used` shows how many rows qualified).

{_md(result.overall, overall_cols)}

## Random-split optimism gap

Positive gap = grouped validation is harder than the random split suggests
(i.e., the random split was optimistic).

{_md(optimism, ['mode', 'model_name', 'random_split_mae', 'grouped_mae', 'optimism_gap']) if not optimism.empty else 'n/a'}

## Taxonomy effect vs geography effect, by category (grouped modes pooled)

{_md(result.by_category_taxonomy, taxonomy_cols)}

## Rows evaluated / dropped

{_md(result.drop_summary, ['reason', 'n_rows'], floatfmt=0)}

## Under-supported ZIP x category cells (n < {cfg.sparse_cell_threshold})

{_md(result.undersupported_cells, ['zip_code', 'service_category', 'n'], floatfmt=0, max_rows=40) if not result.undersupported_cells.empty else 'None.'}

## Guardrails

- Candidate C and all candidate pricing zones remain **experimental / non-canonical**.
- Resolver fallback order, demo selection logic, and provider/listing geography handling are untouched.
- Administrative crosswalk consistency is **not** pricing validation.

---

_Run command:_ `{run_command or 'python scripts/evaluate_grouped_validation.py'}`
"""
    path = out / "grouped_validation_summary.md"
    path.write_text(content)
    return path

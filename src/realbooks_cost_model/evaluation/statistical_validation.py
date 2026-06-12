"""Additive statistical validation framework for the RealBooks cost model.

Question this answers, out-of-sample:

    Given a service category and location, does adding geographic information
    reduce prediction error compared with using only the service-category
    median?

This is an **additive** evaluation layer. It does not import, change, or depend
on the production estimators, the canonical resolver, or the Streamlit app, and
it never mutates inputs. It uses medians (costs are right-skewed) and repeated
out-of-sample splits. Credibility weighting here uses an **engineering prior**
``w = n / (n + k)`` (default ``k = 25``), not a learned actuarial parameter.

Demo-safe framing: results describe an **auditable MVP**; estimates are
**directional**; zones stay **provisional** unless the conservative
validation criteria below are met *and* a human reviews them.

Dependencies: pandas + numpy + stdlib only (kept light so the module is
importable and runnable without the heavier estimator stack).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MODEL_GLOBAL = "global_median"
MODEL_CATEGORY = "service_category_median"
MODEL_GEO = "geographic_fallback_median"
MODEL_CREDIBILITY = "credibility_weighted_geographic"
MODEL_NAMES = (MODEL_GLOBAL, MODEL_CATEGORY, MODEL_GEO, MODEL_CREDIBILITY)

# Logical geography tiers in most-specific -> least-specific order. Each maps to
# the list of acceptable source column names in the cleaned data.
GEO_TIER_COLUMNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("zip", ("zip_code",)),
    ("zone", ("region_zone", "region_zone_id", "zone_id")),
    ("county", ("county", "county_name", "county_fips")),
    ("cbsa", ("cbsa", "cbsa_code")),
    ("state", ("state",)),
)

COST_COLUMN_CANDIDATES = ("observed_cost", "amount", "cost", "transaction_amount")
CATEGORY_COLUMN_CANDIDATES = ("service_category", "item_category", "category")

DEFAULT_K = 25
DEFAULT_SPLITS = 100
DEFAULT_TEST_SIZE = 0.20
DEFAULT_SEED = 42
DEFAULT_MIN_SUPPORT = 5
DEFAULT_BOOTSTRAP = 1000

SUPPORT_BUCKETS = ("0", "1-4", "5-9", "10-24", "25-49", "50+")

# Conservative zone-validation thresholds. Criterion 6 (human review) is never
# satisfied automatically, so the best automated status is
# "meets_statistical_criteria_pending_review" — never "validated".
MIN_EVAL_OBS = 25
MIN_TRAIN_SUPPORT = 25
MIN_MAE_IMPROVEMENT_PCT = 5.0
MIN_PCT_SPLITS_IMPROVED = 70.0

STATUS_PROVISIONAL = "provisional"
STATUS_PENDING_REVIEW = "meets_statistical_criteria_pending_review"
STATUS_NOT_APPLICABLE = "n/a"


# ---------------------------------------------------------------------------
# Configuration / column mapping
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ColumnMapping:
    """Resolved column names for the validation run."""

    cost: str
    category: str
    geo_tiers: dict[str, str]  # logical tier -> actual column
    missing_geo_tiers: tuple[str, ...] = ()

    @property
    def available_tiers(self) -> tuple[str, ...]:
        return tuple(self.geo_tiers.keys())


@dataclass(frozen=True)
class ValidationConfig:
    n_splits: int = DEFAULT_SPLITS
    test_size: float = DEFAULT_TEST_SIZE
    seed: int = DEFAULT_SEED
    k: int = DEFAULT_K
    min_support: int = DEFAULT_MIN_SUPPORT
    n_bootstrap: int = DEFAULT_BOOTSTRAP


@dataclass
class ValidationResult:
    residuals: pd.DataFrame
    per_split: pd.DataFrame
    by_category: pd.DataFrame
    by_geo_tier: pd.DataFrame
    by_support_bucket: pd.DataFrame
    overall: pd.DataFrame
    paired: dict[str, dict[str, float]]
    warnings: list[str] = field(default_factory=list)
    config: ValidationConfig = field(default_factory=ValidationConfig)
    mapping: ColumnMapping | None = None
    dataset_summary: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Loading & column inference
# ---------------------------------------------------------------------------
def normalize_zip(value: Any) -> str | None:
    """Normalize a ZIP to a 5-char string, preserving leading zeros.

    Uses the repo's canonical normalizer when importable; otherwise a light
    local fallback. Never raises — returns None for unusable values.
    """
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    try:  # prefer the canonical repo utility when available
        from realbooks_cost_model.geo.zipcodes import normalize_zip_code

        return normalize_zip_code(value)
    except Exception:
        text = str(value).strip()
        if text.endswith(".0"):
            text = text[:-2]
        digits = "".join(ch for ch in text if ch.isdigit())
        if not digits:
            return None
        return digits[:5].zfill(5) if len(digits) <= 5 else digits[:5]


def load_validation_transactions(path: str | Path) -> pd.DataFrame:
    """Load the cleaned transaction CSV, preserving ZIP codes as strings.

    Raises FileNotFoundError with a clear, demo-safe message if the cleaned
    file is missing. Does not accept or require raw private workbooks.
    """
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Cleaned transaction file not found: {csv_path}. This validation runs "
            "only on cleaned data (e.g. data/processed/"
            "k5_2023_historical_transactions_cleaned.csv). Generate it with "
            "`python scripts/prepare_k5_historical_transactions.py` first. Raw "
            "private workbooks are not accepted."
        )
    return pd.read_csv(csv_path, dtype={"zip_code": "string"})


def _first_present(df: pd.DataFrame, candidates: Iterable[str]) -> str | None:
    for name in candidates:
        if name in df.columns:
            return name
    return None


def infer_column_mapping(df: pd.DataFrame) -> ColumnMapping:
    """Robustly map logical fields (cost, category, geography) to real columns."""
    cost = _first_present(df, COST_COLUMN_CANDIDATES)
    if cost is None:
        raise ValueError(
            f"No observed-cost column found. Looked for {list(COST_COLUMN_CANDIDATES)}."
        )
    category = _first_present(df, CATEGORY_COLUMN_CANDIDATES)
    if category is None:
        raise ValueError(
            f"No service-category column found. Looked for {list(CATEGORY_COLUMN_CANDIDATES)}."
        )

    geo_tiers: dict[str, str] = {}
    missing: list[str] = []
    for tier, candidates in GEO_TIER_COLUMNS:
        column = _first_present(df, candidates)
        if column is not None:
            geo_tiers[tier] = column
        else:
            missing.append(tier)
    return ColumnMapping(cost=cost, category=category, geo_tiers=geo_tiers, missing_geo_tiers=tuple(missing))


def prepare_frame(df: pd.DataFrame, mapping: ColumnMapping) -> pd.DataFrame:
    """Return a clean working frame: numeric nonnegative cost, normalized ZIP."""
    work = df.copy()
    work["_cost"] = pd.to_numeric(work[mapping.cost], errors="coerce")
    work["_category"] = work[mapping.category].astype("string").str.strip().str.lower()
    work = work[work["_cost"].notna() & (work["_cost"] >= 0) & work["_category"].notna()].copy()
    if "zip" in mapping.geo_tiers:
        work["_zip"] = work[mapping.geo_tiers["zip"]].map(normalize_zip)
    work = work.reset_index(drop=True)
    work["_row_index"] = np.arange(len(work))
    return work


def _tier_value_column(tier: str, mapping: ColumnMapping) -> str:
    return "_zip" if tier == "zip" else mapping.geo_tiers[tier]


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------
def make_repeated_splits(
    df: pd.DataFrame,
    n_splits: int,
    test_size: float,
    seed: int,
    stratify_column: str = "_category",
) -> tuple[list[tuple[np.ndarray, np.ndarray]], list[str]]:
    """Build repeated stratified train/test index splits.

    Stratifies by ``stratify_column`` when feasible. Small classes (where the
    test fraction rounds to zero) stay entirely in train; a warning is recorded.
    Falls back to a plain random split if stratification is not feasible.
    """
    warnings: list[str] = []
    rng = np.random.RandomState(seed)
    n = len(df)
    if n < 4:
        raise ValueError("Need at least 4 rows to run out-of-sample validation.")

    stratify = stratify_column in df.columns
    groups: dict[Any, np.ndarray] = {}
    if stratify:
        for value, idx in df.groupby(stratify_column).groups.items():
            groups[value] = np.asarray(idx)
        untestable = [v for v, idx in groups.items() if int(round(len(idx) * test_size)) == 0]
        if untestable:
            warnings.append(
                f"{len(untestable)} small service categories never appear in the test "
                "set (test fraction rounds to zero); they are kept in train only."
            )
        if all(int(round(len(idx) * test_size)) == 0 for idx in groups.values()):
            stratify = False
            warnings.append("Stratification not feasible (all classes too small); using random splits.")

    splits: list[tuple[np.ndarray, np.ndarray]] = []
    for _ in range(n_splits):
        if stratify:
            test_idx: list[int] = []
            train_idx: list[int] = []
            for idx in groups.values():
                shuffled = idx.copy()
                rng.shuffle(shuffled)
                n_test = int(round(len(shuffled) * test_size))
                test_idx.extend(shuffled[:n_test].tolist())
                train_idx.extend(shuffled[n_test:].tolist())
            test_arr = np.array(sorted(test_idx), dtype=int)
            train_arr = np.array(sorted(train_idx), dtype=int)
        else:
            perm = rng.permutation(n)
            n_test = max(1, int(round(n * test_size)))
            test_arr = np.sort(perm[:n_test])
            train_arr = np.sort(perm[n_test:])
        if len(train_arr) == 0 or len(test_arr) == 0:
            continue
        splits.append((train_arr, test_arr))
    if not splits:
        raise ValueError("Could not construct any non-empty train/test splits.")
    return splits, warnings


# ---------------------------------------------------------------------------
# Fitting (train-only) and prediction
# ---------------------------------------------------------------------------
def fit_global_median(train: pd.DataFrame) -> float:
    return float(train["_cost"].median())


def fit_service_category_medians(train: pd.DataFrame) -> dict[str, float]:
    return train.groupby("_category")["_cost"].median().to_dict()


def fit_geographic_medians(
    train: pd.DataFrame, mapping: ColumnMapping
) -> dict[str, dict[tuple[str, str], tuple[float, int]]]:
    """Per-tier {(category, geo_value): (median, count)} computed on train only."""
    stats: dict[str, dict[tuple[str, str], tuple[float, int]]] = {}
    for tier in mapping.available_tiers:
        column = _tier_value_column(tier, mapping)
        grouped = train.dropna(subset=[column]).groupby(["_category", column])["_cost"].agg(["median", "size"])
        cell: dict[tuple[str, str], tuple[float, int]] = {}
        for (category, value), row in grouped.iterrows():
            cell[(str(category), str(value))] = (float(row["median"]), int(row["size"]))
        stats[tier] = cell
    return stats


def select_geo_tier(
    row: pd.Series,
    mapping: ColumnMapping,
    geo_stats: dict[str, dict[tuple[str, str], tuple[float, int]]],
    min_support: int,
) -> tuple[str, float | None, int]:
    """Pick the most specific tier whose (category, geo) cell has >= min_support.

    Returns (selected_tier, local_median, support_count). ``selected_tier`` is
    ``service_category`` when no geography cell qualifies.
    """
    category = str(row["_category"])
    for tier in mapping.available_tiers:
        column = _tier_value_column(tier, mapping)
        value = row.get(column)
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            continue
        cell = geo_stats.get(tier, {}).get((category, str(value)))
        if cell is not None and cell[1] >= min_support:
            return f"service_category_{tier}", cell[0], cell[1]
    return "service_category", None, 0


def predict_models_for_test(
    test: pd.DataFrame,
    mapping: ColumnMapping,
    global_median: float,
    category_medians: dict[str, float],
    geo_stats: dict[str, dict[tuple[str, str], tuple[float, int]]],
    k: int,
    min_support: int,
) -> pd.DataFrame:
    """Produce per-row predictions for all four models on a test fold."""
    records: list[dict[str, Any]] = []
    for _, row in test.iterrows():
        category = str(row["_category"])
        actual = float(row["_cost"])
        cat_median = float(category_medians.get(category, global_median))
        selected_tier, local_median, support = select_geo_tier(row, mapping, geo_stats, min_support)

        if local_median is None:
            geo_pred = cat_median
            weight = 0.0
            credibility_pred = cat_median
        else:
            geo_pred = float(local_median)
            weight = support / (support + k) if (support + k) > 0 else 0.0
            credibility_pred = weight * local_median + (1.0 - weight) * cat_median

        records.append(
            {
                "row_index": int(row["_row_index"]),
                "service_category": category,
                "zip_code": (row["_zip"] if "_zip" in test.columns else None),
                "selected_tier": selected_tier,
                "support_count": int(support),
                "credibility_weight": round(float(weight), 6),
                "local_median": (None if local_median is None else float(local_median)),
                "baseline_median": cat_median,
                "actual": actual,
                MODEL_GLOBAL: float(global_median),
                MODEL_CATEGORY: cat_median,
                MODEL_GEO: geo_pred,
                MODEL_CREDIBILITY: credibility_pred,
            }
        )
    return pd.DataFrame.from_records(records)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def compute_metrics(actual: Sequence[float], predicted: Sequence[float]) -> dict[str, float]:
    """Primary MAE plus median AE, RMSE, log MAE, bias, within-tolerance rates."""
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    if a.size == 0:
        return {key: float("nan") for key in (
            "n", "mae", "median_absolute_error", "rmse", "log_mae", "bias",
            "pct_within_100", "pct_within_250", "pct_within_25pct")}
    abs_err = np.abs(p - a)
    log_err = np.abs(np.log1p(np.clip(a, 0, None)) - np.log1p(np.clip(p, 0, None)))
    positive = a > 0
    if positive.any():
        within_pct = (abs_err[positive] / a[positive]) <= 0.25
        pct_within_25 = float(np.mean(within_pct) * 100.0)
    else:
        pct_within_25 = float("nan")
    return {
        "n": int(a.size),
        "mae": float(np.mean(abs_err)),
        "median_absolute_error": float(np.median(abs_err)),
        "rmse": float(np.sqrt(np.mean((p - a) ** 2))),
        "log_mae": float(np.mean(log_err)),
        "bias": float(np.mean(p - a)),
        "pct_within_100": float(np.mean(abs_err <= 100) * 100.0),
        "pct_within_250": float(np.mean(abs_err <= 250) * 100.0),
        "pct_within_25pct": pct_within_25,
    }


def compute_paired_improvement(baseline_errors: Sequence[float], model_errors: Sequence[float]) -> dict[str, float]:
    """Paired error improvement vs the service-category baseline (same rows)."""
    base = np.asarray(baseline_errors, dtype=float)
    model = np.asarray(model_errors, dtype=float)
    if base.size == 0:
        return {"mean_improvement": float("nan"), "median_improvement": float("nan"), "pct_rows_improved": float("nan")}
    improvement = base - model  # positive => model beats baseline
    return {
        "mean_improvement": float(np.mean(improvement)),
        "median_improvement": float(np.median(improvement)),
        "pct_rows_improved": float(np.mean(improvement > 0) * 100.0),
    }


def bootstrap_mean_improvement(
    improvements: Sequence[float], n_bootstrap: int = DEFAULT_BOOTSTRAP, seed: int = DEFAULT_SEED
) -> tuple[float, float]:
    """Bootstrap 95% CI for the mean paired improvement. (low, high)."""
    values = np.asarray(improvements, dtype=float)
    values = values[np.isfinite(values)]
    if values.size < 2:
        return (float("nan"), float("nan"))
    rng = np.random.RandomState(seed)
    n = values.size
    idx = rng.randint(0, n, size=(n_bootstrap, n))
    means = values[idx].mean(axis=1)
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def support_bucket(n: int) -> str:
    if n <= 0:
        return "0"
    if n < 5:
        return "1-4"
    if n < 10:
        return "5-9"
    if n < 25:
        return "10-24"
    if n < 50:
        return "25-49"
    return "50+"


def run_validation(df: pd.DataFrame, mapping: ColumnMapping, config: ValidationConfig) -> ValidationResult:
    """Run repeated out-of-sample validation and aggregate all outputs."""
    work = prepare_frame(df, mapping)
    splits, split_warnings = make_repeated_splits(work, config.n_splits, config.test_size, config.seed)
    warnings = list(split_warnings)

    residual_frames: list[pd.DataFrame] = []
    per_split_rows: list[dict[str, Any]] = []

    for split_id, (train_idx, test_idx) in enumerate(splits):
        train = work.iloc[train_idx]
        test = work.iloc[test_idx]
        global_median = fit_global_median(train)
        category_medians = fit_service_category_medians(train)
        geo_stats = fit_geographic_medians(train, mapping)

        preds = predict_models_for_test(test, mapping, global_median, category_medians, geo_stats, config.k, config.min_support)
        preds.insert(0, "split_id", split_id)

        actual = preds["actual"].to_numpy()
        abs_errors = {m: np.abs(preds[m].to_numpy() - actual) for m in MODEL_NAMES}
        for m in MODEL_NAMES:
            preds[f"abs_error_{m}"] = abs_errors[m]
        baseline_abs = abs_errors[MODEL_CATEGORY]
        preds["improvement_geographic_vs_category"] = baseline_abs - abs_errors[MODEL_GEO]
        preds["improvement_credibility_vs_category"] = baseline_abs - abs_errors[MODEL_CREDIBILITY]
        residual_frames.append(preds)

        for model in MODEL_NAMES:
            metrics = compute_metrics(actual, preds[model].to_numpy())
            row = {"split_id": split_id, "model_name": model, "n_test": metrics["n"], **{
                key: metrics[key] for key in ("mae", "median_absolute_error", "rmse", "log_mae", "bias",
                                              "pct_within_100", "pct_within_250", "pct_within_25pct")}}
            if model == MODEL_CATEGORY:
                row.update({"pct_improved_vs_category_baseline": float("nan"),
                            "mean_improvement_vs_category_baseline": 0.0,
                            "median_improvement_vs_category_baseline": 0.0,
                            "bootstrap_ci_low": float("nan"), "bootstrap_ci_high": float("nan")})
            else:
                improvement = baseline_abs - abs_errors[model]
                paired = compute_paired_improvement(baseline_abs, abs_errors[model])
                low, high = bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed + split_id)
                row.update({"pct_improved_vs_category_baseline": paired["pct_rows_improved"],
                            "mean_improvement_vs_category_baseline": paired["mean_improvement"],
                            "median_improvement_vs_category_baseline": paired["median_improvement"],
                            "bootstrap_ci_low": low, "bootstrap_ci_high": high})
            per_split_rows.append(row)

    residuals = pd.concat(residual_frames, ignore_index=True)
    residuals["support_bucket"] = residuals["support_count"].map(support_bucket)
    per_split = pd.DataFrame(per_split_rows)

    overall = _aggregate_overall(residuals, config)
    paired = _overall_paired(residuals, config)
    by_category = _aggregate_segments(residuals, "service_category", config)
    by_geo_tier = _aggregate_segments(residuals, "selected_tier", config)
    by_support_bucket = _aggregate_segments(residuals, "support_bucket", config, ordered=SUPPORT_BUCKETS)

    dataset_summary = _dataset_summary(work, mapping, splits)
    return ValidationResult(
        residuals=residuals, per_split=per_split, by_category=by_category, by_geo_tier=by_geo_tier,
        by_support_bucket=by_support_bucket, overall=overall, paired=paired, warnings=warnings,
        config=config, mapping=mapping, dataset_summary=dataset_summary,
    )


def _model_mae(residuals: pd.DataFrame, model: str) -> float:
    return float(residuals[f"abs_error_{model}"].mean())


def _aggregate_overall(residuals: pd.DataFrame, config: ValidationConfig) -> pd.DataFrame:
    rows = []
    baseline_abs = residuals[f"abs_error_{MODEL_CATEGORY}"].to_numpy()
    for model in MODEL_NAMES:
        model_abs = residuals[f"abs_error_{model}"].to_numpy()
        improvement = baseline_abs - model_abs
        rows.append({
            "model_name": model,
            "n_rows": int(len(residuals)),
            "mae": float(np.mean(model_abs)),
            "median_absolute_error": float(np.median(model_abs)),
            "rmse": float(np.sqrt(np.mean((residuals[model] - residuals["actual"]) ** 2))),
            "mae_improvement_vs_category": (float("nan") if model == MODEL_CATEGORY else float(np.mean(improvement))),
            "pct_rows_improved_vs_category": (float("nan") if model == MODEL_CATEGORY else float(np.mean(improvement > 0) * 100.0)),
            "avg_support_count": float(residuals["support_count"].mean()),
            "avg_credibility_weight": float(residuals["credibility_weight"].mean()),
        })
    return pd.DataFrame(rows)


def _overall_paired(residuals: pd.DataFrame, config: ValidationConfig) -> dict[str, dict[str, float]]:
    baseline_abs = residuals[f"abs_error_{MODEL_CATEGORY}"].to_numpy()
    out: dict[str, dict[str, float]] = {}
    for model in (MODEL_GLOBAL, MODEL_GEO, MODEL_CREDIBILITY):
        model_abs = residuals[f"abs_error_{model}"].to_numpy()
        improvement = baseline_abs - model_abs
        paired = compute_paired_improvement(baseline_abs, model_abs)
        low, high = bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
        out[model] = {**paired, "bootstrap_ci_low": low, "bootstrap_ci_high": high,
                      "baseline_mae": float(np.mean(baseline_abs)), "model_mae": float(np.mean(model_abs))}
    return out


def _pct_splits_improved(segment: pd.DataFrame, model: str) -> float:
    """Percent of splits (where the segment appears) in which model MAE < baseline MAE."""
    improved = 0
    total = 0
    for _, grp in segment.groupby("split_id"):
        total += 1
        if grp[f"abs_error_{model}"].mean() < grp[f"abs_error_{MODEL_CATEGORY}"].mean():
            improved += 1
    return (improved / total * 100.0) if total else float("nan")


def classify_validation_status(
    eval_obs: int,
    avg_support: float,
    mae_improvement_pct: float,
    pct_splits_improved: float,
    bootstrap_ci_low: float,
) -> str:
    """Conservative rule. Never returns 'validated' — human review is required.

    All statistical criteria (1-5) must hold to reach 'pending review';
    otherwise the status is 'provisional'. Criterion 6 (human review) is
    intentionally outside automation.
    """
    if eval_obs < MIN_EVAL_OBS:
        return STATUS_PROVISIONAL
    if not np.isfinite(avg_support) or avg_support < MIN_TRAIN_SUPPORT:
        return STATUS_PROVISIONAL
    if not np.isfinite(mae_improvement_pct) or mae_improvement_pct < MIN_MAE_IMPROVEMENT_PCT:
        return STATUS_PROVISIONAL
    if not np.isfinite(pct_splits_improved) or pct_splits_improved < MIN_PCT_SPLITS_IMPROVED:
        return STATUS_PROVISIONAL
    if not np.isfinite(bootstrap_ci_low) or bootstrap_ci_low <= 0:
        return STATUS_PROVISIONAL
    return STATUS_PENDING_REVIEW


def _aggregate_segments(
    residuals: pd.DataFrame, segment_col: str, config: ValidationConfig, ordered: tuple[str, ...] | None = None
) -> pd.DataFrame:
    rows = []
    baseline_col = f"abs_error_{MODEL_CATEGORY}"
    for segment_value, segment in residuals.groupby(segment_col):
        baseline_mae = float(segment[baseline_col].mean())
        for model in MODEL_NAMES:
            model_mae = float(segment[f"abs_error_{model}"].mean())
            improvement = segment[baseline_col].to_numpy() - segment[f"abs_error_{model}"].to_numpy()
            mae_improvement_pct = ((baseline_mae - model_mae) / baseline_mae * 100.0) if baseline_mae > 0 else float("nan")
            if model in (MODEL_GEO, MODEL_CREDIBILITY):
                low, _high = bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
                status = classify_validation_status(
                    eval_obs=int(len(segment)),
                    avg_support=float(segment["support_count"].mean()),
                    mae_improvement_pct=mae_improvement_pct,
                    pct_splits_improved=_pct_splits_improved(segment, model),
                    bootstrap_ci_low=low,
                )
            else:
                status = STATUS_NOT_APPLICABLE
            rows.append({
                segment_col: segment_value,
                "model_name": model,
                "n_rows": int(len(segment)),
                "mae": model_mae,
                "median_absolute_error": float(segment[f"abs_error_{model}"].median()),
                "mae_improvement_vs_category": (float("nan") if model == MODEL_CATEGORY else float(np.mean(improvement))),
                "mae_improvement_pct_vs_category": (float("nan") if model == MODEL_CATEGORY else mae_improvement_pct),
                "pct_rows_improved": (float("nan") if model == MODEL_CATEGORY else float(np.mean(improvement > 0) * 100.0)),
                "avg_support_count": float(segment["support_count"].mean()),
                "avg_credibility_weight": float(segment["credibility_weight"].mean()),
                "validation_status": status,
            })
    out = pd.DataFrame(rows)
    if ordered is not None and not out.empty:
        out[segment_col] = pd.Categorical(out[segment_col], categories=list(ordered), ordered=True)
        out = out.sort_values([segment_col, "model_name"]).reset_index(drop=True)
    else:
        out = out.sort_values([segment_col, "model_name"]).reset_index(drop=True)
    return out


def _dataset_summary(work: pd.DataFrame, mapping: ColumnMapping, splits: list) -> dict[str, Any]:
    return {
        "n_rows": int(len(work)),
        "n_categories": int(work["_category"].nunique()),
        "cost_column": mapping.cost,
        "category_column": mapping.category,
        "available_geo_tiers": list(mapping.available_tiers),
        "missing_geo_tiers": list(mapping.missing_geo_tiers),
        "n_splits": len(splits),
        "cost_median": float(work["_cost"].median()),
        "cost_mean": float(work["_cost"].mean()),
        "cost_max": float(work["_cost"].max()),
    }


# ---------------------------------------------------------------------------
# Report writers
# ---------------------------------------------------------------------------
RESIDUAL_OUTPUT_COLUMNS = [
    "split_id", "row_index", "service_category", "zip_code", "selected_tier",
    "support_count", "credibility_weight", "actual",
    "prediction_global_median", "prediction_service_category_median",
    "prediction_geographic_fallback", "prediction_credibility_weighted",
    "abs_error_global_median", "abs_error_service_category_median",
    "abs_error_geographic_fallback", "abs_error_credibility_weighted",
    "improvement_geographic_vs_category", "improvement_credibility_vs_category",
]


def build_residual_output(residuals: pd.DataFrame) -> pd.DataFrame:
    """Privacy-safe residual export: only the specified, non-private columns."""
    out = residuals.rename(columns={
        f"{MODEL_GLOBAL}": "prediction_global_median",
        f"{MODEL_CATEGORY}": "prediction_service_category_median",
        f"{MODEL_GEO}": "prediction_geographic_fallback",
        f"{MODEL_CREDIBILITY}": "prediction_credibility_weighted",
        f"abs_error_{MODEL_GLOBAL}": "abs_error_global_median",
        f"abs_error_{MODEL_CATEGORY}": "abs_error_service_category_median",
        f"abs_error_{MODEL_GEO}": "abs_error_geographic_fallback",
        f"abs_error_{MODEL_CREDIBILITY}": "abs_error_credibility_weighted",
    })
    for column in RESIDUAL_OUTPUT_COLUMNS:
        if column not in out.columns:
            out[column] = None
    return out[RESIDUAL_OUTPUT_COLUMNS]


def write_csv_outputs(result: ValidationResult, output_dir: str | Path) -> dict[str, Path]:
    """Write the five CSV reports. Returns {name: path}."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "metrics": out / "statistical_validation_metrics.csv",
        "by_category": out / "statistical_validation_by_category.csv",
        "by_geo_tier": out / "statistical_validation_by_geo_tier.csv",
        "by_support_bucket": out / "statistical_validation_by_support_bucket.csv",
        "residuals": out / "statistical_validation_residuals.csv",
    }
    result.per_split.to_csv(paths["metrics"], index=False)
    result.by_category.to_csv(paths["by_category"], index=False)
    result.by_geo_tier.to_csv(paths["by_geo_tier"], index=False)
    result.by_support_bucket.to_csv(paths["by_support_bucket"], index=False)
    build_residual_output(result.residuals).to_csv(paths["residuals"], index=False)
    return paths


def choose_conclusion(result: ValidationResult) -> tuple[str, str]:
    """Pick the conservative headline conclusion (Case A/B/C) + wording."""
    cred = result.paired.get(MODEL_CREDIBILITY, {})
    geo = result.paired.get(MODEL_GEO, {})
    improved = bool(cred.get("mean_improvement", 0) > 0 and cred.get("bootstrap_ci_low", -1) > 0)
    geo_improved = bool(geo.get("mean_improvement", 0) > 0 and geo.get("bootstrap_ci_low", -1) > 0)
    supported_segments = []
    for frame in (result.by_category, result.by_geo_tier):
        if not frame.empty:
            supported_segments += frame[frame["validation_status"] == STATUS_PENDING_REVIEW].to_dict("records")
    any_supported = len(supported_segments) > 0

    if (improved or geo_improved) and any_supported:
        return ("A", "The credibility-weighted geographic estimator improves out-of-sample MAE versus the "
                "service-category baseline. Some geography tiers meet the statistical criteria, but zones "
                "remain provisional pending more support and human review.")
    if not improved and not geo_improved and not any_supported:
        return ("B", "The service-category baseline remains the strongest conservative method out-of-sample. "
                "The geographic fallback architecture is still useful because it records support and falls "
                "back safely, but the current K5 data does not statistically justify promoting any zone.")
    return ("C", "Results are mixed by category. Geography may help selected categories but should not be "
            "used as a blanket pricing adjustment; affected zones remain provisional.")


def _md_table(df: pd.DataFrame, columns: list[str], floatfmt: int = 2, max_rows: int | None = None) -> str:
    view = df[columns].copy()
    if max_rows is not None:
        view = view.head(max_rows)
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, sep]
    for _, row in view.iterrows():
        cells = []
        for col in columns:
            value = row[col]
            if isinstance(value, float):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_summary_markdown(result: ValidationResult, output_dir: str | Path, run_command: str = "") -> Path:
    """Write the professional, demo-safe Markdown validation summary."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "statistical_validation_summary.md"
    cfg = result.config
    ds = result.dataset_summary
    case, conclusion = choose_conclusion(result)

    overall_cols = ["model_name", "mae", "median_absolute_error", "rmse",
                    "mae_improvement_vs_category", "pct_rows_improved_vs_category"]
    cat_cols = ["service_category", "model_name", "n_rows", "mae",
                "mae_improvement_pct_vs_category", "pct_rows_improved", "avg_support_count",
                "avg_credibility_weight", "validation_status"]
    tier_cols = ["selected_tier", "model_name", "n_rows", "mae",
                 "mae_improvement_pct_vs_category", "pct_rows_improved", "avg_support_count", "validation_status"]
    bucket_cols = ["support_bucket", "model_name", "n_rows", "mae",
                   "mae_improvement_pct_vs_category", "pct_rows_improved", "validation_status"]

    # focus category/tier tables on the geographic + credibility models for readability
    cat_focus = result.by_category[result.by_category["model_name"].isin([MODEL_GEO, MODEL_CREDIBILITY])]
    tier_focus = result.by_geo_tier[result.by_geo_tier["model_name"].isin([MODEL_GEO, MODEL_CREDIBILITY])]

    def paired_line(model: str, label: str) -> str:
        p = result.paired.get(model, {})
        low = p.get("bootstrap_ci_low", float("nan"))
        high = p.get("bootstrap_ci_high", float("nan"))
        ci = f"[{low:,.2f}, {high:,.2f}]"
        if np.isfinite(low) and low > 0:
            verdict = "improvement supported (95% CI above zero)"
        elif np.isfinite(high) and high < 0:
            verdict = "no improvement — baseline at least as strong (95% CI below zero)"
        else:
            verdict = "inconclusive (95% CI includes zero)"
        return (f"- **{label}**: mean per-row MAE improvement vs baseline "
                f"${p.get('mean_improvement', float('nan')):,.2f} (median ${p.get('median_improvement', float('nan')):,.2f}); "
                f"{p.get('pct_rows_improved', float('nan')):.1f}% of rows improved; bootstrap 95% CI {ci} — {verdict}.")

    supported = []
    for frame, key in ((result.by_category, "service_category"), (result.by_geo_tier, "selected_tier")):
        if not frame.empty:
            for rec in frame[frame["validation_status"] == STATUS_PENDING_REVIEW].to_dict("records"):
                supported.append(f"{key}={rec[key]} / {rec['model_name']}")
    supported_text = "; ".join(supported) if supported else "None — no segment met all statistical criteria."

    content = f"""# Statistical Validation of Geographic Pricing — Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k={cfg.k})._

## Executive summary

**Conclusion (Case {case}): {conclusion}**

This report measures, out-of-sample, whether adding geographic information
reduces rehab-cost prediction error versus a conservative **service-category
median baseline**, using {ds['n_splits']} repeated {int((1-cfg.test_size)*100)}/{int(cfg.test_size*100)}
train/test splits on cleaned K5 transactions. The primary metric is **MAE**
(costs are right-skewed, so medians are used for all baselines). All language is
demo-safe: no zone is described as *validated*; the strongest automated status a
segment can earn is *{STATUS_PENDING_REVIEW}*.

Segments meeting all statistical criteria (still pending human review): {supported_text}

## Dataset summary

- Rows used (cleaned, nonnegative cost): **{ds['n_rows']:,}**, across **{ds['n_categories']}** service categories.
- Cost column: `{ds['cost_column']}`; category column: `{ds['category_column']}`.
- Cost median ${ds['cost_median']:,.2f}, mean ${ds['cost_mean']:,.2f}, max ${ds['cost_max']:,.2f} (right-skewed).
- Geography tiers available: {', '.join(ds['available_geo_tiers']) or 'none'}.
- Geography tiers absent (skipped, documented): {', '.join(ds['missing_geo_tiers']) or 'none'}.
- No private raw transaction fields (notes, vendor, addresses, invoice text) are used or exported.

## Validation design

Repeated out-of-sample validation: **{ds['n_splits']} splits**, test size
**{cfg.test_size:.0%}**, seed **{cfg.seed}**, stratified by service category when
feasible. Baselines are fit on the **training fold only**; predictions are scored
on the held-out test fold. A single split is never treated as evidence, and
in-sample performance is never treated as validation.

Warnings: {('; '.join(result.warnings) if result.warnings else 'none.')}

## Model definitions

- **{MODEL_GLOBAL}** — predict the training global median cost.
- **{MODEL_CATEGORY}** — predict the training median for the row's service category (global fallback for unseen categories). This is the conservative baseline everything is compared against.
- **{MODEL_GEO}** — grouped medians with fallback (service-category + ZIP -> zone -> county -> CBSA -> state -> category -> global), using the most specific tier with at least `min_support`={cfg.min_support} training rows.
- **{MODEL_CREDIBILITY}** — same fallback, but blends the local geography median with the category baseline using the engineering prior `w = n / (n + {cfg.k})`: `prediction = w*local_median + (1-w)*category_median`.

## Metric definitions

MAE (primary), median absolute error (robust to skew), RMSE (secondary; large
jobs dominate), log MAE (`|log1p(actual) - log1p(pred)|`, multiplicative error),
bias (`mean(pred-actual)`), and percent of predictions within $100 / $250 / 25%
of actual. Paired improvement compares each model's per-row absolute error to the
service-category baseline on the **same** held-out rows.

## Overall results (pooled across splits)

{_md_table(result.overall, overall_cols)}

## Paired comparison vs service-category baseline

{paired_line(MODEL_CREDIBILITY, 'Credibility-weighted geographic')}
{paired_line(MODEL_GEO, 'Geographic fallback')}
{paired_line(MODEL_GLOBAL, 'Global median')}

A positive mean improvement means the model beat the baseline on average; the
bootstrap 95% CI must sit **above zero** to call the improvement supported. If it
includes zero, evidence of improvement is **inconclusive**.

## Category-level results (geographic + credibility models)

{_md_table(cat_focus, cat_cols, max_rows=40)}

## Fallback-tier results

{_md_table(tier_focus, tier_cols)}

## Support-count analysis

{_md_table(result.by_support_bucket[result.by_support_bucket['model_name'].isin([MODEL_GEO, MODEL_CREDIBILITY])], bucket_cols)}

## Zone / provisional validation status

A geography segment is only marked **{STATUS_PENDING_REVIEW}** when it has ≥{MIN_EVAL_OBS}
held-out observations, average training support ≥{MIN_TRAIN_SUPPORT}, ≥{MIN_MAE_IMPROVEMENT_PCT:.0f}%
MAE improvement vs baseline, improvement in ≥{MIN_PCT_SPLITS_IMPROVED:.0f}% of splits where it
appears, and a bootstrap 95% CI above zero. Even then it is **not validated** —
human review (criterion 6) is required. Everything else is **provisional**.

Segments meeting the statistical criteria: {supported_text}

## Limitations

- Single market (Sarasota County, FL) and a single year (K5 2023); not nationally generalizable.
- Sparse ZIP×category cells limit geographic confidence; medians are stable but thin.
- Credibility `k={cfg.k}` is an **engineering prior**, not a learned actuarial parameter.
- This is an out-of-sample *prediction-error* check, not a causal cost-driver analysis, and not a production pricing engine.
- No zone is validated by this report; statuses are statistical screening pending human review.

## Recommended next steps

1. Treat the service-category baseline as the primary conservative method unless a segment clearly and repeatedly beats it.
2. Keep all Sarasota zones **provisional**; promote none without human review of the segments flagged above.
3. Re-run as more K5 (and future RealBooks) transactions arrive to see whether geographic lift stabilizes.
4. Consider empirical residual / conformal uncertainty bands once a baseline is settled.

---

_Run command:_ `{run_command or 'python scripts/validate_statistical_performance.py'}`
"""
    path.write_text(content)
    return path


def run_and_write(path: str | Path, config: ValidationConfig, output_dir: str | Path, run_command: str = "") -> dict[str, Path]:
    """End-to-end: load -> infer -> validate -> write all six reports."""
    df = load_validation_transactions(path)
    mapping = infer_column_mapping(df)
    result = run_validation(df, mapping, config)
    paths = write_csv_outputs(result, output_dir)
    paths["summary"] = write_summary_markdown(result, output_dir, run_command=run_command)
    return paths

"""Experimental cluster-built candidate pricing zones.

This module is additive and opt-in. It constructs non-canonical candidate zones
from cleaned transaction data so they can be evaluated against the existing
service-category median baseline. It does not import or change the resolver, the
app, or the static ZIP-zone vocabularies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.preprocessing import StandardScaler

from realbooks_cost_model.evaluation import scope_residualization
from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


DEFAULT_CLUSTER_CATEGORIES = (
    "repairs_maintenance",
    "landscaping",
    "utilities",
    "contractor_labor",
)
# Single source of truth: the canonical shared residualizer.
DEFAULT_SCOPE_PROXY_COLUMNS = scope_residualization.NUMERIC_SCOPE_PROXY_COLUMNS
PRIVATE_FIELD_BLOCKLIST = scope_residualization.PRIVATE_FIELD_BLOCKLIST
EXPERIMENTAL_ZONE_STATUS = "experimental"
EXPERIMENTAL_VALIDATION_STATUS = "not_validated"
DESCRIPTIVE_ONLY_STATUS = "descriptive_only"


@dataclass(frozen=True)
class ConstructedCandidateZones:
    """Train-fold candidate zone mapping plus governance metadata."""

    mapping: pd.DataFrame
    support: pd.DataFrame
    out_of_scope_categories: tuple[str, ...]
    scope_adjustment_used: bool
    scope_proxy_columns: tuple[str, ...]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ExperimentalZoneEvaluationResult:
    """Repeated-split evaluation output for experimental residual zones."""

    residuals: pd.DataFrame
    per_split: pd.DataFrame
    overall: pd.DataFrame
    by_category: pd.DataFrame
    by_zone: pd.DataFrame
    support: pd.DataFrame
    warnings: list[str]
    config: sv.ValidationConfig


def build_cost_behavior_features(
    transactions: pd.DataFrame,
    *,
    cost_col: str = "amount",
    category_col: str = "service_category",
    zip_col: str = "zip_code",
    categories: Iterable[str] = DEFAULT_CLUSTER_CATEGORIES,
) -> pd.DataFrame:
    """Build descriptive ZIP-category cost-behavior features.

    The output is exploratory only. It summarizes cost level, dispersion, and
    support by ZIP/category. Administrative geography is not used as a zone
    label, and ZIP codes remain string identifiers.
    """
    work = _prepare_transactions(transactions, cost_col, category_col, zip_col)
    allowed_categories = _normalized_categories(categories)
    work = work[work["_category"].isin(allowed_categories)].copy()
    if work.empty:
        return _empty_cost_behavior_features()

    grouped = work.groupby(["_category", "_zip"])["_cost"]
    features = grouped.agg(
        median_observed_cost="median",
        support_count="size",
        cost_variance="var",
    ).reset_index()
    q1 = grouped.quantile(0.25).rename("q1")
    q3 = grouped.quantile(0.75).rename("q3")
    features = features.merge((q3 - q1).rename("cost_iqr").reset_index(), on=["_category", "_zip"])
    features["cost_variance"] = features["cost_variance"].fillna(0.0)
    features = features.rename(columns={"_category": "service_category", "_zip": "zip_code"})
    return features[
        [
            "service_category",
            "zip_code",
            "median_observed_cost",
            "cost_iqr",
            "cost_variance",
            "support_count",
        ]
    ].sort_values(["service_category", "zip_code"]).reset_index(drop=True)


def construct_cost_behavior_clusters(
    transactions: pd.DataFrame,
    *,
    cost_col: str = "amount",
    category_col: str = "service_category",
    zip_col: str = "zip_code",
    categories: Iterable[str] = DEFAULT_CLUSTER_CATEGORIES,
    support_floor: int = sv.MIN_TRAIN_SUPPORT,
    max_clusters: int = 4,
    random_state: int = sv.DEFAULT_SEED,
) -> pd.DataFrame:
    """Cluster ZIP-category cost behavior as descriptive, non-promotable output."""
    features = build_cost_behavior_features(
        transactions,
        cost_col=cost_col,
        category_col=category_col,
        zip_col=zip_col,
        categories=categories,
    )
    if features.empty:
        return pd.DataFrame(
            columns=[
                "service_category",
                "zip_code",
                "cost_behavior_cluster",
                "support_count",
                "cluster_status",
                "canonical_for_pricing",
            ]
        )

    rows: list[pd.DataFrame] = []
    for category, segment in features.groupby("service_category", sort=True):
        n_clusters = _cluster_count(segment["support_count"].sum(), len(segment), support_floor, max_clusters)
        matrix = segment[["median_observed_cost", "cost_iqr", "cost_variance", "support_count"]].fillna(0.0)
        labels = np.zeros(len(segment), dtype=int)
        if n_clusters > 1:
            labels = KMeans(n_clusters=n_clusters, random_state=random_state, n_init=10).fit_predict(
                StandardScaler().fit_transform(matrix)
            )
        out = segment[["service_category", "zip_code", "support_count"]].copy()
        out["cost_behavior_cluster"] = [
            f"EXP_COST_{_label_token(category)}_{label}" for label in labels
        ]
        out["cluster_status"] = DESCRIPTIVE_ONLY_STATUS
        out["canonical_for_pricing"] = False
        rows.append(out)
    return pd.concat(rows, ignore_index=True)


def construct_residual_candidate_zones(
    transactions: pd.DataFrame,
    *,
    cost_col: str = "amount",
    category_col: str = "service_category",
    zip_col: str = "zip_code",
    categories: Iterable[str] = DEFAULT_CLUSTER_CATEGORIES,
    support_floor: int = sv.MIN_TRAIN_SUPPORT,
    min_category_support: int | None = None,
    max_clusters: int = 4,
    scope_proxy_columns: Iterable[str] = DEFAULT_SCOPE_PROXY_COLUMNS,
    merge_sparse_adjacent: bool = True,
    zip_adjacency: dict[str, set[str]] | None = None,
    geo_weight: float = 0.15,
) -> ConstructedCandidateZones:
    """Construct experimental residual-based zones from a training fold.

    Residuals are defined as ``actual - training service-category median``. If
    numeric scope proxy columns are present, a linear scope adjustment is fit on
    the training fold and clustering uses the scope-adjusted residual. Otherwise
    a warning is emitted because large categories such as contractor labor and
    repairs/maintenance are known to be scope-confounded.
    """
    _reject_private_scope_columns(scope_proxy_columns)
    if support_floor <= 0:
        raise ValueError("support_floor must be positive.")
    if max_clusters <= 0:
        raise ValueError("max_clusters must be positive.")

    min_support = support_floor if min_category_support is None else min_category_support
    work = _prepare_transactions(transactions, cost_col, category_col, zip_col)
    allowed_categories = _normalized_categories(categories)
    category_counts = work.groupby("_category").size()
    eligible_categories = tuple(
        category for category in allowed_categories if int(category_counts.get(category, 0)) >= min_support
    )
    out_of_scope = tuple(
        sorted(category for category in work["_category"].dropna().unique() if category not in eligible_categories)
    )

    if not eligible_categories:
        return ConstructedCandidateZones(
            mapping=_empty_mapping(),
            support=_empty_support(),
            out_of_scope_categories=out_of_scope,
            scope_adjustment_used=False,
            scope_proxy_columns=(),
            warnings=["No categories met the support floor for residual clustering."],
        )

    work = work[work["_category"].isin(eligible_categories)].copy()
    work, used_scope_columns, scope_warnings = _add_adjusted_residuals(work, scope_proxy_columns)

    mapping_frames: list[pd.DataFrame] = []
    support_frames: list[pd.DataFrame] = []
    warnings = list(scope_warnings)
    for category, segment in work.groupby("_category", sort=True):
        cell_features = _residual_cell_features(segment)
        if cell_features.empty:
            continue
        labels = _cluster_residual_cells(
            cell_features,
            support_floor=support_floor,
            max_clusters=max_clusters,
            geo_weight=geo_weight,
        )
        cell_features = cell_features.copy()
        cell_features["_cluster"] = labels
        if merge_sparse_adjacent:
            cell_features = _merge_sparse_clusters(
                cell_features,
                support_floor=support_floor,
                zip_adjacency=zip_adjacency,
                warnings=warnings,
            )
        cell_features = _stable_zone_labels(cell_features, category)
        mapping_frames.append(_mapping_from_cell_features(cell_features, category))
        support_frames.append(_support_from_cell_features(cell_features, category, support_floor))

    mapping = pd.concat(mapping_frames, ignore_index=True) if mapping_frames else _empty_mapping()
    support = pd.concat(support_frames, ignore_index=True) if support_frames else _empty_support()
    return ConstructedCandidateZones(
        mapping=mapping.sort_values(["service_category", "zip_code"]).reset_index(drop=True),
        support=support.sort_values(["service_category", "candidate_zone"]).reset_index(drop=True),
        out_of_scope_categories=out_of_scope,
        scope_adjustment_used=bool(used_scope_columns),
        scope_proxy_columns=tuple(used_scope_columns),
        warnings=warnings,
    )


def evaluate_residual_candidate_zones(
    transactions: pd.DataFrame,
    *,
    config: sv.ValidationConfig | None = None,
    cost_col: str = "amount",
    category_col: str = "service_category",
    zip_col: str = "zip_code",
    categories: Iterable[str] = DEFAULT_CLUSTER_CATEGORIES,
    support_floor: int = sv.MIN_TRAIN_SUPPORT,
    min_category_support: int | None = None,
    max_clusters: int = 4,
    scope_proxy_columns: Iterable[str] = DEFAULT_SCOPE_PROXY_COLUMNS,
    merge_sparse_adjacent: bool = True,
    zip_adjacency: dict[str, set[str]] | None = None,
) -> ExperimentalZoneEvaluationResult:
    """Evaluate train-fold residual zones with the existing repeated-split protocol."""
    cfg = config or sv.ValidationConfig()
    work = _prepare_transactions(transactions, cost_col, category_col, zip_col)
    splits, split_warnings = sv.make_repeated_splits(work, cfg.n_splits, cfg.test_size, cfg.seed)

    residual_frames: list[pd.DataFrame] = []
    per_split_rows: list[dict[str, Any]] = []
    support_frames: list[pd.DataFrame] = []
    warnings = list(split_warnings)

    for split_id, (train_idx, test_idx) in enumerate(splits):
        train = work.iloc[train_idx].copy()
        test = work.iloc[test_idx].copy()
        constructed = construct_residual_candidate_zones(
            train,
            cost_col="_cost",
            category_col="_category",
            zip_col="_zip",
            categories=categories,
            support_floor=support_floor,
            min_category_support=min_category_support,
            max_clusters=max_clusters,
            scope_proxy_columns=scope_proxy_columns,
            merge_sparse_adjacent=merge_sparse_adjacent,
            zip_adjacency=zip_adjacency,
        )
        warnings.extend(f"split {split_id}: {warning}" for warning in constructed.warnings)
        support = constructed.support.copy()
        if not support.empty:
            support.insert(0, "split_id", split_id)
            support_frames.append(support)

        train = _attach_candidate_mapping(train, constructed.mapping)
        test = _attach_candidate_mapping(test, constructed.mapping)
        preds = _predict_experimental_zone_models(train, test, support_floor=support_floor, k=cfg.k)
        preds.insert(0, "split_id", split_id)
        residual_frames.append(preds)

        actual = preds["actual"].to_numpy()
        for model in (sv.MODEL_CATEGORY, "residual_zone_median", "credibility_weighted_residual_zone"):
            metrics = sv.compute_metrics(actual, preds[model].to_numpy())
            row = {
                "split_id": split_id,
                "model_name": model,
                "n_test": metrics["n"],
                "mae": metrics["mae"],
                "median_absolute_error": metrics["median_absolute_error"],
                "rmse": metrics["rmse"],
                "log_mae": metrics["log_mae"],
                "bias": metrics["bias"],
            }
            if model == sv.MODEL_CATEGORY:
                row.update(
                    {
                        "pct_improved_vs_category_baseline": float("nan"),
                        "mean_improvement_vs_category_baseline": 0.0,
                        "bootstrap_ci_low": float("nan"),
                        "bootstrap_ci_high": float("nan"),
                    }
                )
            else:
                baseline_abs = preds[f"abs_error_{sv.MODEL_CATEGORY}"].to_numpy()
                model_abs = preds[f"abs_error_{model}"].to_numpy()
                improvement = baseline_abs - model_abs
                paired = sv.compute_paired_improvement(baseline_abs, model_abs)
                low, high = sv.bootstrap_mean_improvement(improvement, cfg.n_bootstrap, cfg.seed + split_id)
                row.update(
                    {
                        "pct_improved_vs_category_baseline": paired["pct_rows_improved"],
                        "mean_improvement_vs_category_baseline": paired["mean_improvement"],
                        "bootstrap_ci_low": low,
                        "bootstrap_ci_high": high,
                    }
                )
            per_split_rows.append(row)

    residuals = pd.concat(residual_frames, ignore_index=True)
    per_split = pd.DataFrame(per_split_rows)
    support = pd.concat(support_frames, ignore_index=True) if support_frames else _empty_support()
    return ExperimentalZoneEvaluationResult(
        residuals=residuals,
        per_split=per_split,
        overall=_aggregate_evaluation(residuals, None, cfg),
        by_category=_aggregate_evaluation(residuals, "service_category", cfg),
        by_zone=_aggregate_evaluation(residuals, "candidate_zone", cfg),
        support=support,
        warnings=warnings,
        config=cfg,
    )


def _prepare_transactions(
    transactions: pd.DataFrame,
    cost_col: str,
    category_col: str,
    zip_col: str,
) -> pd.DataFrame:
    missing = {cost_col, category_col, zip_col}.difference(transactions.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    work = transactions.copy()
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work["_category"] = work[category_col].astype("string").str.strip().str.lower()
    work["_zip"] = work[zip_col].map(_normalize_optional_zip)
    work = work[work["_cost"].notna() & (work["_cost"] >= 0) & work["_category"].notna() & work["_zip"].notna()].copy()
    work["_row_index"] = np.arange(len(work))
    return work.reset_index(drop=True)


def _normalize_optional_zip(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except Exception:
        return sv.normalize_zip(value)


def _normalized_categories(categories: Iterable[str]) -> tuple[str, ...]:
    return tuple(str(category).strip().lower() for category in categories if str(category).strip())


def _reject_private_scope_columns(scope_proxy_columns: Iterable[str]) -> None:
    scope_residualization.reject_private_scope_columns(scope_proxy_columns)


def _add_adjusted_residuals(
    work: pd.DataFrame,
    scope_proxy_columns: Iterable[str],
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Attach scope-adjusted residuals via the shared canonical residualizer.

    ``work`` is always a training fold here, so fitting on it is train-only by
    construction (see ``evaluation.scope_residualization``).
    """
    out = work.copy()
    out["_category_median"] = out.groupby("_category")["_cost"].transform("median")
    out["_residual"] = out["_cost"] - out["_category_median"]

    scope_model = scope_residualization.fit_scope_baseline(out, scope_columns=scope_proxy_columns)
    out["_adjusted_residual"] = scope_residualization.compute_out_of_sample_residuals(scope_model, out)

    warnings: list[str] = []
    if not scope_model.is_scope_adjusted:
        warnings.append(
            "No numeric job-scope proxy was available; residual clustering remains scope-confounded, "
            "especially for contractor_labor and repairs_maintenance."
        )
    return out, list(scope_model.scope_columns), warnings


def _residual_cell_features(segment: pd.DataFrame) -> pd.DataFrame:
    grouped = segment.groupby("_zip")["_adjusted_residual"]
    features = grouped.agg(
        support_count="size",
        median_adjusted_residual="median",
        residual_variance="var",
    ).reset_index()
    q1 = grouped.quantile(0.25)
    q3 = grouped.quantile(0.75)
    features = features.merge((q3 - q1).rename("residual_iqr").reset_index(), on="_zip")
    features["residual_variance"] = features["residual_variance"].fillna(0.0)
    for col in ("latitude", "longitude"):
        if col in segment.columns:
            coords = segment.groupby("_zip")[col].median(numeric_only=True).rename(col).reset_index()
            features = features.merge(coords, on="_zip", how="left")
    return features.rename(columns={"_zip": "zip_code"})


def _cluster_residual_cells(
    cell_features: pd.DataFrame,
    *,
    support_floor: int,
    max_clusters: int,
    geo_weight: float,
) -> np.ndarray:
    n_clusters = _cluster_count(cell_features["support_count"].sum(), len(cell_features), support_floor, max_clusters)
    if n_clusters <= 1:
        return np.zeros(len(cell_features), dtype=int)

    feature_cols = ["median_adjusted_residual", "residual_iqr", "residual_variance", "support_count"]
    for col in ("latitude", "longitude"):
        if col in cell_features.columns and cell_features[col].notna().any():
            feature_cols.append(col)
    matrix = cell_features[feature_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    scaled = pd.DataFrame(StandardScaler().fit_transform(matrix), columns=feature_cols)
    for col in ("latitude", "longitude"):
        if col in scaled.columns:
            scaled[col] *= geo_weight
    return AgglomerativeClustering(n_clusters=n_clusters).fit_predict(scaled)


def _cluster_count(total_support: int, n_cells: int, support_floor: int, max_clusters: int) -> int:
    if n_cells <= 1:
        return 1
    support_based = max(1, int(total_support // support_floor))
    return max(1, min(max_clusters, n_cells, support_based))


def _merge_sparse_clusters(
    cell_features: pd.DataFrame,
    *,
    support_floor: int,
    zip_adjacency: dict[str, set[str]] | None,
    warnings: list[str],
) -> pd.DataFrame:
    out = cell_features.copy()
    while out["_cluster"].nunique() > 1:
        support = out.groupby("_cluster")["support_count"].sum()
        sparse = support[support < support_floor]
        if sparse.empty:
            break
        source_cluster = sparse.sort_values().index[0]
        target = _nearest_merge_target(out, source_cluster, zip_adjacency)
        if target is None:
            break
        if zip_adjacency and not _clusters_touch(out, source_cluster, target, zip_adjacency):
            warnings.append(
                "A sparse residual cluster had no adjacent homogeneous merge target; merged by residual closeness."
            )
        out.loc[out["_cluster"] == source_cluster, "_cluster"] = target
    return out


def _nearest_merge_target(
    cell_features: pd.DataFrame,
    source_cluster: int,
    zip_adjacency: dict[str, set[str]] | None,
) -> int | None:
    clusters = sorted(set(cell_features["_cluster"]) - {source_cluster})
    if not clusters:
        return None
    source = cell_features[cell_features["_cluster"] == source_cluster]
    source_center = float(np.average(source["median_adjusted_residual"], weights=source["support_count"]))
    adjacent_clusters = [
        cluster for cluster in clusters if zip_adjacency and _clusters_touch(cell_features, source_cluster, cluster, zip_adjacency)
    ]
    candidates = adjacent_clusters or clusters
    distances = []
    for cluster in candidates:
        target = cell_features[cell_features["_cluster"] == cluster]
        target_center = float(np.average(target["median_adjusted_residual"], weights=target["support_count"]))
        distances.append((abs(source_center - target_center), cluster))
    return sorted(distances)[0][1]


def _clusters_touch(
    cell_features: pd.DataFrame,
    left_cluster: int,
    right_cluster: int,
    zip_adjacency: dict[str, set[str]],
) -> bool:
    left_zips = set(cell_features.loc[cell_features["_cluster"] == left_cluster, "zip_code"].astype(str))
    right_zips = set(cell_features.loc[cell_features["_cluster"] == right_cluster, "zip_code"].astype(str))
    for zip_code in left_zips:
        if set(zip_adjacency.get(zip_code, set())) & right_zips:
            return True
    return False


def _stable_zone_labels(cell_features: pd.DataFrame, category: str) -> pd.DataFrame:
    out = cell_features.copy()
    centers = {
        cluster: np.average(frame["median_adjusted_residual"], weights=frame["support_count"])
        for cluster, frame in out.groupby("_cluster")
    }
    label_map = {
        cluster: f"EXP_RESIDUAL_{_label_token(category)}_{idx}"
        for idx, (cluster, _center) in enumerate(sorted(centers.items(), key=lambda item: item[1]))
    }
    out["candidate_zone"] = out["_cluster"].map(label_map)
    return out


def _mapping_from_cell_features(cell_features: pd.DataFrame, category: str) -> pd.DataFrame:
    out = cell_features[
        [
            "zip_code",
            "candidate_zone",
            "support_count",
            "median_adjusted_residual",
            "residual_variance",
        ]
    ].copy()
    out.insert(0, "service_category", category)
    out["zone_status"] = EXPERIMENTAL_ZONE_STATUS
    out["validation_status"] = EXPERIMENTAL_VALIDATION_STATUS
    out["canonical_for_pricing"] = False
    return out


def _support_from_cell_features(cell_features: pd.DataFrame, category: str, support_floor: int) -> pd.DataFrame:
    rows = []
    for zone, segment in cell_features.groupby("candidate_zone", sort=True):
        support = int(segment["support_count"].sum())
        rows.append(
            {
                "service_category": category,
                "candidate_zone": zone,
                "zip_count": int(segment["zip_code"].nunique()),
                "train_support": support,
                "avg_adjusted_residual": float(np.average(segment["median_adjusted_residual"], weights=segment["support_count"])),
                "sparsity_flag": "sparse" if support < support_floor else "adequate",
                "zone_status": EXPERIMENTAL_ZONE_STATUS,
                "validation_status": EXPERIMENTAL_VALIDATION_STATUS,
                "canonical_for_pricing": False,
            }
        )
    return pd.DataFrame(rows)


def _attach_candidate_mapping(frame: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if mapping.empty:
        out["_experimental_zone"] = pd.NA
        return out
    keys = mapping[["service_category", "zip_code", "candidate_zone"]].rename(
        columns={"service_category": "_category", "zip_code": "_zip", "candidate_zone": "_experimental_zone"}
    )
    out = out.merge(keys, on=["_category", "_zip"], how="left")
    return out


def _predict_experimental_zone_models(train: pd.DataFrame, test: pd.DataFrame, *, support_floor: int, k: int) -> pd.DataFrame:
    global_median = sv.fit_global_median(train)
    category_medians = sv.fit_service_category_medians(train)
    zone_stats = (
        train.dropna(subset=["_experimental_zone"])
        .groupby(["_category", "_experimental_zone"])["_cost"]
        .agg(["median", "size"])
    )
    zone_lookup = {
        (str(cat), str(zone)): (float(row["median"]), int(row["size"]))
        for (cat, zone), row in zone_stats.iterrows()
    }

    records = []
    for _, row in test.iterrows():
        category = str(row["_category"])
        actual = float(row["_cost"])
        baseline = float(category_medians.get(category, global_median))
        zone = row.get("_experimental_zone")
        cell = None if pd.isna(zone) else zone_lookup.get((category, str(zone)))
        if cell is not None and cell[1] >= support_floor:
            local, support = cell
            weight = support / (support + k)
            zone_pred = local
            cred_pred = weight * local + (1.0 - weight) * baseline
            selected = True
        else:
            local = np.nan
            support = 0 if cell is None else cell[1]
            weight = 0.0
            zone_pred = baseline
            cred_pred = baseline
            selected = False
        records.append(
            {
                "row_index": int(row["_row_index"]),
                "service_category": category,
                "zip_code": row["_zip"],
                "candidate_zone": "UNZONED" if pd.isna(zone) else str(zone),
                "selected": selected,
                "support_count": int(support),
                "credibility_weight": round(float(weight), 6),
                "local_zone_median": None if np.isnan(local) else float(local),
                "baseline_median": baseline,
                "actual": actual,
                sv.MODEL_CATEGORY: baseline,
                "residual_zone_median": float(zone_pred),
                "credibility_weighted_residual_zone": float(cred_pred),
            }
        )
    preds = pd.DataFrame.from_records(records)
    for model in (sv.MODEL_CATEGORY, "residual_zone_median", "credibility_weighted_residual_zone"):
        preds[f"abs_error_{model}"] = np.abs(preds[model] - preds["actual"])
    baseline_abs = preds[f"abs_error_{sv.MODEL_CATEGORY}"].to_numpy()
    preds["improvement_residual_zone_vs_category"] = baseline_abs - preds["abs_error_residual_zone_median"].to_numpy()
    preds["improvement_credibility_vs_category"] = baseline_abs - preds[
        "abs_error_credibility_weighted_residual_zone"
    ].to_numpy()
    return preds


def _aggregate_evaluation(residuals: pd.DataFrame, segment_col: str | None, config: sv.ValidationConfig) -> pd.DataFrame:
    groups = [("__all__", residuals)] if segment_col is None else list(residuals.groupby(segment_col))
    rows = []
    for value, segment in groups:
        baseline_abs = segment[f"abs_error_{sv.MODEL_CATEGORY}"].to_numpy()
        baseline_mae = float(np.mean(baseline_abs))
        for model in (sv.MODEL_CATEGORY, "residual_zone_median", "credibility_weighted_residual_zone"):
            model_abs = segment[f"abs_error_{model}"].to_numpy()
            metrics = sv.compute_metrics(segment["actual"], segment[model])
            improvement = baseline_abs - model_abs
            low, high = (
                (float("nan"), float("nan"))
                if model == sv.MODEL_CATEGORY
                else sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
            )
            improvement_pct = (
                float("nan")
                if model == sv.MODEL_CATEGORY or baseline_mae == 0
                else (baseline_mae - metrics["mae"]) / baseline_mae * 100.0
            )
            status = "n/a"
            if model != sv.MODEL_CATEGORY:
                status = sv.classify_validation_status(
                    eval_obs=int(len(segment)),
                    avg_support=float(segment["support_count"].mean()),
                    mae_improvement_pct=improvement_pct,
                    pct_splits_improved=_pct_splits_improved(segment, model),
                    bootstrap_ci_low=low,
                )
            rows.append(
                {
                    **({} if segment_col is None else {segment_col: value}),
                    "model_name": model,
                    "n_rows": int(len(segment)),
                    "mae": metrics["mae"],
                    "median_absolute_error": metrics["median_absolute_error"],
                    "rmse": metrics["rmse"],
                    "log_mae": metrics["log_mae"],
                    "mae_improvement_pct_vs_category": improvement_pct,
                    "mean_improvement_vs_category": float("nan") if model == sv.MODEL_CATEGORY else float(np.mean(improvement)),
                    "pct_rows_improved": float("nan") if model == sv.MODEL_CATEGORY else float(np.mean(improvement > 0) * 100.0),
                    "pct_splits_improved": float("nan") if model == sv.MODEL_CATEGORY else _pct_splits_improved(segment, model),
                    "bootstrap_ci_low": low,
                    "bootstrap_ci_high": high,
                    "avg_support_count": float(segment["support_count"].mean()),
                    "validation_status": status,
                }
            )
    return pd.DataFrame(rows)


def _pct_splits_improved(segment: pd.DataFrame, model: str) -> float:
    improved = 0
    total = 0
    for _, grp in segment.groupby("split_id"):
        total += 1
        if grp[f"abs_error_{model}"].mean() < grp[f"abs_error_{sv.MODEL_CATEGORY}"].mean():
            improved += 1
    return (improved / total * 100.0) if total else float("nan")


def _label_token(value: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in value.upper()).strip("_")


def _empty_cost_behavior_features() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "service_category",
            "zip_code",
            "median_observed_cost",
            "cost_iqr",
            "cost_variance",
            "support_count",
        ]
    )


def _empty_mapping() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "service_category",
            "zip_code",
            "candidate_zone",
            "support_count",
            "median_adjusted_residual",
            "residual_variance",
            "zone_status",
            "validation_status",
            "canonical_for_pricing",
        ]
    )


def _empty_support() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "service_category",
            "candidate_zone",
            "zip_count",
            "train_support",
            "avg_adjusted_residual",
            "sparsity_flag",
            "zone_status",
            "validation_status",
            "canonical_for_pricing",
        ]
    )

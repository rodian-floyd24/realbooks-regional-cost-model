"""Evidence-based ZIP -> zone vocabulary design study (additive, non-canonical).

Purpose: before converging the two existing ZIP -> zone vocabularies, evaluate
*which* vocabulary (if any) earns convergence by reducing out-of-sample rehab-cost
prediction error versus the conservative service-category median baseline.

This module is **additive and experimental**. It does not change existing zone
mappings, estimators, the resolver, or the demo. It reuses the repo's existing
statistical-validation primitives rather than duplicating them.

Candidate vocabularies
  A. Existing provisional four-zone Sarasota set (via ``assign_zip_to_initial_zone``).
  B. Existing coarse static zone set (via ``assign_regional_cost_zone``).
  C. Revised human-designed market zones (``REVISED_MARKET_ZONE_CANDIDATE``) —
     experimental/provisional, built only from ZIPs already present in the K5
     data and the current zone tables. No invented national mappings.
  D. Optional data-driven diagnostic clusters — experimental, never canonical,
     never used in production/demo paths.

Demo-safe framing: zones are **provisional**; estimates are **directional**;
credibility weighting uses an **engineering prior** ``w = n/(n+k)``; nothing here
promotes a zone to *validated*.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import statistical_validation as sv
from realbooks_cost_model.geo.zones import (
    assign_regional_cost_zone,
    assign_zip_to_initial_zone,
)

# ---------------------------------------------------------------------------
# Candidate C: revised human-designed market zones (EXPERIMENTAL / PROVISIONAL)
# ---------------------------------------------------------------------------
# Built ONLY from ZIPs already known to the repo: the 7 ZIPs in the cleaned K5
# data plus ZIPs in the existing provisional/static zone tables. These are
# refinement *hypotheses* (e.g. separating Lakewood-Ranch-adjacent 34243 from
# central-Sarasota 34232, and Nokomis/Osprey 34275 from Venice 34293) to be
# tested out-of-sample. They are NOT validated and NOT a national mapping.
REVISED_MARKET_ZONE_CANDIDATE: dict[str, tuple[str, str]] = {
    # Central Sarasota (city / inland)
    "34232": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34233": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34235": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34237": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34239": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34240": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    "34241": ("C_CENTRAL_SARASOTA", "Central Sarasota (city/inland)"),
    # Lakewood-Ranch-adjacent / Sarasota-Manatee border (separated from central)
    "34243": ("C_LAKEWOOD_RANCH_ADJACENT", "Lakewood Ranch-adjacent / SRQ-Manatee border"),
    # Sarasota coastal / barrier islands
    "34228": ("C_SARASOTA_COASTAL", "Sarasota coastal / barrier islands"),
    "34236": ("C_SARASOTA_COASTAL", "Sarasota coastal / barrier islands"),
    "34242": ("C_SARASOTA_COASTAL", "Sarasota coastal / barrier islands"),
    # Osprey / Nokomis (north Venice corridor) — separated from Venice
    "34229": ("C_OSPREY_NOKOMIS", "Osprey / Nokomis (north Venice corridor)"),
    "34275": ("C_OSPREY_NOKOMIS", "Osprey / Nokomis (north Venice corridor)"),
    # Venice (city / island)
    "34285": ("C_VENICE", "Venice (city/island)"),
    "34292": ("C_VENICE", "Venice (city/island)"),
    "34293": ("C_VENICE", "Venice (city/island)"),
    # North Port (inland south county)
    "34286": ("C_NORTH_PORT", "North Port (inland south county)"),
    "34287": ("C_NORTH_PORT", "North Port (inland south county)"),
    "34288": ("C_NORTH_PORT", "North Port (inland south county)"),
    "34289": ("C_NORTH_PORT", "North Port (inland south county)"),
    "34291": ("C_NORTH_PORT", "North Port (inland south county)"),
    # Englewood / Manasota Key (separated from North Port)
    "34223": ("C_ENGLEWOOD", "Englewood / Manasota Key"),
    "34224": ("C_ENGLEWOOD", "Englewood / Manasota Key"),
    # Bradenton / Manatee (north of Sarasota)
    "34205": ("C_BRADENTON_MANATEE", "Bradenton / Manatee County"),
    "34238": ("C_BRADENTON_MANATEE", "Bradenton / Manatee County"),
    # Charlotte County (Port Charlotte) — distinct county
    "33952": ("C_CHARLOTTE_PORT_CHARLOTTE", "Port Charlotte / Charlotte County"),
}

CANDIDATE_A = "A_provisional_four_zone"
CANDIDATE_B = "B_static_coarse"
CANDIDATE_C = "C_revised_market"
CANDIDATE_D = "D_diagnostic_clusters"
CANDIDATE_NAMES = (CANDIDATE_A, CANDIDATE_B, CANDIDATE_C, CANDIDATE_D)

# Models compared per candidate (baseline is the shared service-category median).
MODEL_BASELINE = sv.MODEL_CATEGORY
MODEL_ZONE = "zone_fallback_median"
MODEL_ZONE_CRED = "credibility_weighted_zone"
ZONE_MODELS = (MODEL_ZONE, MODEL_ZONE_CRED)

# Conservative status vocabulary (never "validated").
STATUS_PROVISIONAL = "provisional"
STATUS_PROMISING = "statistically_promising_pending_review"
STATUS_INSUFFICIENT = "insufficient_support"
STATUS_UNDERPERFORMS = "underperforms_baseline"


# ---------------------------------------------------------------------------
# Candidate assignment functions
# ---------------------------------------------------------------------------
def assign_candidate_a_zone(zip_code: Any) -> str | None:
    """Candidate A: existing provisional four-zone set (reuses repo function)."""
    return assign_zip_to_initial_zone(zip_code)


def assign_candidate_b_zone(zip_code: Any, county: str | None = None, state: str | None = "FL") -> str | None:
    """Candidate B: existing coarse static vocabulary (reuses repo function)."""
    try:
        assignment = assign_regional_cost_zone(zip_code, county=county, state=state)
    except ValueError:
        return None
    zone = assignment.regional_cost_zone
    return None if zone in (None, "", "UNKNOWN") else zone


def assign_candidate_c_zone(zip_code: Any) -> str | None:
    """Candidate C: revised human-designed market zones (experimental)."""
    try:
        from realbooks_cost_model.geo.zipcodes import normalize_zip_code

        normalized = normalize_zip_code(zip_code)
    except Exception:
        normalized = sv.normalize_zip(zip_code)
    if normalized is None:
        return None
    entry = REVISED_MARKET_ZONE_CANDIDATE.get(normalized)
    return None if entry is None else entry[0]


def build_zip_summary_features(df: pd.DataFrame, zip_col: str = "zip_code", cost_col: str = "amount") -> pd.DataFrame:
    """ZIP-level diagnostic features (median cost, count) for Candidate D."""
    work = df.copy()
    work["_zip"] = work[zip_col].map(sv.normalize_zip)
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work = work[work["_zip"].notna() & work["_cost"].notna()]
    return work.groupby("_zip")["_cost"].agg(median_cost="median", n="size").reset_index()


def assign_diagnostic_clusters(features: pd.DataFrame, n_clusters: int = 3) -> dict[str, str]:
    """EXPERIMENTAL Candidate D: bin ZIPs into diagnostic clusters by median cost.

    Dependency-light (quantile bins on ZIP median cost). NOT canonical, NOT for
    production/demo. Clusters are defined on the full input as a fixed diagnostic
    vocabulary, like the other candidates' static maps; this mild optimism is
    disclosed as a limitation in the report.
    """
    if features.empty:
        return {}
    n_clusters = max(1, min(n_clusters, features["_zip"].nunique()))
    try:
        labels = pd.qcut(features["median_cost"], q=n_clusters, labels=False, duplicates="drop")
    except ValueError:
        labels = pd.Series(np.zeros(len(features), dtype=int), index=features.index)
    label_names = {i: f"DIAG_CLUSTER_{i}" for i in range(int(labels.max()) + 1)} if labels.notna().any() else {}
    return {
        str(row["_zip"]): label_names.get(int(label), "DIAG_CLUSTER_0")
        for (_, row), label in zip(features.iterrows(), labels)
        if pd.notna(label)
    }


# ---------------------------------------------------------------------------
# Attaching candidate zones to a frame
# ---------------------------------------------------------------------------
def attach_candidate_zone(
    df: pd.DataFrame,
    candidate: str,
    zip_col: str = "zip_code",
    county_col: str = "county",
    state_col: str = "state",
    cluster_map: dict[str, str] | None = None,
) -> pd.Series:
    """Return a Series of candidate zone labels (pd.NA where unassigned)."""
    if candidate == CANDIDATE_A:
        return df[zip_col].map(lambda z: assign_candidate_a_zone(z) or pd.NA)
    if candidate == CANDIDATE_B:
        counties = df[county_col] if county_col in df.columns else pd.Series([None] * len(df), index=df.index)
        states = df[state_col] if state_col in df.columns else pd.Series(["FL"] * len(df), index=df.index)
        return pd.Series(
            [assign_candidate_b_zone(z, county=c, state=s) or pd.NA for z, c, s in zip(df[zip_col], counties, states)],
            index=df.index,
        )
    if candidate == CANDIDATE_C:
        return df[zip_col].map(lambda z: assign_candidate_c_zone(z) or pd.NA)
    if candidate == CANDIDATE_D:
        mapping = cluster_map or {}
        return df[zip_col].map(lambda z: mapping.get(sv.normalize_zip(z), pd.NA))
    raise ValueError(f"Unknown candidate: {candidate}")


def candidate_assigner(candidate: str) -> Callable[[Any], str | None]:
    """Single-ZIP assigner for testing (B uses FL/no-county defaults)."""
    return {
        CANDIDATE_A: assign_candidate_a_zone,
        CANDIDATE_B: lambda z: assign_candidate_b_zone(z),
        CANDIDATE_C: assign_candidate_c_zone,
    }[candidate]


# ---------------------------------------------------------------------------
# Evaluation (reuses statistical_validation primitives)
# ---------------------------------------------------------------------------
@dataclass
class CandidateResult:
    candidate: str
    residuals: pd.DataFrame
    per_split: pd.DataFrame
    overall: pd.DataFrame
    by_category: pd.DataFrame
    by_zone: pd.DataFrame
    support: pd.DataFrame
    paired: dict[str, dict[str, float]]
    warnings: list[str] = field(default_factory=list)


def classify_zone_status(
    eval_obs: int,
    avg_support: float,
    mae_improvement_pct: float,
    pct_splits_improved: float,
    bootstrap_ci_low: float,
) -> str:
    """Conservative status. Never returns 'validated'."""
    if eval_obs < sv.MIN_EVAL_OBS or not np.isfinite(avg_support) or avg_support < sv.MIN_TRAIN_SUPPORT:
        return STATUS_INSUFFICIENT
    if not np.isfinite(mae_improvement_pct) or mae_improvement_pct <= 0:
        return STATUS_UNDERPERFORMS
    if (mae_improvement_pct >= sv.MIN_MAE_IMPROVEMENT_PCT
            and np.isfinite(pct_splits_improved) and pct_splits_improved >= sv.MIN_PCT_SPLITS_IMPROVED
            and np.isfinite(bootstrap_ci_low) and bootstrap_ci_low > 0):
        return STATUS_PROMISING
    return STATUS_PROVISIONAL


def _fit_zone_medians(train: pd.DataFrame, zone_col: str) -> dict[tuple[str, str], tuple[float, int]]:
    grouped = train.dropna(subset=[zone_col]).groupby(["_category", zone_col])["_cost"].agg(["median", "size"])
    return {(str(cat), str(zone)): (float(row["median"]), int(row["size"])) for (cat, zone), row in grouped.iterrows()}


def _predict_zone_models(
    test: pd.DataFrame, zone_col: str, global_median: float, category_medians: dict[str, float],
    zone_stats: dict[tuple[str, str], tuple[float, int]], k: int, min_support: int,
) -> pd.DataFrame:
    categories = test["_category"].astype(str).to_numpy()
    zones = test[zone_col].to_numpy(dtype=object)
    actual = test["_cost"].to_numpy(dtype=float)
    row_index = test["_row_index"].to_numpy()

    cat_median = np.array([float(category_medians.get(c, global_median)) for c in categories], dtype=float)
    cells = [(None if pd.isna(z) else zone_stats.get((c, str(z)))) for c, z in zip(categories, zones)]
    cell_count = np.array([int(cell[1]) if cell else 0 for cell in cells], dtype=int)
    local = np.array([float(cell[0]) if cell else np.nan for cell in cells], dtype=float)
    selected = cell_count >= min_support
    selected &= np.array([cell is not None for cell in cells])

    weight = np.where(selected, cell_count / (cell_count + k), 0.0)
    zone_pred = np.where(selected, local, cat_median)
    cred_pred = np.where(selected, weight * np.nan_to_num(local) + (1.0 - weight) * cat_median, cat_median)
    zone_labels = np.array(["UNZONED" if pd.isna(z) else str(z) for z in zones], dtype=object)

    return pd.DataFrame({
        "row_index": row_index,
        "service_category": categories,
        "candidate_zone": zone_labels,
        "support_count": cell_count,
        "selected": selected,
        "credibility_weight": np.round(weight.astype(float), 6),
        "local_zone_median": local,
        "baseline_median": cat_median,
        "actual": actual,
        MODEL_BASELINE: cat_median,
        MODEL_ZONE: zone_pred,
        MODEL_ZONE_CRED: cred_pred,
    })


def evaluate_zone_candidate(
    df: pd.DataFrame, candidate: str, config: sv.ValidationConfig,
    cost_col: str = "amount", category_col: str = "service_category", zip_col: str = "zip_code",
    cluster_map: dict[str, str] | None = None,
) -> CandidateResult:
    """Run repeated out-of-sample validation for one candidate zone vocabulary."""
    work = df.copy()
    work["_candidate_zone"] = attach_candidate_zone(work, candidate, zip_col=zip_col, cluster_map=cluster_map)
    # prepare_frame copies the whole frame and filters rows, so the
    # `_candidate_zone` column is carried through aligned to the kept rows.
    mapping = sv.ColumnMapping(cost=cost_col, category=category_col, geo_tiers={})
    prepared = sv.prepare_frame(work, mapping)

    splits, warnings = sv.make_repeated_splits(prepared, config.n_splits, config.test_size, config.seed)

    residual_frames: list[pd.DataFrame] = []
    per_split_rows: list[dict[str, Any]] = []
    for split_id, (train_idx, test_idx) in enumerate(splits):
        train = prepared.iloc[train_idx]
        test = prepared.iloc[test_idx]
        global_median = sv.fit_global_median(train)
        category_medians = sv.fit_service_category_medians(train)
        zone_stats = _fit_zone_medians(train, "_candidate_zone")
        preds = _predict_zone_models(test, "_candidate_zone", global_median, category_medians, zone_stats, config.k, config.min_support)
        preds.insert(0, "split_id", split_id)
        actual = preds["actual"].to_numpy()
        for model in (MODEL_BASELINE, MODEL_ZONE, MODEL_ZONE_CRED):
            preds[f"abs_error_{model}"] = np.abs(preds[model].to_numpy() - actual)
        baseline_abs = preds[f"abs_error_{MODEL_BASELINE}"].to_numpy()
        preds["improvement_zone_vs_category"] = baseline_abs - preds[f"abs_error_{MODEL_ZONE}"].to_numpy()
        preds["improvement_credibility_vs_category"] = baseline_abs - preds[f"abs_error_{MODEL_ZONE_CRED}"].to_numpy()
        residual_frames.append(preds)

        for model in (MODEL_BASELINE, MODEL_ZONE, MODEL_ZONE_CRED):
            metrics = sv.compute_metrics(actual, preds[model].to_numpy())
            row = {"split_id": split_id, "candidate": candidate, "model_name": model, "n_test": metrics["n"],
                   **{key: metrics[key] for key in ("mae", "median_absolute_error", "rmse", "log_mae", "bias")}}
            if model == MODEL_BASELINE:
                row.update({"pct_improved_vs_category_baseline": float("nan"),
                            "mean_improvement_vs_category_baseline": 0.0,
                            "bootstrap_ci_low": float("nan"), "bootstrap_ci_high": float("nan")})
            else:
                improvement = baseline_abs - preds[f"abs_error_{model}"].to_numpy()
                paired = sv.compute_paired_improvement(baseline_abs, preds[f"abs_error_{model}"].to_numpy())
                low, high = sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed + split_id)
                row.update({"pct_improved_vs_category_baseline": paired["pct_rows_improved"],
                            "mean_improvement_vs_category_baseline": paired["mean_improvement"],
                            "bootstrap_ci_low": low, "bootstrap_ci_high": high})
            per_split_rows.append(row)

    residuals = pd.concat(residual_frames, ignore_index=True)
    residuals["support_bucket"] = residuals["support_count"].map(sv.support_bucket)
    per_split = pd.DataFrame(per_split_rows)
    overall = _aggregate(residuals, None, candidate, config)
    by_category = _aggregate(residuals, "service_category", candidate, config)
    by_zone = _aggregate(residuals, "candidate_zone", candidate, config)
    support = _support_table(residuals, candidate)
    paired = _paired(residuals, config)
    return CandidateResult(candidate, residuals, per_split, overall, by_category, by_zone, support, paired, warnings)


def _pct_splits_improved(segment: pd.DataFrame, model: str) -> float:
    improved = total = 0
    for _, grp in segment.groupby("split_id"):
        total += 1
        if grp[f"abs_error_{model}"].mean() < grp[f"abs_error_{MODEL_BASELINE}"].mean():
            improved += 1
    return (improved / total * 100.0) if total else float("nan")


def _aggregate(residuals: pd.DataFrame, segment_col: str | None, candidate: str, config: sv.ValidationConfig) -> pd.DataFrame:
    baseline_col = f"abs_error_{MODEL_BASELINE}"
    rows = []
    groups = [("__all__", residuals)] if segment_col is None else list(residuals.groupby(segment_col))
    for seg_value, seg in groups:
        baseline_mae = float(seg[baseline_col].mean())
        for model in (MODEL_BASELINE, MODEL_ZONE, MODEL_ZONE_CRED):
            model_mae = float(seg[f"abs_error_{model}"].mean())
            improvement = seg[baseline_col].to_numpy() - seg[f"abs_error_{model}"].to_numpy()
            mae_improvement_pct = ((baseline_mae - model_mae) / baseline_mae * 100.0) if baseline_mae > 0 else float("nan")
            record = {
                "candidate": candidate,
                **({} if segment_col is None else {segment_col: seg_value}),
                "model_name": model,
                "n_rows": int(len(seg)),
                "mae": model_mae,
                "median_absolute_error": float(seg[f"abs_error_{model}"].median()),
                "rmse": float(np.sqrt(np.mean((seg[model] - seg["actual"]) ** 2))),
                "mae_improvement_pct_vs_category": (float("nan") if model == MODEL_BASELINE else mae_improvement_pct),
                "pct_rows_improved": (float("nan") if model == MODEL_BASELINE else float(np.mean(improvement > 0) * 100.0)),
                "avg_support_count": float(seg["support_count"].mean()),
                "avg_credibility_weight": float(seg["credibility_weight"].mean()),
            }
            if model in ZONE_MODELS and segment_col in (None, "candidate_zone", "service_category"):
                low, _ = sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
                record["validation_status"] = classify_zone_status(
                    eval_obs=int(len(seg)), avg_support=float(seg["support_count"].mean()),
                    mae_improvement_pct=mae_improvement_pct, pct_splits_improved=_pct_splits_improved(seg, model),
                    bootstrap_ci_low=low)
            else:
                record["validation_status"] = STATUS_PROVISIONAL if model in ZONE_MODELS else "n/a"
            rows.append(record)
    return pd.DataFrame(rows)


def _support_table(residuals: pd.DataFrame, candidate: str) -> pd.DataFrame:
    rows = []
    for zone, seg in residuals.groupby("candidate_zone"):
        eval_obs = int(len(seg))
        avg_support = float(seg["support_count"].mean())
        rows.append({
            "candidate": candidate, "candidate_zone": zone, "eval_observations": eval_obs,
            "avg_train_support": avg_support, "max_train_support": int(seg["support_count"].max()),
            "avg_credibility_weight": float(seg["credibility_weight"].mean()),
            "pct_rows_zone_selected": float(seg["selected"].mean() * 100.0),
            "sparsity_flag": ("sparse" if avg_support < sv.MIN_TRAIN_SUPPORT else "adequate"),
        })
    return pd.DataFrame(rows).sort_values("avg_train_support", ascending=False).reset_index(drop=True)


def _paired(residuals: pd.DataFrame, config: sv.ValidationConfig) -> dict[str, dict[str, float]]:
    baseline_abs = residuals[f"abs_error_{MODEL_BASELINE}"].to_numpy()
    out: dict[str, dict[str, float]] = {}
    for model in ZONE_MODELS:
        model_abs = residuals[f"abs_error_{model}"].to_numpy()
        improvement = baseline_abs - model_abs
        paired = sv.compute_paired_improvement(baseline_abs, model_abs)
        low, high = sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
        out[model] = {**paired, "bootstrap_ci_low": low, "bootstrap_ci_high": high,
                      "baseline_mae": float(np.mean(baseline_abs)), "model_mae": float(np.mean(model_abs)),
                      "mae_improvement_pct": ((float(np.mean(baseline_abs)) - float(np.mean(model_abs))) / float(np.mean(baseline_abs)) * 100.0) if np.mean(baseline_abs) > 0 else float("nan")}
    return out


def compare_candidates(
    df: pd.DataFrame, config: sv.ValidationConfig, include_diagnostic: bool = True,
    cost_col: str = "amount", category_col: str = "service_category", zip_col: str = "zip_code",
) -> dict[str, CandidateResult]:
    """Evaluate every candidate vocabulary on the same data/splits."""
    results: dict[str, CandidateResult] = {}
    cluster_map = None
    candidates = [CANDIDATE_A, CANDIDATE_B, CANDIDATE_C]
    if include_diagnostic:
        try:
            features = build_zip_summary_features(df, zip_col=zip_col, cost_col=cost_col)
            cluster_map = assign_diagnostic_clusters(features)
            if cluster_map:
                candidates.append(CANDIDATE_D)
        except Exception:
            cluster_map = None
    for candidate in candidates:
        results[candidate] = evaluate_zone_candidate(
            df, candidate, config, cost_col=cost_col, category_col=category_col, zip_col=zip_col,
            cluster_map=cluster_map if candidate == CANDIDATE_D else None)
    return results


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def _candidate_overall(result: CandidateResult, config: sv.ValidationConfig) -> dict[str, Any]:
    primary = result.paired[MODEL_ZONE_CRED]
    pct_splits = _pct_splits_improved(result.residuals, MODEL_ZONE_CRED)
    status = classify_zone_status(
        eval_obs=int(len(result.residuals)),
        avg_support=float(result.residuals["support_count"].mean()),
        mae_improvement_pct=primary["mae_improvement_pct"],
        pct_splits_improved=pct_splits,
        bootstrap_ci_low=primary["bootstrap_ci_low"],
    )
    return {
        "candidate": result.candidate,
        "credibility_mae": primary["model_mae"],
        "baseline_mae": primary["baseline_mae"],
        "improvement_pct": primary["mae_improvement_pct"],
        "mean_improvement": primary["mean_improvement"],
        "pct_rows_improved": primary["pct_rows_improved"],
        "pct_splits_improved": pct_splits,
        "ci_low": primary["bootstrap_ci_low"],
        "ci_high": primary["bootstrap_ci_high"],
        "overall_status": status,
        "n_zones": int(result.residuals["candidate_zone"].nunique()),
    }


def _md_table(df: pd.DataFrame, columns: list[str], floatfmt: int = 2) -> str:
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, sep]
    for _, row in df[columns].iterrows():
        cells = []
        for value in (row[c] for c in columns):
            if isinstance(value, float):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_zone_candidate_reports(
    results: dict[str, CandidateResult], output_dir: str | Path, config: sv.ValidationConfig,
    run_command: str = "", prefix: str = "",
) -> dict[str, Path]:
    """Write the five zone-candidate reports. Returns {name: path}.

    ``prefix`` (e.g. ``"refined_"``) is prepended to every output filename so the
    same writer can produce a parallel report set (used by the refined-category
    zone rerun) without duplicating writer logic.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    metrics = pd.concat([r.per_split for r in results.values()], ignore_index=True)
    by_category = pd.concat([r.by_category for r in results.values()], ignore_index=True)
    by_zone = pd.concat([r.by_zone for r in results.values()], ignore_index=True)
    support = pd.concat([r.support for r in results.values()], ignore_index=True)

    paths = {
        "metrics": out / f"{prefix}zone_candidate_metrics.csv",
        "by_category": out / f"{prefix}zone_candidate_by_category.csv",
        "by_zone": out / f"{prefix}zone_candidate_by_zone.csv",
        "support_counts": out / f"{prefix}zone_candidate_support_counts.csv",
    }
    metrics.to_csv(paths["metrics"], index=False)
    by_category.to_csv(paths["by_category"], index=False)
    by_zone.to_csv(paths["by_zone"], index=False)
    support.to_csv(paths["support_counts"], index=False)
    paths["summary"] = _write_zone_summary(results, out, config, run_command, prefix=prefix)
    return paths


def _write_zone_summary(results: dict[str, CandidateResult], out: Path, config: sv.ValidationConfig, run_command: str, prefix: str = "") -> Path:
    overalls = [_candidate_overall(r, config) for r in results.values()]
    overall_df = pd.DataFrame(overalls)
    best = overall_df.sort_values("credibility_mae").iloc[0]
    baseline_mae = float(overall_df["baseline_mae"].iloc[0])

    beat_5pct = overall_df[overall_df["improvement_pct"] >= sv.MIN_MAE_IMPROVEMENT_PCT]
    improved_70 = overall_df[overall_df["pct_splits_improved"] >= sv.MIN_PCT_SPLITS_IMPROVED]
    ci_above_zero = overall_df[overall_df["ci_low"] > 0]
    promising = overall_df[overall_df["overall_status"] == STATUS_PROMISING]

    # adequate vs sparse zones across candidates
    support_all = pd.concat([r.support for r in results.values()], ignore_index=True)
    adequate = support_all[support_all["sparsity_flag"] == "adequate"]
    sparse = support_all[support_all["sparsity_flag"] == "sparse"]

    q1 = f"**{best['candidate']}** (lowest credibility-weighted MAE ${best['credibility_mae']:,.2f} vs baseline ${baseline_mae:,.2f})."
    q2 = ("Yes: " + ", ".join(beat_5pct["candidate"])) if not beat_5pct.empty else "No candidate beat the service-category baseline by >=5%."
    q3 = ("Yes: " + ", ".join(improved_70["candidate"])) if not improved_70.empty else "No candidate improved in >=70% of repeated splits."
    q4 = ("Yes: " + ", ".join(ci_above_zero["candidate"])) if not ci_above_zero.empty else "No candidate had a bootstrap 95% CI above zero."
    q5 = (", ".join(f"{r['candidate']}/{r['candidate_zone']} (avg support {r['avg_train_support']:.0f})"
                    for _, r in adequate.iterrows()) if not adequate.empty else "None met the >=25 average training-support bar.")
    q6 = (", ".join(f"{r['candidate']}/{r['candidate_zone']}" for _, r in sparse.iterrows()) if not sparse.empty else "None.")
    promote = (not promising.empty) and (not ci_above_zero.empty)
    q7 = ("A candidate meets the statistical screen and may be advanced to **human review** (still not validated): "
          + ", ".join(promising["candidate"])) if promote else \
         "No. No candidate meets the conservative promotion criteria; all remain provisional."
    q8 = ("ADR 0002 should remain **Option A (keep both vocabularies, document)** for now — convergence is not "
          "statistically justified." if not promote else
          "ADR 0002 may move toward convergence **pending human review** of the flagged candidate; do not auto-promote.")

    cmp_cols = ["candidate", "credibility_mae", "baseline_mae", "improvement_pct",
                "pct_rows_improved", "pct_splits_improved", "ci_low", "ci_high", "overall_status"]
    cluster_note = ("\n- Candidate D (diagnostic clusters) is **experimental**: clusters are defined on the full input "
                    "as a fixed diagnostic vocabulary (mild optimism), are never canonical, and never touch the demo."
                    if CANDIDATE_D in results else "")

    content = f"""# ZIP -> Zone Vocabulary Candidate Evaluation — Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k={config.k}) · no zone is validated here._

## Purpose

Before converging the two existing ZIP -> zone vocabularies, this study measures
whether **any** candidate vocabulary reduces out-of-sample rehab-cost prediction
error versus the conservative **service-category median baseline**, using
{config.n_splits} repeated {int((1-config.test_size)*100)}/{int(config.test_size*100)} splits
(seed {config.seed}). MAE is primary (costs are right-skewed). No existing zone
mapping, estimator, resolver, or demo was changed.

## Candidates compared

- **{CANDIDATE_A}** — existing provisional four-zone set (`assign_zip_to_initial_zone`).
- **{CANDIDATE_B}** — existing coarse static vocabulary (`assign_regional_cost_zone`).
- **{CANDIDATE_C}** — revised human-designed market zones (experimental; real ZIPs only).
- **{CANDIDATE_D}** — diagnostic clusters (experimental, non-canonical){' — included' if CANDIDATE_D in results else ' — not run'}.

Each candidate is evaluated with two geographic models against the shared
service-category baseline: `{MODEL_ZONE}` (category+zone grouped median with
fallback) and `{MODEL_ZONE_CRED}` (credibility-weighted blend, `w=n/(n+{config.k})`).

## Candidate comparison (credibility-weighted zone model, pooled)

{_md_table(overall_df, cmp_cols)}

## Key questions

1. **Best candidate overall?** {q1}
2. **Beat the baseline by >=5%?** {q2}
3. **Improved in >=70% of splits?** {q3}
4. **Bootstrap 95% CI above zero?** {q4}
5. **Zones/categories with enough support (avg training support >= {sv.MIN_TRAIN_SUPPORT})?** {q5}
6. **Too sparse?** {q6}
7. **Promote any vocabulary?** {q7}
8. **Keep ADR 0002 as Option A?** {q8}

## Conservative recommendation

{q7}

{q8}{cluster_note}

## Validation statuses used

`provisional`, `statistically_promising_pending_review`, `insufficient_support`,
`underperforms_baseline`. No status of *validated* is ever emitted automatically;
promotion to validated requires human review (documented separately).

## Limitations

- Single market (Sarasota/Manatee/Charlotte) and a single year (K5 2023); 7 ZIPs in the data.
- ZIP x category cells are sparse; medians are stable but thin, so geographic lift is hard to detect.
- Credibility `k={config.k}` is an **engineering prior**, not a learned actuarial parameter.
- This compares prediction error only; it is not a causal cost-driver analysis and promotes no zone.

---

_Run command:_ `{run_command or 'python scripts/evaluate_zone_candidates.py'}`
"""
    path = out / f"{prefix}zone_candidate_evaluation_summary.md"
    path.write_text(content)
    return path


def run_and_write_zone_study(
    path: str | Path, config: sv.ValidationConfig, output_dir: str | Path,
    include_diagnostic: bool = True, run_command: str = "",
) -> dict[str, Path]:
    """End-to-end: load cleaned transactions -> compare candidates -> write reports."""
    df = sv.load_validation_transactions(path)
    mapping = sv.infer_column_mapping(df)
    results = compare_candidates(df, config, include_diagnostic=include_diagnostic,
                                 cost_col=mapping.cost, category_col=mapping.category)
    return write_zone_candidate_reports(results, output_dir, config, run_command=run_command)

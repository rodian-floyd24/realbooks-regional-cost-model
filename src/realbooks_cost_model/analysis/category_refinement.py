"""Additive category-refinement & data-quality analysis (non-canonical).

Working hypothesis: geographic lift looks weak partly because broad categories
(``repairs_maintenance``, ``contractor_labor``) mix heterogeneous job types.
This module proposes a support-aware ``refined_service_category`` built **only
from fields known before cost is observed** (``service_category`` x
``sub_category``) and measures, out-of-sample, whether the refined baseline
reduces error versus the original service-category median baseline.

It is additive and changes no estimator, resolver, zone mapping, or demo. It
reuses the repo's existing validation primitives
(``evaluation.statistical_validation``) and the zone-candidate framework
(``geo.zone_design``) rather than duplicating them.

Privacy: only aggregate summaries, derived controlled labels, counts, and metrics
are produced. Raw ``notes`` (redacted in the cleaned data), vendor/customer/
property identifiers, and addresses are never analyzed for signal or exported.

Leakage guard: amount-derived buckets (``amount_severity_bucket``,
``job_scope_bucket``) are **diagnostic only** and never used in the predictive
refined baseline, since the amount is the target and is unknown at predict time.

Demo-safe framing: directional estimates, auditable MVP, provisional zones,
engineering prior (k), out-of-sample validation. Nothing here is "validated".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation import statistical_validation as sv

UNKNOWN = "unknown"

# Controlled refined-label vocabulary (derived from service_category x sub_category).
_REPAIRS_SUB = {
    "general_materials": "repairs_general_materials",
    "flooring_materials": "repairs_flooring_materials",
    "kitchen_bath_materials": "repairs_kitchen_bath_materials",
}
_CONTRACTOR_SUB = {
    "general_contractor": "labor_general_contractor",
    "handyman": "labor_handyman",
}
_UTILITIES_SUB = {
    "electric": "utilities_electric",
    "water": "utilities_water",
    "municipal": "utilities_municipal",
}

# Support thresholds for the ZIP gap analysis (per spec).
SUPPORT_GAP_BUCKETS = ("unusable(n<5)", "very_weak(5-9)", "weak_exploratory(10-24)",
                       "usable_caution(25-49)", "stronger(50+)")


# ---------------------------------------------------------------------------
# Heterogeneity & subcategory summaries
# ---------------------------------------------------------------------------
def identify_broad_categories(df: pd.DataFrame, min_count: int = 100,
                              category_col: str = "service_category") -> list[str]:
    """Categories with at least ``min_count`` rows (candidates for refinement)."""
    counts = df[category_col].astype("string").str.lower().value_counts()
    return [str(c) for c, n in counts.items() if n >= min_count]


def summarize_category_heterogeneity(df: pd.DataFrame, category_col: str = "service_category",
                                     amount_col: str = "amount") -> pd.DataFrame:
    """Per-category dispersion summary. High CV/IQR signals internal heterogeneity."""
    work = df.copy()
    work["_amt"] = pd.to_numeric(work[amount_col], errors="coerce")
    work = work[work["_amt"].notna()]
    rows = []
    for category, grp in work.groupby(work[category_col].astype("string").str.lower()):
        amt = grp["_amt"]
        mean = float(amt.mean())
        rows.append({
            "service_category": category,
            "n": int(len(grp)),
            "median_amount": float(amt.median()),
            "mean_amount": mean,
            "cv": float(amt.std() / mean) if mean else float("nan"),
            "iqr": float(amt.quantile(0.75) - amt.quantile(0.25)),
            "n_subcategories": int(grp.get("sub_category", pd.Series(dtype=object)).nunique()),
            "heterogeneity_flag": "high" if (mean and amt.std() / mean >= 1.0) else "moderate_or_low",
        })
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def summarize_existing_subcategories(df: pd.DataFrame, category_col: str = "service_category",
                                     sub_col: str = "sub_category", amount_col: str = "amount") -> pd.DataFrame:
    """Per (category, sub_category) counts and median cost — for taxonomy review."""
    work = df.copy()
    work["_amt"] = pd.to_numeric(work[amount_col], errors="coerce")
    work["_cat"] = work[category_col].astype("string").str.lower()
    work["_sub"] = work[sub_col].astype("string").str.lower() if sub_col in work.columns else pd.NA
    rows = []
    for (cat, sub), grp in work.dropna(subset=["_amt"]).groupby(["_cat", "_sub"], dropna=False):
        rows.append({"service_category": cat, "sub_category": (UNKNOWN if pd.isna(sub) else sub),
                     "n": int(len(grp)), "median_amount": float(grp["_amt"].median()),
                     "share_of_category": float("nan")})
    out = pd.DataFrame(rows)
    if not out.empty:
        totals = out.groupby("service_category")["n"].transform("sum")
        out["share_of_category"] = (out["n"] / totals * 100.0).round(1)
        out = out.sort_values(["service_category", "n"], ascending=[True, False]).reset_index(drop=True)
    return out


# ---------------------------------------------------------------------------
# Derived scope features (controlled labels; amount buckets are diagnostic-only)
# ---------------------------------------------------------------------------
def _labor_vs_materials(sub: str | float) -> str:
    if not isinstance(sub, str):
        return UNKNOWN
    s = sub.lower()
    if "material" in s:
        return "materials"
    if s in {"general_contractor", "handyman", "service", "roofing", "electrical", "hvac",
             "plumbing", "painting", "landscaping", "lawn_service", "closet_install", "water_treatment"}:
        return "labor"
    return UNKNOWN


def _trade_type(sub: str | float) -> str:
    if not isinstance(sub, str):
        return UNKNOWN
    s = sub.lower()
    trade_map = {"roofing": "roofing", "electrical": "electrical", "hvac": "hvac", "plumbing": "plumbing",
                 "painting": "painting", "landscaping": "landscaping", "lawn_service": "landscaping",
                 "flooring_materials": "flooring", "kitchen_bath_materials": "kitchen_bath"}
    if s in trade_map:
        return trade_map[s]
    if s in {"general_contractor", "handyman"}:
        return "general"
    if "material" in s:
        return "materials"
    return UNKNOWN


def _interior_or_exterior(sub: str | float) -> str:
    if not isinstance(sub, str):
        return UNKNOWN
    s = sub.lower()
    if s in {"flooring_materials", "kitchen_bath_materials", "closet_install"}:
        return "interior"
    if s in {"roofing", "landscaping", "lawn_service"}:
        return "exterior"
    return UNKNOWN


def infer_scope_features(df: pd.DataFrame, sub_col: str = "sub_category", amount_col: str = "amount",
                         category_col: str = "service_category") -> pd.DataFrame:
    """Attach controlled scope labels. Amount buckets are DIAGNOSTIC ONLY."""
    work = df.copy()
    sub = work[sub_col] if sub_col in work.columns else pd.Series([pd.NA] * len(work), index=work.index)
    work["has_subcategory"] = sub.notna()
    work["labor_vs_materials"] = sub.map(_labor_vs_materials)
    work["trade_type"] = sub.map(_trade_type)
    work["interior_or_exterior"] = sub.map(_interior_or_exterior)
    # No reliable signal in K5 2023 for these -> conservative unknown.
    work["emergency_or_standard"] = UNKNOWN
    cat = work[category_col].astype("string").str.lower()
    is_lawn = sub.astype("string").str.lower().eq("lawn_service").fillna(False)
    recurring = (cat.isin(["utilities"]).fillna(False) | is_lawn).to_numpy(dtype=bool)
    work["recurring_or_one_time"] = np.where(recurring, "recurring", UNKNOWN)
    # DIAGNOSTIC-ONLY amount buckets (never used in the predictive baseline).
    amt = pd.to_numeric(work[amount_col], errors="coerce")
    work["amount_severity_bucket"] = _diagnostic_amount_bucket(amt)
    work["job_scope_bucket"] = work["amount_severity_bucket"]
    return work


def _diagnostic_amount_bucket(amount: pd.Series) -> pd.Series:
    labels = ["minor", "standard", "major", "severe"]
    try:
        return pd.qcut(amount, q=4, labels=labels, duplicates="drop").astype("object").fillna(UNKNOWN)
    except ValueError:
        return pd.Series([UNKNOWN] * len(amount), index=amount.index)


# ---------------------------------------------------------------------------
# Refined category taxonomy (support-aware, prediction-time-safe)
# ---------------------------------------------------------------------------
def _base_refined_label(category: str, sub: str | float) -> str:
    s = sub.lower() if isinstance(sub, str) else ""
    if category == "repairs_maintenance":
        return _REPAIRS_SUB.get(s, "repairs_other")
    if category == "contractor_labor":
        return _CONTRACTOR_SUB.get(s, "labor_specialty_trade")
    if category == "utilities":
        return _UTILITIES_SUB.get(s, "utilities_other")
    return category


def propose_refined_category_labels(df: pd.DataFrame, category_col: str = "service_category",
                                    sub_col: str = "sub_category", min_support: int = 30) -> pd.Series:
    """Deterministic refined labels from category x sub_category, support-aware.

    Refined labels with fewer than ``min_support`` rows collapse back to the broad
    ``service_category`` so the taxonomy never introduces sparse labels. Uses only
    pre-observation fields (no amount), so it is safe for out-of-sample baselines.
    """
    cat = df[category_col].astype("string").str.lower()
    sub = df[sub_col] if sub_col in df.columns else pd.Series([pd.NA] * len(df), index=df.index)
    base = pd.Series([_base_refined_label(c, s) for c, s in zip(cat, sub)], index=df.index)
    counts = base.value_counts()
    sparse = {label for label, n in counts.items() if n < min_support}
    return pd.Series([cat.iloc[i] if base.iloc[i] in sparse else base.iloc[i] for i in range(len(base))],
                     index=df.index, name="refined_service_category")


def attach_refined_category(df: pd.DataFrame, min_support: int = 30) -> pd.DataFrame:
    out = df.copy()
    out["refined_service_category"] = propose_refined_category_labels(out, min_support=min_support)
    return out


# ---------------------------------------------------------------------------
# Refined vs original baseline evaluation (reuses statistical_validation)
# ---------------------------------------------------------------------------
@dataclass
class RefinementResult:
    per_split: pd.DataFrame
    overall: pd.DataFrame
    by_category: pd.DataFrame
    residuals: pd.DataFrame
    paired: dict[str, float]
    warnings: list[str] = field(default_factory=list)
    n_refined_labels: int = 0


MODEL_ORIGINAL = "original_service_category_median"
MODEL_REFINED = "refined_service_category_median"
MODEL_GLOBAL = "global_median"


def _prepare(df: pd.DataFrame, cost_col: str, category_col: str, refined_col: str, zip_col: str) -> pd.DataFrame:
    work = df.copy()
    work["_cost"] = pd.to_numeric(work[cost_col], errors="coerce")
    work["_orig"] = work[category_col].astype("string").str.lower()
    work["_refined"] = work[refined_col].astype("string").str.lower()
    work["_zip"] = work[zip_col].map(sv.normalize_zip) if zip_col in work.columns else pd.NA
    work = work[work["_cost"].notna() & (work["_cost"] >= 0) & work["_orig"].notna()].reset_index(drop=True)
    work["_row_index"] = np.arange(len(work))
    work["_category"] = work["_orig"]  # for stratified splitter reuse
    return work


def evaluate_refined_category_baseline(df: pd.DataFrame, config: sv.ValidationConfig,
                                       cost_col: str = "amount", category_col: str = "service_category",
                                       refined_col: str = "refined_service_category",
                                       zip_col: str = "zip_code") -> RefinementResult:
    """Repeated out-of-sample comparison: refined vs original category median."""
    work = _prepare(df, cost_col, category_col, refined_col, zip_col)
    splits, warnings = sv.make_repeated_splits(work, config.n_splits, config.test_size, config.seed)

    residual_frames, per_split_rows = [], []
    for split_id, (train_idx, test_idx) in enumerate(splits):
        train, test = work.iloc[train_idx], work.iloc[test_idx]
        global_median = float(train["_cost"].median())
        orig_med = train.groupby("_orig")["_cost"].median().to_dict()
        refined_med = train.groupby("_refined")["_cost"].median().to_dict()

        actual = test["_cost"].to_numpy(dtype=float)
        pred_orig = np.array([float(orig_med.get(c, global_median)) for c in test["_orig"]], dtype=float)
        pred_refined = np.array([float(refined_med.get(c, orig_med.get(o, global_median)))
                                 for c, o in zip(test["_refined"], test["_orig"])], dtype=float)
        preds = pd.DataFrame({
            "split_id": split_id, "row_index": test["_row_index"].to_numpy(),
            "zip_code": (test["_zip"].to_numpy() if "_zip" in test.columns else None),
            "service_category": test["_orig"].to_numpy(),
            "refined_service_category": test["_refined"].to_numpy(),
            "actual": actual,
            MODEL_GLOBAL: float(global_median),
            MODEL_ORIGINAL: pred_orig, MODEL_REFINED: pred_refined,
        })
        for model in (MODEL_GLOBAL, MODEL_ORIGINAL, MODEL_REFINED):
            preds[f"abs_error_{model}"] = np.abs(preds[model].to_numpy() - actual)
        preds["improvement_refined_vs_original"] = preds[f"abs_error_{MODEL_ORIGINAL}"] - preds[f"abs_error_{MODEL_REFINED}"]
        residual_frames.append(preds)

        baseline_abs = preds[f"abs_error_{MODEL_ORIGINAL}"].to_numpy()
        for model in (MODEL_GLOBAL, MODEL_ORIGINAL, MODEL_REFINED):
            m = sv.compute_metrics(actual, preds[model].to_numpy())
            row = {"split_id": split_id, "model_name": model, "n_test": m["n"],
                   **{k: m[k] for k in ("mae", "median_absolute_error", "rmse", "log_mae", "bias")}}
            if model == MODEL_ORIGINAL:
                row.update({"mean_improvement_vs_original": 0.0, "pct_improved_vs_original": float("nan"),
                            "bootstrap_ci_low": float("nan"), "bootstrap_ci_high": float("nan")})
            else:
                improvement = baseline_abs - preds[f"abs_error_{model}"].to_numpy()
                paired = sv.compute_paired_improvement(baseline_abs, preds[f"abs_error_{model}"].to_numpy())
                low, high = sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed + split_id)
                row.update({"mean_improvement_vs_original": paired["mean_improvement"],
                            "pct_improved_vs_original": paired["pct_rows_improved"],
                            "bootstrap_ci_low": low, "bootstrap_ci_high": high})
            per_split_rows.append(row)

    residuals = pd.concat(residual_frames, ignore_index=True)
    per_split = pd.DataFrame(per_split_rows)
    overall = _overall(residuals, config)
    by_category = _by_category(residuals)
    paired = _paired_overall(residuals, config)
    return RefinementResult(per_split, overall, by_category, residuals, paired, warnings,
                            n_refined_labels=int(work["_refined"].nunique()))


def _overall(residuals: pd.DataFrame, config: sv.ValidationConfig) -> pd.DataFrame:
    baseline_abs = residuals[f"abs_error_{MODEL_ORIGINAL}"].to_numpy()
    rows = []
    for model in (MODEL_GLOBAL, MODEL_ORIGINAL, MODEL_REFINED):
        model_abs = residuals[f"abs_error_{model}"].to_numpy()
        improvement = baseline_abs - model_abs
        rows.append({"model_name": model, "n_rows": int(len(residuals)),
                     "mae": float(np.mean(model_abs)), "median_absolute_error": float(np.median(model_abs)),
                     "rmse": float(np.sqrt(np.mean((residuals[model] - residuals["actual"]) ** 2))),
                     "mae_improvement_vs_original": (float("nan") if model == MODEL_ORIGINAL else float(np.mean(improvement))),
                     "pct_rows_improved_vs_original": (float("nan") if model == MODEL_ORIGINAL else float(np.mean(improvement > 0) * 100.0))})
    return pd.DataFrame(rows)


def _by_category(residuals: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cat, seg in residuals.groupby("service_category"):
        orig_mae = float(seg[f"abs_error_{MODEL_ORIGINAL}"].mean())
        refined_mae = float(seg[f"abs_error_{MODEL_REFINED}"].mean())
        improvement_pct = ((orig_mae - refined_mae) / orig_mae * 100.0) if orig_mae > 0 else float("nan")
        rows.append({"service_category": cat, "n_rows": int(len(seg)),
                     "original_mae": orig_mae, "refined_mae": refined_mae,
                     "mae_improvement_pct": improvement_pct,
                     "pct_rows_improved": float((seg["improvement_refined_vs_original"] > 0).mean() * 100.0),
                     "n_refined_labels": int(seg["refined_service_category"].nunique())})
    return pd.DataFrame(rows).sort_values("n_rows", ascending=False).reset_index(drop=True)


def _paired_overall(residuals: pd.DataFrame, config: sv.ValidationConfig) -> dict[str, float]:
    baseline_abs = residuals[f"abs_error_{MODEL_ORIGINAL}"].to_numpy()
    model_abs = residuals[f"abs_error_{MODEL_REFINED}"].to_numpy()
    improvement = baseline_abs - model_abs
    paired = sv.compute_paired_improvement(baseline_abs, model_abs)
    low, high = sv.bootstrap_mean_improvement(improvement, config.n_bootstrap, config.seed)
    orig_mae, refined_mae = float(np.mean(baseline_abs)), float(np.mean(model_abs))
    return {**paired, "bootstrap_ci_low": low, "bootstrap_ci_high": high,
            "original_mae": orig_mae, "refined_mae": refined_mae,
            "mae_improvement_pct": ((orig_mae - refined_mae) / orig_mae * 100.0) if orig_mae > 0 else float("nan")}


def compare_original_vs_refined_baseline(df: pd.DataFrame, config: sv.ValidationConfig,
                                         min_support: int = 30, **cols: str) -> RefinementResult:
    """Attach refined labels then evaluate refined vs original baseline."""
    refined = attach_refined_category(df, min_support=min_support)
    return evaluate_refined_category_baseline(refined, config, **cols)


# ---------------------------------------------------------------------------
# ZIP support-gap analysis
# ---------------------------------------------------------------------------
def support_gap_bucket(n: int) -> str:
    if n < 5:
        return SUPPORT_GAP_BUCKETS[0]
    if n < 10:
        return SUPPORT_GAP_BUCKETS[1]
    if n < 25:
        return SUPPORT_GAP_BUCKETS[2]
    if n < 50:
        return SUPPORT_GAP_BUCKETS[3]
    return SUPPORT_GAP_BUCKETS[4]


def zip_support_gap_table(df: pd.DataFrame, zip_col: str = "zip_code",
                          category_col: str = "service_category",
                          refined_col: str | None = "refined_service_category") -> pd.DataFrame:
    """Long table of (zip[, category]) support counts and gap buckets."""
    work = df.copy()
    work["_zip"] = work[zip_col].map(sv.normalize_zip)
    work = work[work["_zip"].notna()]
    rows = []
    for zip_code, grp in work.groupby("_zip"):
        rows.append({"zip_code": zip_code, "grouping": "zip", "label": zip_code,
                     "n": int(len(grp)), "support_bucket": support_gap_bucket(len(grp))})
    for (zip_code, cat), grp in work.groupby(["_zip", work[category_col].astype("string").str.lower()]):
        rows.append({"zip_code": zip_code, "grouping": "zip_x_service_category", "label": f"{zip_code} | {cat}",
                     "n": int(len(grp)), "support_bucket": support_gap_bucket(len(grp))})
    if refined_col and refined_col in work.columns:
        for (zip_code, cat), grp in work.groupby(["_zip", work[refined_col].astype("string").str.lower()]):
            rows.append({"zip_code": zip_code, "grouping": "zip_x_refined_category", "label": f"{zip_code} | {cat}",
                         "n": int(len(grp)), "support_bucket": support_gap_bucket(len(grp))})
    return pd.DataFrame(rows).sort_values(["grouping", "n"], ascending=[True, False]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Report writers (aggregate-only; no private raw transaction details)
# ---------------------------------------------------------------------------
# Privacy: residual export carries only derived labels, counts, and metrics.
RESIDUAL_OUTPUT_COLUMNS = [
    "split_id", "row_index", "zip_code", "service_category", "refined_service_category", "actual",
    "original_service_category_median", "refined_service_category_median",
    "abs_error_original_service_category_median", "abs_error_refined_service_category_median",
    "improvement_refined_vs_original",
]
_FORBIDDEN_EXPORT_SUBSTRINGS = ("notes", "vendor", "property_id", "customer", "address", "invoice", "observation_id")


def _md_table(df: pd.DataFrame, columns: list[str], floatfmt: int = 2, max_rows: int | None = None) -> str:
    view = df[columns] if max_rows is None else df[columns].head(max_rows)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for _, row in view.iterrows():
        cells = []
        for value in (row[c] for c in columns):
            if isinstance(value, float):
                cells.append("n/a" if not np.isfinite(value) else f"{value:,.{floatfmt}f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_residual_output(residuals: pd.DataFrame) -> pd.DataFrame:
    """Privacy-safe residual frame with only the allowed columns."""
    out = residuals.copy()
    for column in RESIDUAL_OUTPUT_COLUMNS:
        if column not in out.columns:
            out[column] = None
    # Hard guard: never emit any column whose name looks like private detail.
    safe = [c for c in RESIDUAL_OUTPUT_COLUMNS if not any(tok in c.lower() for tok in _FORBIDDEN_EXPORT_SUBSTRINGS)]
    return out[safe]


def write_category_refinement_csvs(result: RefinementResult, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "metrics": out / "category_refinement_metrics.csv",
        "by_category": out / "category_refinement_by_category.csv",
        "residuals": out / "category_refinement_residuals.csv",
    }
    result.per_split.to_csv(paths["metrics"], index=False)
    result.by_category.to_csv(paths["by_category"], index=False)
    build_residual_output(result.residuals).to_csv(paths["residuals"], index=False)
    return paths


def write_job_scope_feature_dictionary(df_with_scope: pd.DataFrame, output_dir: str | Path) -> Path:
    """Conservative feature dictionary: source, allowed values, missingness, privacy, modeling status."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    def miss(col: str) -> str:
        if col not in df_with_scope.columns:
            return "n/a"
        series = df_with_scope[col]
        if series.dtype == object or str(series.dtype).startswith("string"):
            missing = series.isna() | (series.astype("string").str.lower() == UNKNOWN)
        else:
            missing = series.isna()
        return f"{missing.mean() * 100:.1f}%"

    rows = [
        ("refined_service_category", "service_category + sub_category", "controlled labels", miss("refined_service_category"), "low", "candidate baseline (predictive)"),
        ("labor_vs_materials", "sub_category", "labor / materials / unknown", miss("labor_vs_materials"), "low", "candidate feature (predictive)"),
        ("trade_type", "sub_category", "roofing/electrical/hvac/plumbing/painting/landscaping/flooring/kitchen_bath/general/materials/unknown", miss("trade_type"), "low", "candidate feature (predictive)"),
        ("interior_or_exterior", "sub_category", "interior / exterior / unknown", miss("interior_or_exterior"), "low", "diagnostic only (mostly unknown)"),
        ("recurring_or_one_time", "service_category/sub_category", "recurring / unknown", miss("recurring_or_one_time"), "low", "diagnostic only"),
        ("emergency_or_standard", "(none available)", "unknown", "100.0%", "low", "not modeled (no signal in K5 2023)"),
        ("amount_severity_bucket", "amount (target-derived)", "minor/standard/major/severe/unknown", miss("amount_severity_bucket"), "low", "DIAGNOSTIC ONLY — leakage risk, never predictive"),
        ("job_scope_bucket", "amount (target-derived)", "minor/standard/major/severe/unknown", miss("job_scope_bucket"), "low", "DIAGNOSTIC ONLY — leakage risk, never predictive"),
        ("has_subcategory", "sub_category", "true / false", miss("has_subcategory"), "low", "candidate feature"),
        ("property_type", "property_type", "single_family (constant in K5 2023)", "0.0%", "low", "excluded — zero variance"),
        ("cost_unit", "cost_unit", "total_project (constant in K5 2023)", "0.0%", "low", "excluded — zero variance"),
        ("project_id", "project_id", "(all null in K5 2023)", "100.0%", "medium (identifier)", "excluded — unavailable + identifier"),
        ("notes", "notes", "[REDACTED_FOR_PRIVACY] (constant)", "n/a", "high (raw text)", "excluded — redacted, never analyzed/exported"),
    ]
    table = pd.DataFrame(rows, columns=["feature", "source", "allowed_values", "missingness_or_unknown", "privacy_risk", "modeling_status"])
    content = f"""# Job-Scope Feature Dictionary

_Auditable MVP · directional estimates · derived controlled labels only. No raw
transaction text, vendor/customer/property identifiers, or addresses are used or
exported._

This dictionary defines candidate job-scope features for future, more granular
validation. **Key finding for K5 2023:** the only usable structuring signal is
`sub_category`; `cost_unit`, `property_type`, and `source_type` are constant,
`project_id` is entirely null, and `notes` is fully redacted — so genuine
job-scope variables are a **data-collection priority**, not yet available.

{_md_table(table, list(table.columns))}

## Categories of fields

- **Safe structured fields (predictive):** `refined_service_category`, `labor_vs_materials`, `trade_type`, `has_subcategory`.
- **Diagnostic-only (never predictive — target leakage):** `amount_severity_bucket`, `job_scope_bucket`.
- **Not safe to export:** `notes` (redacted raw text), `vendor_id`, `property_id`, `observation_id` — excluded from all reports.
- **Excluded from modeling:** constant fields (`cost_unit`, `property_type`, `source_type`) and unavailable fields (`project_id`).
"""
    path = out / "job_scope_feature_dictionary.md"
    path.write_text(content)
    return path


def write_zip_support_gap_reports(gap_df: pd.DataFrame, output_dir: str | Path) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "zip_support_gap_analysis.csv"
    gap_df.to_csv(csv_path, index=False)

    by_zip = gap_df[gap_df["grouping"] == "zip"].sort_values("n", ascending=False)
    zc = gap_df[gap_df["grouping"] == "zip_x_service_category"]
    sparse_cells = zc[zc["support_bucket"].isin([SUPPORT_GAP_BUCKETS[0], SUPPORT_GAP_BUCKETS[1]])]
    low_zips = by_zip[by_zip["support_bucket"].isin([SUPPORT_GAP_BUCKETS[0], SUPPORT_GAP_BUCKETS[1], SUPPORT_GAP_BUCKETS[2]])]

    content = f"""# ZIP Support-Gap Analysis

_Auditable MVP · out-of-sample readiness · provisional zones. Identifies where
**more transactions are needed** before geography can be validated. Aggregate
counts only._

## Support thresholds

`{SUPPORT_GAP_BUCKETS[0]}` unusable · `{SUPPORT_GAP_BUCKETS[1]}` · `{SUPPORT_GAP_BUCKETS[2]}` · `{SUPPORT_GAP_BUCKETS[3]}` · `{SUPPORT_GAP_BUCKETS[4]}`.

## Transactions by ZIP

{_md_table(by_zip, ["zip_code", "n", "support_bucket"])}

## Sparse ZIP x service-category cells (n < 10)

{_md_table(sparse_cells, ["label", "n", "support_bucket"], max_rows=40) if not sparse_cells.empty else "None below n=10."}

## Recommended data-collection priorities

- ZIPs with weak or no representation (raise these first): {', '.join(low_zips['zip_code'].tolist()) or 'none flagged'}.
- Categories with poor geographic coverage appear as many sparse `zip x category` cells above.
- **More transactions are needed across underrepresented ZIPs before geography can be promoted.** Until then, the service-category baseline remains the conservative method and zones stay provisional.
"""
    md_path = out / "zip_support_gap_analysis.md"
    md_path.write_text(content)
    return {"csv": csv_path, "md": md_path}


def choose_refinement_case(result: RefinementResult, refined_zone_info: dict[str, Any] | None) -> tuple[str, str]:
    """Conservative Case A/B/C verdict integrating refinement + geography."""
    paired = result.paired
    refined_improves = bool(paired["mae_improvement_pct"] > 0 and paired["bootstrap_ci_low"] > 0)
    zone_passes = bool(refined_zone_info and refined_zone_info.get("any_candidate_promising"))
    zone_more_promising = bool(refined_zone_info and refined_zone_info.get("best_improvement_pct", -1) > 0)

    if refined_improves and zone_passes:
        return ("C", "Refined categories improve out-of-sample prediction and a zone candidate now passes the "
                "statistical screens. Recommend reopening ADR 0002 for human review and team sign-off — but do "
                "not auto-promote Candidate C.")
    if refined_improves and zone_more_promising:
        return ("B", "Refined categories improve out-of-sample prediction and a zone candidate looks marginally "
                "better under refined categories, but still fails the promotion criteria. Keep tracking Candidate C "
                "(the designated leading experimental vocabulary) and re-run as more data arrives. ADR 0002 remains "
                "Option A.")
    return ("A", "Refined categories are the higher-value lever; geography still does not clear the bar. Prioritize "
            "taxonomy/scope quality and more transactions before any zone convergence. ADR 0002 remains Option A.")


def _refined_label_support(residuals: pd.DataFrame) -> pd.DataFrame:
    """Dataset support per refined label (unique held-out rows across splits)."""
    counts = residuals.groupby("refined_service_category")["row_index"].nunique().reset_index(name="dataset_support")
    counts["support_flag"] = np.where(counts["dataset_support"] >= sv.MIN_TRAIN_SUPPORT, "adequate", "sparse")
    return counts.sort_values("dataset_support", ascending=False).reset_index(drop=True)


def write_category_refinement_summary(
    result: RefinementResult, heterogeneity: pd.DataFrame, subcategories: pd.DataFrame,
    broad_categories: list[str], output_dir: str | Path, config: sv.ValidationConfig,
    refined_zone_info: dict[str, Any] | None = None, run_command: str = "",
) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paired = result.paired
    case, conclusion = choose_refinement_case(result, refined_zone_info)
    support = _refined_label_support(result.residuals)
    adequate = support[support["support_flag"] == "adequate"]["refined_service_category"].tolist()
    sparse = support[support["support_flag"] == "sparse"]["refined_service_category"].tolist()

    broad_hetero = heterogeneity[heterogeneity["service_category"].isin(broad_categories)]
    heterogeneous = broad_hetero[broad_hetero["heterogeneity_flag"] == "high"]["service_category"].tolist()

    refined_supported = paired["bootstrap_ci_low"] > 0
    q2_q3 = (f"Refined (sub-category-based) MAE ${paired['refined_mae']:,.2f} vs original "
             f"${paired['original_mae']:,.2f} ({paired['mae_improvement_pct']:.2f}% improvement); "
             f"bootstrap 95% CI [{paired['bootstrap_ci_low']:,.2f}, {paired['bootstrap_ci_high']:,.2f}] — "
             + ("supported (CI above zero)." if refined_supported else "inconclusive (CI includes zero)."))

    if refined_zone_info:
        q6 = (f"Best refined-category zone candidate: {refined_zone_info.get('best_candidate', 'n/a')} "
              f"({refined_zone_info.get('best_improvement_pct', float('nan')):.2f}% vs refined baseline); "
              + ("a candidate meets the screen — human review needed." if refined_zone_info.get("any_candidate_promising")
                 else "still no candidate meets promotion criteria."))
        q7 = ("Geography looks " + ("somewhat more" if refined_zone_info.get("best_improvement_pct", -1) > 0 else "no more")
              + " useful after controlling for refined category, but remains within noise.")
    else:
        q6 = "Zone re-run was not performed (refined categories did not materially improve prediction)."
        q7 = "Not re-evaluated; geography remains provisional under the original categories."

    overall_cols = ["model_name", "mae", "median_absolute_error", "rmse",
                    "mae_improvement_vs_original", "pct_rows_improved_vs_original"]
    cat_cols = ["service_category", "n_rows", "original_mae", "refined_mae", "mae_improvement_pct",
                "pct_rows_improved", "n_refined_labels"]

    content = f"""# Category Refinement — Out-of-Sample Evaluation Summary

_Auditable MVP · out-of-sample validation · directional estimates · provisional zones · engineering prior (k={config.k}) · nothing here is validated._

## Executive summary

**Conclusion (Case {case}): {conclusion}**

This study tests whether a support-aware **refined service category** (built only
from `service_category` x `sub_category`, known before cost is observed) reduces
out-of-sample MAE versus the original service-category median baseline, using
{config.n_splits} repeated {int((1-config.test_size)*100)}/{int(config.test_size*100)}
splits (seed {config.seed}). No estimator, resolver, zone mapping, or demo was changed.
Candidate C remains **experimental and non-canonical**.

## Key questions

1. **Which broad categories are internally heterogeneous?** {', '.join(heterogeneous) if heterogeneous else 'None flagged as high-CV among the broad categories.'}
2. **Does `sub_category` improve prediction?** {q2_q3}
3. **Do refined categories reduce out-of-sample MAE?** {'Yes, and it is statistically supported.' if refined_supported else 'Directionally ' + ('yes' if paired['mae_improvement_pct'] > 0 else 'no') + ', but not statistically supported (CI includes zero).'}
4. **Which refined categories have enough support (>= {sv.MIN_TRAIN_SUPPORT})?** {', '.join(adequate) if adequate else 'None met the bar.'}
5. **Which refined categories are too sparse?** {', '.join(sparse) if sparse else 'None.'}
6. **Does Candidate C perform better after refinement?** {q6}
7. **Does geography become more useful after controlling for refined category?** {q7}
8. **Is convergence still unjustified / reopen ADR 0002?** {conclusion}

## Category heterogeneity (broad categories)

{_md_table(broad_hetero, ['service_category', 'n', 'median_amount', 'cv', 'iqr', 'n_subcategories', 'heterogeneity_flag'])}

## Overall results (refined vs original baseline)

{_md_table(result.overall, overall_cols)}

Paired refined-vs-original: mean per-row MAE improvement ${paired['mean_improvement']:,.2f}
(median ${paired['median_improvement']:,.2f}); {paired['pct_rows_improved']:.1f}% of rows improved;
bootstrap 95% CI [{paired['bootstrap_ci_low']:,.2f}, {paired['bootstrap_ci_high']:,.2f}].

## By original category (where refinement helps)

{_md_table(result.by_category, cat_cols)}

## Refined-label support

{_md_table(support, ['refined_service_category', 'dataset_support', 'support_flag'])}

## Limitations

- Single market (Sarasota/Manatee/Charlotte), single year (K5 2023), 7 ZIPs; sparse cells limit power.
- The only usable structuring signal is `sub_category`; `cost_unit`/`property_type` are constant, `project_id` null, `notes` redacted — real job-scope variables must be **collected** (see `job_scope_feature_dictionary.md`).
- Amount-derived buckets are diagnostic only (never predictive) to avoid target leakage.
- `k={config.k}` is an engineering prior; this measures prediction error only and promotes no category or zone.

## Next data-collection priorities

1. Capture genuine job-scope fields (scope size, labor/materials split, emergency flag) — currently unavailable.
2. Raise transaction counts in underrepresented ZIPs (see `zip_support_gap_analysis.md`).
3. Re-run this study and the zone-candidate study as the dataset becomes more granular.

---

_Run command:_ `{run_command or 'python scripts/evaluate_category_refinement.py'}`
"""
    path = out / "category_refinement_summary.md"
    path.write_text(content)
    return path

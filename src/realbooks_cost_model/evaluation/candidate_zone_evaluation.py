"""Evaluate candidate pricing zones for category-specific promotion decisions."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation.geography_resolution_evaluation import (
    evaluate_geography_models,
)
from realbooks_cost_model.geo.candidate_pricing_zones import (
    assign_candidate_pricing_zone,
    get_local_candidate_pricing_zones,
)
from realbooks_cost_model.geo.zone_promotion_policy import (
    ZonePromotionThresholds,
    evaluate_zone_promotion_eligibility,
    explain_promotion_decision,
)
from realbooks_cost_model.geo.zone_validation_result import ZoneValidationResult


@dataclass(frozen=True)
class CandidateZoneEvaluationReport:
    """Versioned candidate-zone evaluation report."""

    candidate_zone_version: str
    evaluation_version: str
    dataset_version: str
    conclusion: str
    validation_results: pd.DataFrame
    baseline_metrics: pd.DataFrame
    fallback_distribution: pd.DataFrame
    grouped_validation_results: pd.DataFrame
    vendor_diagnostics: pd.DataFrame
    temporal_diagnostics: pd.DataFrame
    limitations: tuple[str, ...]
    recommended_next_steps: tuple[str, ...]


def evaluate_candidate_pricing_zones(
    df: pd.DataFrame,
    *,
    dataset_version: str = "unknown",
    candidate_zone_version: str = "sarasota_market_v0_1",
    evaluation_version: str = "candidate_zone_eval_v0_1",
    thresholds: ZonePromotionThresholds = ZonePromotionThresholds(),
) -> CandidateZoneEvaluationReport:
    """Evaluate candidate zones by service category and optional subcategory."""
    work = _prepare(df)
    limitations = _limitations(work)
    baseline = evaluate_geography_models(work, min_support=thresholds.min_zone_service_transactions)
    validation_rows: list[dict[str, Any]] = []
    zones = {zone.zone_id: zone for zone in get_local_candidate_pricing_zones()}
    for (zone_id, service, subcategory), segment in work.dropna(subset=["candidate_pricing_zone"]).groupby(
        ["candidate_pricing_zone", "service_category", "subcategory"], dropna=False
    ):
        zone = zones.get(str(zone_id))
        zone_name = zone.zone_name if zone is not None else str(zone_id)
        result = _evaluate_segment(
            work,
            segment,
            str(zone_id),
            zone_name,
            str(service),
            None if pd.isna(subcategory) else str(subcategory),
            thresholds,
            candidate_zone_version,
            evaluation_version,
        )
        validation_rows.append(result.to_dict())
    validation_results = pd.DataFrame(validation_rows)
    grouped = _grouped_validation_results(work)
    vendor = _vendor_diagnostics(work)
    temporal = _temporal_diagnostics(work)
    conclusion = _conclusion(validation_results, baseline.candidate_zone_answer)
    return CandidateZoneEvaluationReport(
        candidate_zone_version=candidate_zone_version,
        evaluation_version=evaluation_version,
        dataset_version=dataset_version,
        conclusion=conclusion,
        validation_results=validation_results,
        baseline_metrics=baseline.metrics,
        fallback_distribution=baseline.fallback_distribution,
        grouped_validation_results=grouped,
        vendor_diagnostics=vendor,
        temporal_diagnostics=temporal,
        limitations=tuple([*baseline.limitations, *limitations]),
        recommended_next_steps=(
            "Collect more transactions by zone-service pair.",
            "Record vendor, property/job, date, and scope fields consistently.",
            "Re-run grouped and temporal validation before promotion.",
        ),
    )


def write_candidate_zone_report(
    report: CandidateZoneEvaluationReport,
    output_dir: str | Path = "reports/geography",
) -> dict[str, Path]:
    """Write markdown and JSON candidate-zone validation reports."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{report.candidate_zone_version}_validation"
    md_path = out / f"{stem}.md"
    json_path = out / f"{stem}.json"
    md_path.write_text(_render_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(_report_json(report), indent=2), encoding="utf-8")
    return {"markdown": md_path, "json": json_path}


def _evaluate_segment(
    all_rows: pd.DataFrame,
    segment: pd.DataFrame,
    zone_id: str,
    zone_name: str,
    service_category: str,
    subcategory: str | None,
    thresholds: ZonePromotionThresholds,
    candidate_zone_version: str,
    evaluation_version: str,
) -> ZoneValidationResult:
    support = int(len(segment))
    vendor_col = _first_present(segment, ("vendor_id", "vendor_name", "vendor"))
    property_col = _first_present(segment, ("property_id", "job_id", "project_id", "property_address"))
    vendor_count = int(segment[vendor_col].nunique()) if vendor_col else 0
    property_count = int(segment[property_col].nunique()) if property_col else 0
    top_vendor_share = _top_share(segment[vendor_col]) if vendor_col else None
    date_min, date_max, time_span_months = _date_span(segment)
    baseline_mae, zone_mae, median_baseline_error, median_zone_error, rmse, mape = _holdout_metrics(all_rows, zone_id, service_category)
    improvement = ((baseline_mae - zone_mae) / baseline_mae) if baseline_mae and zone_mae is not None else None
    multiplier, ci_low, ci_high, bootstrap_n, uncertainty = _zone_multiplier(segment, all_rows, service_category)
    grouped_passed = _has_grouping_fields(all_rows)
    temporal_passed = None if time_span_months is None else time_span_months >= thresholds.min_time_months
    decision = evaluate_zone_promotion_eligibility(
        support_count=support,
        vendor_count=vendor_count,
        property_count=property_count,
        top_vendor_share=top_vendor_share,
        time_span_months=time_span_months,
        mae_improvement_pct=improvement,
        grouped_validation_passed=grouped_passed,
        temporal_validation_passed=temporal_passed,
        business_explanation_documented=False,
        thresholds=thresholds,
        evaluation_version=evaluation_version,
        candidate_zone_version=candidate_zone_version,
    )
    return ZoneValidationResult(
        zone_id=zone_id,
        zone_name=zone_name,
        service_category=service_category,
        subcategory=subcategory,
        candidate_zone_version=candidate_zone_version,
        evaluation_version=evaluation_version,
        support_count=support,
        vendor_count=vendor_count,
        property_count=property_count,
        top_vendor_share=top_vendor_share,
        date_min=date_min,
        date_max=date_max,
        time_span_months=time_span_months,
        baseline_mae=baseline_mae,
        zone_mae=zone_mae,
        mae_improvement_pct=improvement,
        baseline_median_absolute_error=median_baseline_error,
        zone_median_absolute_error=median_zone_error,
        rmse=rmse,
        mape=mape,
        zone_multiplier=multiplier,
        zone_multiplier_ci_low=ci_low,
        zone_multiplier_ci_high=ci_high,
        bootstrap_n=bootstrap_n,
        uncertainty_label=uncertainty,
        validation_status=decision.validation_status,
        pricing_role=decision.pricing_role,
        support_status=decision.support_status,
        promotion_eligible=decision.promotion_eligible,
        promotion_blockers=decision.promotion_blockers,
        warning_or_limitation=explain_promotion_decision(decision),
    )


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    work = df.copy()
    work["service_category"] = work["service_category"].astype("string").str.strip().str.lower()
    if "subcategory" not in work.columns:
        work["subcategory"] = work["sub_category"] if "sub_category" in work.columns else pd.NA
    work["subcategory"] = work["subcategory"].astype("string").str.strip().str.lower()
    work["candidate_pricing_zone"] = work.get("candidate_pricing_zone", pd.Series([pd.NA] * len(work), index=work.index))
    if "zip_code" in work.columns:
        mapped = work["zip_code"].map(lambda value: (assign_candidate_pricing_zone(value).zone_id if assign_candidate_pricing_zone(value) else pd.NA))
        work["candidate_pricing_zone"] = work["candidate_pricing_zone"].where(work["candidate_pricing_zone"].notna(), mapped)
    cost_col = "amount" if "amount" in work.columns else "observed_cost"
    work["amount"] = pd.to_numeric(work[cost_col], errors="coerce")
    return work[work["amount"].notna() & (work["amount"] >= 0)].reset_index(drop=True)


def _holdout_metrics(all_rows: pd.DataFrame, zone_id: str, service_category: str) -> tuple[float | None, float | None, float | None, float | None, float | None, float | None]:
    service = all_rows[all_rows["service_category"] == service_category].copy()
    if len(service) < 4:
        return None, None, None, None, None, None
    split = max(1, int(len(service) * 0.8))
    train = service.iloc[:split]
    test = service.iloc[split:] if split < len(service) else service.iloc[-1:]
    baseline = float(train["amount"].median())
    zone_train = train[train["candidate_pricing_zone"].astype(str) == zone_id]
    zone_median = float(zone_train["amount"].median()) if not zone_train.empty else baseline
    actual = test["amount"].to_numpy(dtype=float)
    baseline_pred = np.full(len(test), baseline, dtype=float)
    zone_pred = np.full(len(test), zone_median, dtype=float)
    baseline_errors = np.abs(actual - baseline_pred)
    zone_errors = np.abs(actual - zone_pred)
    rmse = float(np.sqrt(np.mean((actual - zone_pred) ** 2)))
    denom = np.abs(actual) >= 1.0
    mape = float(np.mean(zone_errors[denom] / np.abs(actual[denom])) * 100.0) if denom.any() else None
    return (
        float(np.mean(baseline_errors)),
        float(np.mean(zone_errors)),
        float(np.median(baseline_errors)),
        float(np.median(zone_errors)),
        rmse,
        mape,
    )


def _zone_multiplier(segment: pd.DataFrame, all_rows: pd.DataFrame, service_category: str, n_bootstrap: int = 300) -> tuple[float | None, float | None, float | None, int, str]:
    service = all_rows[all_rows["service_category"] == service_category]
    if len(segment) < 10 or len(service) < 10:
        return None, None, None, 0, "insufficient_support"
    baseline = float(service["amount"].median())
    if baseline <= 0:
        return None, None, None, 0, "unsafe_denominator"
    multiplier = float(segment["amount"].median() / baseline)
    rng = np.random.default_rng(42)
    samples = []
    values = segment["amount"].to_numpy(dtype=float)
    for _ in range(n_bootstrap):
        sample = rng.choice(values, size=len(values), replace=True)
        samples.append(float(np.median(sample) / baseline))
    low, high = np.percentile(samples, [5, 95])
    label = "wide_interval" if high - low > 0.5 else "estimated"
    return multiplier, float(low), float(high), n_bootstrap, label


def _grouped_validation_results(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for field, label in [
        ("property_id", "property-held-out"),
        ("vendor_id", "vendor-held-out"),
        ("vendor_name", "vendor-held-out"),
        ("zip_code", "ZIP-held-out"),
        ("transaction_date", "time-held-out"),
    ]:
        rows.append({
            "validation_type": label,
            "field": field,
            "available": field in df.columns,
            "status": "available" if field in df.columns else "skipped_missing_field",
        })
    return pd.DataFrame(rows)


def _vendor_diagnostics(df: pd.DataFrame) -> pd.DataFrame:
    vendor_col = _first_present(df, ("vendor_id", "vendor_name", "vendor"))
    if vendor_col is None:
        return pd.DataFrame([{"status": "vendor_validation_unavailable", "missing_field": "vendor_id/vendor_name/vendor"}])
    rows = []
    for zone_id, segment in df.dropna(subset=["candidate_pricing_zone"]).groupby("candidate_pricing_zone"):
        rows.append({
            "zone_id": zone_id,
            "vendor_count": int(segment[vendor_col].nunique()),
            "top_vendor_share": _top_share(segment[vendor_col]),
        })
    return pd.DataFrame(rows)


def _temporal_diagnostics(df: pd.DataFrame) -> pd.DataFrame:
    if "transaction_date" not in df.columns:
        return pd.DataFrame([{"status": "temporal_validation_unavailable", "missing_field": "transaction_date"}])
    work = df.copy()
    work["_date"] = pd.to_datetime(work["transaction_date"], errors="coerce")
    work = work[work["_date"].notna()]
    if work.empty:
        return pd.DataFrame([{"status": "temporal_validation_unavailable", "missing_field": "valid transaction_date"}])
    work["_period"] = work["_date"].dt.to_period("Q").astype(str)
    rows = []
    for (zone_id, period), segment in work.dropna(subset=["candidate_pricing_zone"]).groupby(["candidate_pricing_zone", "_period"]):
        service_median = work[work["service_category"].isin(segment["service_category"].unique())]["amount"].median()
        rows.append({
            "zone_id": zone_id,
            "period": period,
            "support_count": int(len(segment)),
            "zone_multiplier_by_period": float(segment["amount"].median() / service_median) if service_median else None,
        })
    return pd.DataFrame(rows)


def _limitations(df: pd.DataFrame) -> list[str]:
    limitations = []
    if not _has_grouping_fields(df):
        limitations.append("Grouped validation is incomplete; one or more grouping fields are missing.")
    if "transaction_date" not in df.columns:
        limitations.append("Temporal validation unavailable: missing `transaction_date`.")
    if _first_present(df, ("vendor_id", "vendor_name", "vendor")) is None:
        limitations.append("Vendor concentration diagnostics unavailable: missing vendor field.")
    return limitations


def _has_grouping_fields(df: pd.DataFrame) -> bool:
    return any(field in df.columns for field in ("property_id", "vendor_id", "vendor_name", "zip_code", "transaction_date"))


def _first_present(df: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    return next((column for column in candidates if column in df.columns), None)


def _top_share(series: pd.Series) -> float | None:
    counts = series.dropna().astype(str).value_counts()
    return None if counts.empty else float(counts.iloc[0] / counts.sum())


def _date_span(df: pd.DataFrame) -> tuple[str | None, str | None, float | None]:
    if "transaction_date" not in df.columns:
        return None, None, None
    dates = pd.to_datetime(df["transaction_date"], errors="coerce").dropna()
    if dates.empty:
        return None, None, None
    return dates.min().date().isoformat(), dates.max().date().isoformat(), float((dates.max() - dates.min()).days / 30.4375)


def _conclusion(validation_results: pd.DataFrame, baseline_answer: str) -> str:
    if validation_results.empty:
        return "Conclusion: Candidate zones remain experimental; no zone-service pairs had evaluable support."
    eligible = validation_results[validation_results["validation_status"] == "provisionally_validated"]
    if eligible.empty:
        return f"Conclusion: Candidate Zone v0.1 should remain experimental. {baseline_answer}"
    pairs = ", ".join(
        f"{row.zone_name} + {row.service_category}"
        for row in eligible.itertuples()
    )
    return f"Conclusion: {pairs} may be promoted to provisionally_validated only; all other tested pairs remain experimental."


def _render_markdown(report: CandidateZoneEvaluationReport) -> str:
    return "\n\n".join(
        [
            f"# Candidate Pricing Zone Validation: {report.candidate_zone_version}",
            report.conclusion,
            f"Evaluation version: `{report.evaluation_version}`",
            f"Dataset version: `{report.dataset_version}`",
            "## Baseline Comparison",
            report.baseline_metrics.to_markdown(index=False) if not report.baseline_metrics.empty else "No baseline metrics available.",
            "## Promotion Decisions",
            report.validation_results.to_markdown(index=False) if not report.validation_results.empty else "No zone-service validation rows available.",
            "## Grouped Validation",
            report.grouped_validation_results.to_markdown(index=False),
            "## Vendor Concentration",
            report.vendor_diagnostics.to_markdown(index=False),
            "## Temporal Stability",
            report.temporal_diagnostics.to_markdown(index=False),
            "## Limitations",
            "\n".join(f"- {item}" for item in report.limitations) or "- None recorded.",
            "## Recommended Next Steps",
            "\n".join(f"- {item}" for item in report.recommended_next_steps),
        ]
    )


def _report_json(report: CandidateZoneEvaluationReport) -> dict[str, Any]:
    return {
        "candidate_zone_version": report.candidate_zone_version,
        "evaluation_version": report.evaluation_version,
        "dataset_version": report.dataset_version,
        "conclusion": report.conclusion,
        "validation_results": report.validation_results.to_dict("records"),
        "baseline_metrics": report.baseline_metrics.to_dict("records"),
        "fallback_distribution": report.fallback_distribution.to_dict("records"),
        "grouped_validation_results": report.grouped_validation_results.to_dict("records"),
        "vendor_diagnostics": report.vendor_diagnostics.to_dict("records"),
        "temporal_diagnostics": report.temporal_diagnostics.to_dict("records"),
        "limitations": list(report.limitations),
        "recommended_next_steps": list(report.recommended_next_steps),
    }

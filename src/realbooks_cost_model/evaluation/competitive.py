"""Leakage-resistant competitive evaluation for governed rehab estimates.

The contract deliberately keeps financial stages separate.  Allowances and
benchmarks may be evaluated as candidates, but only reviewed operational
amounts may occupy the target column.  Passing gates means eligible for a
human decision; it never promotes a calculator automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import math
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator


BENCHMARK_CONTRACT_VERSION = "competitive-rehab-benchmark.v1"
METRIC_POLICY_VERSION = "competitive-rehab-metrics.v1"
PROMOTION_POLICY_VERSION = "competitive-rehab-promotion-gates.v1"


class FinancialStage(StrEnum):
    """Non-interchangeable lifecycle amounts."""

    planning_allowance = "planning_allowance"
    public_benchmark = "public_benchmark"
    insurance_assembly = "insurance_assembly"
    contractor_quote = "contractor_quote"
    accepted_contractor_bid = "accepted_contractor_bid"
    approved_contract = "approved_contract"
    original_scope_final_paid = "original_scope_final_paid"


class CandidateKind(StrEnum):
    active_calculator = "active_calculator"
    global_robust_median = "global_robust_median"
    controlled_scope_median = "controlled_scope_median"
    hierarchical_scope_median = "hierarchical_scope_median"
    partial_pooled_scope = "partial_pooled_scope"
    faster_freedom_allowance = "faster_freedom_allowance"
    realbooks_typical_cost_allowance = "realbooks_typical_cost_allowance"
    insurance_assembly = "insurance_assembly"
    public_benchmark = "public_benchmark"
    contractor_quote = "contractor_quote"
    accepted_contractor_bid = "accepted_contractor_bid"
    approved_contract = "approved_contract"
    final_paid_amount = "final_paid_amount"
    internal_candidate = "internal_candidate"


class BenchmarkCandidate(BaseModel):
    """Versioned identity and role for one candidate estimate source."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    contract_version: str = BENCHMARK_CONTRACT_VERSION
    candidate_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    kind: CandidateKind
    financial_stage: FinancialStage
    incumbent_eligible: bool = True
    outcome_truth: bool = False

    @model_validator(mode="after")
    def enforce_truth_role(self) -> "BenchmarkCandidate":
        if self.outcome_truth and self.financial_stage != FinancialStage.original_scope_final_paid:
            raise ValueError("only original-scope final paid may be strongest outcome truth")
        return self


@dataclass(frozen=True)
class MetricPolicy:
    """Explicit percentage and tail-risk semantics."""

    version: str = METRIC_POLICY_VERSION
    percentage_denominator_floor: float = 1.0
    severe_underestimate_ratio: float = 0.75

    def __post_init__(self) -> None:
        if self.percentage_denominator_floor <= 0:
            raise ValueError("percentage_denominator_floor must be positive")
        if not 0 < self.severe_underestimate_ratio < 1:
            raise ValueError("severe_underestimate_ratio must be between zero and one")


@dataclass(frozen=True)
class PromotionPolicy:
    """Conservative, versioned gates fixed before candidate evaluation."""

    version: str = PROMOTION_POLICY_VERSION
    minimum_mdape_improvement: float = 0.10
    maximum_mae_regression: float = 0.02
    maximum_p90_regression: float = 0.05
    maximum_severe_underestimation_regression: float = 0.02
    maximum_priority_scope_regressions: int = 2
    minimum_interval_coverage: float = 0.80
    minimum_supported_estimate_rate: float = 0.80
    minimum_source_count: int = 2
    maximum_source_share: float = 0.80
    minimum_evaluation_rows: int = 20


REQUIRED_EVALUATION_COLUMNS = frozenset(
    {
        "observation_id",
        "candidate_id",
        "property_id",
        "project_id",
        "scope_id",
        "target_financial_stage",
        "source_system",
        "evidence_tier",
        "actual_amount",
        "estimate",
        "supported",
        "abstained",
        "leakage_group_id",
        "split_name",
        "is_synthetic",
    }
)


def _strict_bool(series: pd.Series, *, field: str) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    values = series.astype("string").str.strip().str.casefold()
    invalid = values.notna() & ~values.isin({"true", "false", "1", "0"})
    if invalid.any():
        raise ValueError(f"{field} contains non-boolean values")
    return values.isin({"true", "1"})


def validate_evaluation_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate evaluation rows without silently converting missing truth to zero."""

    missing = REQUIRED_EVALUATION_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(f"evaluation frame missing columns: {sorted(missing)}")
    working = frame.copy()
    ids = working["observation_id"].astype("string").str.strip()
    if ids.isna().any() or ids.eq("").any():
        raise ValueError("observation_id must be populated")
    for field in ("supported", "abstained", "is_synthetic"):
        working[field] = _strict_bool(working[field], field=field)
    actual = pd.to_numeric(working["actual_amount"], errors="coerce")
    predicted = pd.to_numeric(working["estimate"], errors="coerce")
    if actual.isna().any() or (~np.isfinite(actual)).any() or (actual < 0).any():
        raise ValueError("actual_amount must be finite and nonnegative")
    estimated = ~working["abstained"]
    if predicted.loc[estimated].isna().any() or (~np.isfinite(predicted.loc[estimated])).any():
        raise ValueError("non-abstained estimates must be finite")
    if predicted.loc[estimated].lt(0).any():
        raise ValueError("estimates cannot be negative")
    if predicted.loc[~estimated].notna().any():
        raise ValueError("abstained rows cannot carry an estimate")
    if (working["supported"] & working["abstained"]).any():
        raise ValueError("an abstention cannot be supported")
    allowed_stages = {stage.value for stage in FinancialStage}
    if not set(working["target_financial_stage"].astype(str)).issubset(allowed_stages):
        raise ValueError("unknown target financial stage")
    working["actual_amount"] = actual.astype(float)
    working["estimate"] = predicted.astype(float)
    for bound in ("interval_low", "interval_high"):
        if bound not in working:
            working[bound] = np.nan
        else:
            working[bound] = pd.to_numeric(working[bound], errors="coerce")
    has_one_bound = working["interval_low"].notna() ^ working["interval_high"].notna()
    if has_one_bound.any():
        raise ValueError("interval bounds must be both populated or both missing")
    bounded = working["interval_low"].notna()
    if (
        (~np.isfinite(working.loc[bounded, "interval_low"])).any()
        or (~np.isfinite(working.loc[bounded, "interval_high"])).any()
        or (working.loc[bounded, "interval_low"] < 0).any()
        or (working.loc[bounded, "interval_low"] > working.loc[bounded, "interval_high"]).any()
    ):
        raise ValueError("interval bounds must be finite, nonnegative, and ordered")
    return working


def competitive_metrics(
    frame: pd.DataFrame,
    *,
    policy: MetricPolicy = MetricPolicy(),
) -> dict[str, float | int | None | str]:
    """Compute point, percentage, tail, interval, support, and abstention metrics."""

    working = validate_evaluation_frame(frame)
    total = len(working)
    scored = working.loc[~working["abstained"]].copy()
    result: dict[str, float | int | None | str] = {
        "metric_policy_version": policy.version,
        "n_requested": int(total),
        "n_scored": int(len(scored)),
        "supported_estimate_rate": float(working["supported"].mean()) if total else None,
        "abstention_rate": float(working["abstained"].mean()) if total else None,
        "mape_zero_policy": (
            f"exclude actual_amount < {policy.percentage_denominator_floor:g} from percentage metrics"
        ),
    }
    if scored.empty:
        result.update({name: None for name in (
            "mae", "median_absolute_error", "mape", "median_absolute_percentage_error",
            "rmse", "p90_absolute_error", "mean_signed_error", "underestimation_rate",
            "severe_underestimation_rate", "interval_coverage", "mean_interval_width",
            "median_interval_width",
        )})
        result["percentage_metric_n"] = 0
        result["interval_n"] = 0
        return result
    actual = scored["actual_amount"].to_numpy(dtype=float)
    predicted = scored["estimate"].to_numpy(dtype=float)
    signed = predicted - actual
    absolute = np.abs(signed)
    pct_mask = np.abs(actual) >= policy.percentage_denominator_floor
    percentage = absolute[pct_mask] / np.abs(actual[pct_mask]) if pct_mask.any() else np.array([])
    interval = scored["interval_low"].notna().to_numpy()
    widths = (
        scored.loc[interval, "interval_high"].to_numpy(dtype=float)
        - scored.loc[interval, "interval_low"].to_numpy(dtype=float)
    )
    coverage = (
        (scored.loc[interval, "interval_low"].to_numpy(dtype=float) <= actual[interval])
        & (actual[interval] <= scored.loc[interval, "interval_high"].to_numpy(dtype=float))
    ) if interval.any() else np.array([])
    result.update(
        {
            "mae": float(absolute.mean()),
            "median_absolute_error": float(np.median(absolute)),
            "mape": float(percentage.mean()) if len(percentage) else None,
            "median_absolute_percentage_error": float(np.median(percentage)) if len(percentage) else None,
            "percentage_metric_n": int(pct_mask.sum()),
            "rmse": float(np.sqrt(np.mean(np.square(signed)))),
            "p90_absolute_error": float(np.quantile(absolute, 0.90)),
            "mean_signed_error": float(signed.mean()),
            "underestimation_rate": float(np.mean(predicted < actual)),
            "severe_underestimation_rate": float(
                np.mean(predicted < policy.severe_underestimate_ratio * actual)
            ),
            "interval_n": int(interval.sum()),
            "interval_coverage": float(coverage.mean()) if len(coverage) else None,
            "mean_interval_width": float(widths.mean()) if len(widths) else None,
            "median_interval_width": float(np.median(widths)) if len(widths) else None,
        }
    )
    return result


def _group_metrics(frame: pd.DataFrame, dimensions: Sequence[str]) -> dict[str, object]:
    reports: dict[str, object] = {"overall": competitive_metrics(frame)}
    for dimension in dimensions:
        if dimension not in frame:
            continue
        reports[dimension] = {
            str(label): competitive_metrics(group)
            for label, group in frame.groupby(dimension, dropna=False, sort=True)
        }
    return reports


def evaluate_candidates(frame: pd.DataFrame) -> dict[str, object]:
    """Evaluate each candidate overall and across governed reporting cuts.

    Synthetic fixtures are validated and then explicitly excluded.  Leakage
    groups crossing training and evaluation partitions fail closed.
    """

    working = validate_evaluation_frame(frame)
    synthetic_count = int(working["is_synthetic"].sum())
    working = working.loc[~working["is_synthetic"]].copy()
    if "model_partition" in working:
        overlap = working.groupby("leakage_group_id")["model_partition"].nunique().gt(1)
        if overlap.any():
            raise ValueError("leakage-family overlap between training and evaluation")
    dimensions = (
        "scope_id",
        "target_financial_stage",
        "source_system",
        "evidence_tier",
        "split_name",
        "property_id",
        "project_id",
        "time_split",
    )
    candidates = {
        str(candidate): _group_metrics(group, dimensions)
        for candidate, group in working.groupby("candidate_id", sort=True)
    }
    return {
        "contract_version": BENCHMARK_CONTRACT_VERSION,
        "metric_policy_version": METRIC_POLICY_VERSION,
        "synthetic_rows_excluded": synthetic_count,
        "evaluation_rows": int(len(working)),
        "candidates": candidates,
    }


def promotion_gate(
    *,
    candidate_id: str,
    candidate_metrics: Mapping[str, object],
    incumbent_metrics: Mapping[str, object] | None,
    priority_scope_regressions: int,
    leakage_overlap_count: int,
    source_count: int,
    maximum_source_share: float | None,
    human_decision: str | None = None,
    policy: PromotionPolicy = PromotionPolicy(),
) -> dict[str, object]:
    """Apply fixed gates and stop at eligibility for explicit human review."""

    failures: list[str] = []
    candidate_n = int(candidate_metrics.get("n_scored") or 0)
    if candidate_n < policy.minimum_evaluation_rows:
        failures.append("insufficient_evaluation_support")
    if leakage_overlap_count:
        failures.append("leakage_family_overlap")
    if source_count < policy.minimum_source_count:
        failures.append("insufficient_source_diversity")
    if maximum_source_share is None or maximum_source_share > policy.maximum_source_share:
        failures.append("prohibited_source_dominance")
    support_rate = candidate_metrics.get("supported_estimate_rate")
    if support_rate is None or float(support_rate) < policy.minimum_supported_estimate_rate:
        failures.append("insufficient_supported_estimate_rate")
    coverage = candidate_metrics.get("interval_coverage")
    if coverage is None or float(coverage) < policy.minimum_interval_coverage:
        failures.append("inadequate_interval_coverage")
    if priority_scope_regressions > policy.maximum_priority_scope_regressions:
        failures.append("too_many_priority_scope_regressions")
    if incumbent_metrics is None:
        failures.append("no_eligible_incumbent_comparison")
    else:
        for key in (
            "median_absolute_percentage_error", "mae", "p90_absolute_error",
            "severe_underestimation_rate",
        ):
            if candidate_metrics.get(key) is None or incumbent_metrics.get(key) is None:
                failures.append(f"missing_comparison_metric:{key}")
        if not any(reason.startswith("missing_comparison_metric") for reason in failures):
            candidate_mdape = float(candidate_metrics["median_absolute_percentage_error"])
            incumbent_mdape = float(incumbent_metrics["median_absolute_percentage_error"])
            improvement = ((incumbent_mdape - candidate_mdape) / incumbent_mdape) if incumbent_mdape > 0 else -math.inf
            if improvement < policy.minimum_mdape_improvement:
                failures.append("insufficient_mdape_improvement")
            comparisons = (
                ("mae", policy.maximum_mae_regression),
                ("p90_absolute_error", policy.maximum_p90_regression),
                ("severe_underestimation_rate", policy.maximum_severe_underestimation_regression),
            )
            for metric, allowed in comparisons:
                incumbent = float(incumbent_metrics[metric])
                candidate = float(candidate_metrics[metric])
                regression = (candidate - incumbent) / incumbent if incumbent > 0 else (0.0 if candidate <= incumbent else math.inf)
                if regression > allowed:
                    failures.append(f"unacceptable_{metric}_regression")
    computed = not failures
    status = "eligible_for_human_review" if computed else "not_eligible"
    if computed and human_decision not in {None, "pending"}:
        status = "human_review_recorded"
    return {
        "policy_version": policy.version,
        "candidate_id": candidate_id,
        "computed_gate_pass": computed,
        "status": status,
        "automatic_production_promotion": False,
        "human_decision": human_decision or "pending",
        "failure_reasons": failures,
    }


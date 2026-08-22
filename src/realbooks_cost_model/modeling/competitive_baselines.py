"""Small deterministic baseline estimators for competitive rehab evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd


BASELINE_POLICY_VERSION = "competitive-robust-baselines.v1"


def _training_truth(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"scope_id", "target_value", "estimator_use", "financial_stage", "leakage_group_id"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"baseline input missing columns: {sorted(missing)}")
    working = frame.copy()
    working = working.loc[working["estimator_use"].astype(str).eq("supervised_target")]
    forbidden = {"system_allowance", "investor_planning_prior", "costbook_price", "benchmark_prior"}
    working = working.loc[~working["financial_stage"].astype(str).isin(forbidden)].copy()
    working["target_value"] = pd.to_numeric(working["target_value"], errors="coerce")
    working = working.loc[np.isfinite(working["target_value"]) & (working["target_value"] >= 0)]
    return working


@dataclass(frozen=True)
class RobustBaselineArtifact:
    version: str
    global_median: float | None
    scope_medians: Mapping[str, float]
    scope_counts: Mapping[str, int]
    partial_pool_k: float
    training_leakage_groups: frozenset[str]


def fit_robust_baselines(frame: pd.DataFrame, *, partial_pool_k: float = 10.0) -> RobustBaselineArtifact:
    """Fit global, scope, hierarchical, and partial-pooled robust medians."""

    if partial_pool_k <= 0:
        raise ValueError("partial_pool_k must be positive")
    truth = _training_truth(frame)
    if truth.empty:
        return RobustBaselineArtifact(BASELINE_POLICY_VERSION, None, {}, {}, partial_pool_k, frozenset())
    grouped = truth.groupby("scope_id")["target_value"]
    return RobustBaselineArtifact(
        version=BASELINE_POLICY_VERSION,
        global_median=float(truth["target_value"].median()),
        scope_medians={str(k): float(v) for k, v in grouped.median().items()},
        scope_counts={str(k): int(v) for k, v in grouped.size().items()},
        partial_pool_k=float(partial_pool_k),
        training_leakage_groups=frozenset(truth["leakage_group_id"].astype(str)),
    )


def predict_robust_baselines(
    artifact: RobustBaselineArtifact,
    requests: pd.DataFrame,
) -> pd.DataFrame:
    """Predict four explainable candidates with deterministic fallbacks."""

    if "scope_id" not in requests or "leakage_group_id" not in requests:
        raise ValueError("requests require scope_id and leakage_group_id")
    overlap = set(requests["leakage_group_id"].astype(str)).intersection(artifact.training_leakage_groups)
    if overlap:
        raise ValueError("baseline prediction leakage-family overlap")
    records: list[dict[str, object]] = []
    for index, row in requests.reset_index(drop=True).iterrows():
        scope_id = str(row["scope_id"])
        scoped = artifact.scope_medians.get(scope_id)
        count = artifact.scope_counts.get(scope_id, 0)
        global_value = artifact.global_median
        partial = None
        if global_value is not None:
            partial = global_value if scoped is None else (
                (count * scoped + artifact.partial_pool_k * global_value)
                / (count + artifact.partial_pool_k)
            )
        candidates = {
            "global_robust_median": (global_value, "global"),
            "controlled_scope_median": (scoped, "scope" if scoped is not None else "abstain"),
            "hierarchical_scope_median": (scoped if scoped is not None else global_value, "scope" if scoped is not None else "global"),
            "partial_pooled_scope": (partial, "scope_partial_pool" if scoped is not None else "global"),
        }
        for candidate_id, (estimate, fallback) in candidates.items():
            records.append(
                {
                    "request_index": index,
                    "candidate_id": candidate_id,
                    "estimate": estimate,
                    "supported": scoped is not None,
                    "abstained": estimate is None,
                    "fallback_level": fallback,
                    "support_count": count if scoped is not None else 0,
                    "policy_version": artifact.version,
                }
            )
    return pd.DataFrame(records)


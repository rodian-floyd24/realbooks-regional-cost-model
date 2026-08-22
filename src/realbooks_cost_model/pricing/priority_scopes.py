"""Deterministic priority-scope selection and controlled expansion gates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd


PRIORITY_REGISTRY_VERSION = "rehab-priority-scopes.v1"
PRIORITY_SELECTION_POLICY_VERSION = "rehab-priority-selection.v1"
EXPANSION_GATE_VERSION = "rehab-scope-expansion-gate.v1"

# Product-policy criterion, not empirical usage evidence.  These scopes cover
# the expensive systems and recurring investor-turn packages that must be
# governed first; actual usage remains unavailable until requests are logged.
BUSINESS_IMPORTANCE_SCOPE_IDS = frozenset(
    {
        "kitchen__full_replacement",
        "bathroom__full_replacement",
        "flooring__luxury_vinyl_plank",
        "paint__ceilings_walls",
        "mechanical__furnace_and_ac",
        "mechanical__water_heater",
        "electrical__panel",
        "electrical__outlets_and_switches",
        "plumbing__stack_replacement",
        "exterior__windows",
        "exterior__roof_tear_off",
        "miscellaneous__junk_removal_demo",
    }
)


def _json(values: Iterable[str]) -> str:
    return json.dumps(sorted({str(value) for value in values if str(value).strip()}), separators=(",", ":"))


def build_priority_registry(
    catalog: pd.DataFrame,
    evidence: pd.DataFrame,
    benchmarks: pd.DataFrame,
    insurance_mapping: pd.DataFrame,
    *,
    priority_count: int = 12,
    outcome_scope_ids: Iterable[str] = (),
    assembly_statuses: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Rank all 56 controlled scopes using only currently observable criteria.

    Historical usage/frequency is intentionally marked unavailable: the
    current warehouse has allowances and priors but no genuine RealBooks
    outcome labels at this controlled-scope grain.
    """

    required_catalog = {"scope_id", "scope_name", "category", "unit", "work_action", "static_unit_cost", "basis_quantity", "active"}
    missing = required_catalog.difference(catalog.columns)
    if missing:
        raise ValueError(f"priority catalog missing columns: {sorted(missing)}")
    if priority_count < 1 or priority_count > len(catalog):
        raise ValueError("priority_count must fit within the catalog")
    active = catalog.loc[catalog["active"].astype(str).str.casefold().isin({"true", "1"})].copy()
    if active["scope_id"].duplicated().any():
        raise ValueError("catalog scope_id must be unique")
    active["static_unit_cost"] = pd.to_numeric(active["static_unit_cost"], errors="raise")
    active["basis_quantity"] = pd.to_numeric(active["basis_quantity"], errors="raise")
    active["prior_dollar_exposure"] = active["static_unit_cost"] * active["basis_quantity"]
    exposure_rank = active["prior_dollar_exposure"].rank(pct=True, method="min")
    benchmark_ids = set(benchmarks.get("scope_id", pd.Series(dtype=str)).dropna().astype(str))
    outcome_ids = set(outcome_scope_ids)
    assembly_statuses = assembly_statuses or {}

    evidence_scoped = evidence.loc[evidence.get("scope_id", pd.Series(index=evidence.index, dtype=str)).astype(str).isin(active["scope_id"].astype(str))].copy()
    evidence_groups = {
        str(scope): group for scope, group in evidence_scoped.groupby("scope_id", sort=True)
    }
    mapping_groups = {
        str(scope): group for scope, group in insurance_mapping.loc[insurance_mapping.get("target_scope_id", pd.Series(index=insurance_mapping.index, dtype=str)).notna()].groupby("target_scope_id", sort=True)
    }
    rows: list[dict[str, object]] = []
    for position, (_, scope) in enumerate(active.iterrows()):
        scope_id = str(scope["scope_id"])
        scoped_evidence = evidence_groups.get(scope_id, pd.DataFrame())
        scoped_mapping = mapping_groups.get(scope_id, pd.DataFrame())
        partitions = sorted(scoped_evidence.get("compatibility_partition", pd.Series(dtype=str)).dropna().astype(str).unique())
        sources = sorted(scoped_evidence.get("source_system", pd.Series(dtype=str)).dropna().astype(str).unique())
        reviewed_mapping = False
        if not scoped_mapping.empty:
            status = scoped_mapping.get("mapping_status", pd.Series(dtype=str)).astype(str).str.casefold()
            reviewed = scoped_mapping.get("reviewed_by", pd.Series(dtype=str)).fillna("").astype(str).str.strip().ne("")
            reviewed_mapping = bool((status.isin({"approved", "compiled_approved"}) & reviewed).any())
        benchmark_ready = scope_id in benchmark_ids
        assembly_status = assembly_statuses.get(scope_id, "not_defined")
        unit_ready = str(scope["unit"]).strip() in {"job", "sqft", "opening", "each", "cubic_yard"}
        mapping_ready = reviewed_mapping or str(scope["unit"]) != "job"
        assembly_ready = assembly_status == "complete" or str(scope["unit"]) != "job"
        outcome_support = scope_id in outcome_ids
        business_important = scope_id in BUSINESS_IMPORTANCE_SCOPE_IDS
        score = (
            (4.0 if benchmark_ready else 0.0)
            + (6.0 if business_important else 0.0)
            + (2.0 if unit_ready else 0.0)
            + (1.0 if mapping_ready else 0.0)
            + (1.0 if assembly_ready else 0.0)
            + (2.0 * float(exposure_rank.iloc[position]))
            + min(len(partitions), 2) * 0.5
            + (1.0 if outcome_support else 0.0)
        )
        reasons = ["quantity_unit_ready"] if unit_ready else []
        if benchmark_ready:
            reasons.append("reviewed_public_benchmark_available")
        if business_important:
            reasons.append("investor_turn_business_importance_policy")
        if float(exposure_rank.iloc[position]) >= 0.75:
            reasons.append("upper_quartile_prior_dollar_exposure")
        if partitions:
            reasons.append("canonical_evidence_partitions_available")
        blockers = []
        if not outcome_support:
            blockers.append("no_reviewed_original_scope_final_paid_outcomes")
        if len(sources) < 2:
            blockers.append("insufficient_admissible_source_diversity")
        if not reviewed_mapping:
            blockers.append("no_human_reviewed_insurance_mapping")
        if str(scope["unit"]) == "job" and not assembly_ready:
            blockers.append("complete_installed_assembly_not_reviewed")
        if not benchmark_ready:
            blockers.append("no_reviewed_public_benchmark")
        rows.append(
            {
                "registry_version": PRIORITY_REGISTRY_VERSION,
                "selection_policy_version": PRIORITY_SELECTION_POLICY_VERSION,
                "scope_id": scope_id,
                "scope_name": str(scope["scope_name"]),
                "category": str(scope["category"]),
                "controlled_unit": str(scope["unit"]),
                "allowed_actions": _json([str(scope["work_action"])]),
                "selection_score": round(score, 6),
                "prior_dollar_exposure": round(float(scope["prior_dollar_exposure"]), 2),
                "historical_frequency": None,
                "historical_frequency_status": "unavailable_no_genuine_outcome_grain",
                "selection_reasons": _json(reasons),
                "available_evidence_partitions": _json(partitions),
                "available_source_systems": _json(sources),
                "mapping_readiness": "reviewed" if reviewed_mapping else ("unit_ready_no_reviewed_insurance_mapping" if mapping_ready else "not_ready"),
                "assembly_readiness": "complete" if assembly_ready else assembly_status,
                "benchmark_readiness": "available" if benchmark_ready else "missing",
                "outcome_support": "reviewed_final_paid_available" if outcome_support else "none",
                "known_blockers": _json(blockers),
            }
        )
    registry = pd.DataFrame(rows).sort_values(
        ["selection_score", "prior_dollar_exposure", "scope_id"],
        ascending=[False, False, True],
        kind="mergesort",
    ).reset_index(drop=True)
    registry["rank"] = np.arange(1, len(registry) + 1)
    registry["priority_tier"] = np.where(registry["rank"] <= priority_count, "priority", "nonpriority")
    columns = [
        "registry_version", "selection_policy_version", "scope_id", "scope_name",
        "rank", "priority_tier", "controlled_unit", "allowed_actions",
        "selection_reasons", "available_evidence_partitions", "mapping_readiness",
        "assembly_readiness", "benchmark_readiness", "outcome_support", "known_blockers",
        "category", "selection_score", "prior_dollar_exposure", "historical_frequency",
        "historical_frequency_status", "available_source_systems",
    ]
    return registry.loc[:, columns]


def build_scope_expansion_queue(registry: pd.DataFrame) -> pd.DataFrame:
    """Apply fail-closed expansion requirements and rank the human review queue."""

    required = {
        "scope_id", "scope_name", "rank", "priority_tier", "controlled_unit",
        "allowed_actions", "mapping_readiness", "assembly_readiness",
        "benchmark_readiness", "outcome_support", "known_blockers",
        "available_source_systems",
    }
    missing = required.difference(registry.columns)
    if missing:
        raise ValueError(f"registry missing expansion fields: {sorted(missing)}")
    records: list[dict[str, object]] = []
    for row in registry.loc[registry["priority_tier"].eq("nonpriority")].to_dict(orient="records"):
        sources = json.loads(str(row["available_source_systems"]))
        missing_requirements: list[str] = []
        if not str(row["scope_id"]).strip():
            missing_requirements.append("controlled_taxonomy_identity")
        if not str(row["controlled_unit"]).strip() or not json.loads(str(row["allowed_actions"])):
            missing_requirements.append("quantity_unit_compatibility")
        if row["mapping_readiness"] != "reviewed":
            missing_requirements.append("reviewed_source_mappings")
        if row["assembly_readiness"] not in {"complete", "not_applicable"}:
            missing_requirements.append("complete_assembly_semantics")
        if row["benchmark_readiness"] != "available":
            missing_requirements.append("benchmark_coverage")
        if len(sources) < 2:
            missing_requirements.append("source_diversity")
        if row["outcome_support"] != "reviewed_final_paid_available":
            missing_requirements.append("outcome_support")
        missing_requirements.extend(["leakage_safe_outcome_evaluation", "tail_risk_evaluation", "human_review"])
        records.append(
            {
                "expansion_gate_version": EXPANSION_GATE_VERSION,
                "scope_id": row["scope_id"],
                "scope_name": row["scope_name"],
                "current_rank": int(row["rank"]),
                "status": "eligible_for_human_review" if not missing_requirements else "NOT_READY",
                "missing_requirements": _json(missing_requirements),
                "automatic_priority_promotion": False,
            }
        )
    return pd.DataFrame(records).sort_values(
        ["current_rank", "scope_id"], kind="mergesort"
    ).reset_index(drop=True)


def load_priority_registry(path: str | Path) -> pd.DataFrame:
    """Load the generated registry while preserving controlled IDs as strings."""

    frame = pd.read_csv(path, dtype=str)
    if set(frame.get("registry_version", ())) != {PRIORITY_REGISTRY_VERSION}:
        raise ValueError("unsupported priority registry version")
    return frame

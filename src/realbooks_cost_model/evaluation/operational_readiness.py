"""Aggregate-only operational quality and challenger-readiness reporting."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from realbooks_cost_model.evaluation.prospective_pilot import (
    DATA_INTEGRITY_MIN_OUTCOMES,
    DATA_INTEGRITY_MIN_PROPERTIES,
    PRELIMINARY_MIN_DAYS,
    PRELIMINARY_MIN_OUTCOMES,
    PRELIMINARY_MIN_PROPERTIES,
    PRELIMINARY_MIN_TIER_OUTCOMES,
    evaluate_prospective_pilot,
    prospective_eligibility,
)


def _series(frame: pd.DataFrame, name: str, default: Any = None) -> pd.Series:
    if name in frame:
        return frame[name]
    return pd.Series(default, index=frame.index)


def _present(frame: pd.DataFrame, name: str) -> pd.Series:
    return _series(frame, name, "").fillna("").astype(str).str.strip().ne("")


def _known(frame: pd.DataFrame, name: str) -> pd.Series:
    value = _series(frame, name, "").fillna("").astype(str).str.strip()
    return value.ne("") & ~value.isin({"unknown", "not_applicable"})


def scope_intake_coverage(frame: pd.DataFrame) -> dict[str, Any]:
    """Coverage by required operational cohorts; no raw request values escape."""

    total = int(len(frame))
    fields = {
        "quantity": pd.to_numeric(
            _series(frame, "quantity"), errors="coerce"
        ).gt(0),
        "unit": _known(frame, "unit"),
        "quantity_and_unit": pd.to_numeric(
            _series(frame, "quantity"), errors="coerce"
        ).gt(0)
        & _known(frame, "unit"),
        "repair_replacement": _known(frame, "work_action"),
        "cost_composition": _known(frame, "cost_composition"),
        "room": _present(frame, "room"),
        "building_system": _present(frame, "building_system"),
        "finish_quality_tier": _known(frame, "finish_quality_tier"),
        "stable_property_id": _present(frame, "property_id"),
        "stable_project_id": _present(frame, "project_id"),
    }
    overall = {
        name: {
            "present": int(mask.sum()),
            "total": total,
            "coverage": float(mask.mean()) if total else 0.0,
        }
        for name, mask in fields.items()
    }
    cohorts = pd.DataFrame(index=frame.index)
    cohorts["property"] = _series(frame, "property_id", "unlinked").fillna(
        "unlinked"
    )
    cohorts["project"] = _series(frame, "project_id", "unlinked").fillna(
        "unlinked"
    )
    cohorts["category"] = _series(frame, "service_category", "unknown").fillna(
        "unknown"
    )
    cohorts["subcategory"] = _series(frame, "sub_category", "unknown").fillna(
        "unknown"
    )
    cohorts["evidence_tier"] = _series(
        frame, "evidence_tier", "unknown"
    ).fillna("unknown")
    cohorts["source_cohort"] = _series(
        frame, "purchase_channel", "unknown"
    ).fillna("unknown")
    request_time = pd.to_datetime(
        _series(frame, "ts_request"), errors="coerce", utc=True
    )
    request_date = pd.to_datetime(
        _series(frame, "request_date"), errors="coerce", utc=True
    )
    request_time = request_time.where(request_time.notna(), request_date)
    cohorts["calendar_month"] = request_time.dt.strftime("%Y-%m").fillna("unknown")
    for name, mask in fields.items():
        cohorts[name] = mask

    grouped: dict[str, list[dict[str, Any]]] = {}
    for grouping in (
        "property",
        "project",
        "category",
        "subcategory",
        "evidence_tier",
        "source_cohort",
        "calendar_month",
    ):
        rows: list[dict[str, Any]] = []
        for key, group in cohorts.groupby(grouping, dropna=False):
            row: dict[str, Any] = {
                "cohort": str(key),
                "requests": int(len(group)),
            }
            for field in fields:
                row[f"{field}_coverage"] = float(group[field].mean())
            rows.append(row)
        grouped[grouping] = rows
    return {"overall": overall, "by_cohort": grouped}


def property_project_linkage_audit(frame: pd.DataFrame) -> dict[str, Any]:
    """Compute identity quality without publishing identity values."""

    total = int(len(frame))
    property_present = _present(frame, "property_id")
    project_present = _present(frame, "project_id")
    property_ids = _series(frame, "property_id", "").where(property_present)
    project_ids = _series(frame, "project_id", "").where(project_present)
    property_review = _series(
        frame, "property_linkage_review_status", ""
    ).fillna("").astype(str)
    project_review = _series(
        frame, "project_linkage_review_status", ""
    ).fillna("").astype(str)
    ambiguous = property_review.isin({"ambiguous", "rejected"}) | project_review.isin(
        {"ambiguous", "rejected"}
    )
    duplicate_property = property_review.eq("duplicate")
    duplicate_project = project_review.eq("duplicate")
    unique_properties = int(property_ids.nunique(dropna=True))
    unique_projects = int(project_ids.nunique(dropna=True))
    property_counts = property_ids.value_counts()
    project_counts = project_ids.value_counts()
    outcomes = prospective_eligibility(frame)
    return {
        "total_requests": total,
        "requests_with_stable_property_id": int(property_present.sum()),
        "stable_property_link_rate": float(property_present.mean()) if total else 0.0,
        "requests_with_stable_project_id": int(project_present.sum()),
        "stable_project_link_rate": float(project_present.mean()) if total else 0.0,
        "ambiguous_link_requests": int(ambiguous.sum()),
        "ambiguous_link_rate": float(ambiguous.mean()) if total else 0.0,
        "unique_properties": unique_properties,
        "unique_projects": unique_projects,
        "duplicate_property_rate": (
            float(duplicate_property.mean()) if total else 0.0
        ),
        "duplicate_project_rate": (
            float(duplicate_project.mean()) if total else 0.0
        ),
        "duplicate_link_rate": (
            float((duplicate_property | duplicate_project).mean())
            if total
            else 0.0
        ),
        "repeated_request_property_rate": (
            float(property_counts[property_counts.gt(1)].sum() / total)
            if total
            else 0.0
        ),
        "repeated_request_project_rate": (
            float(project_counts[project_counts.gt(1)].sum() / total)
            if total
            else 0.0
        ),
        "mean_requests_per_property": (
            float(property_present.sum() / unique_properties)
            if unique_properties
            else 0.0
        ),
        "mean_requests_per_project": (
            float(project_present.sum() / unique_projects)
            if unique_projects
            else 0.0
        ),
        "eligible_outcomes_linked_to_property": int(
            (outcomes & property_present).sum()
        ),
        "eligible_outcomes_linked_to_project": int(
            (outcomes & project_present).sum()
        ),
        "identity_fields_used_by_production_model": False,
    }


def _location_counts(frame: pd.DataFrame) -> tuple[int, int]:
    zips: set[str] = set()
    metros: set[str] = set()
    for raw in _series(frame, "input_scope_fields", "{}").fillna("{}"):
        try:
            payload = json.loads(str(raw))
        except (json.JSONDecodeError, TypeError):
            continue
        location = str(payload.get("location") or "").strip()
        if len(location) == 5 and location.isdigit():
            zips.add(location)
        metro = str(payload.get("metro") or "").strip()
        if metro:
            metros.add(metro)
    for raw in _series(frame, "output_payload", "{}").fillna("{}"):
        try:
            payload = json.loads(str(raw))
        except (json.JSONDecodeError, TypeError):
            continue
        diagnostic = payload.get("geography_diagnostic") or {}
        metro = str(diagnostic.get("metro") or "").strip()
        if metro:
            metros.add(metro)
    return len(zips), len(metros)


def challenger_readiness_report(
    frame: pd.DataFrame,
    *,
    as_of: date | None = None,
    historical_as_of_coverage: float = 0.0,
) -> dict[str, Any]:
    """Reuse ADR-0014 numeric gates and require a later human decision."""

    prospective = evaluate_prospective_pilot(frame, as_of=as_of)
    scope = scope_intake_coverage(frame)
    linkage = property_project_linkage_audit(frame)
    eligible = frame.loc[prospective_eligibility(frame)].copy()
    status = "NOT_READY"
    integrity_ready = bool(
        prospective["review_gates"]["data_integrity_checkpoint"]["ready"]
    )
    preliminary_ready = bool(
        prospective["review_gates"]["preliminary_prospective_review"]["ready"]
    )
    if integrity_ready:
        status = "APPROACHING_GATE"
    if preliminary_ready:
        status = "HUMAN_APPROVAL_REQUIRED"
    zip_count, metro_count = _location_counts(eligible)
    tier_counts = (
        _series(eligible, "evidence_tier", "unknown")
        .fillna("unknown")
        .astype(str)
        .value_counts()
        .to_dict()
    )
    properties_per_tier = (
        eligible.assign(
            _tier=_series(eligible, "evidence_tier", "unknown")
            .fillna("unknown")
            .astype(str),
            _property=_series(eligible, "property_id", "").fillna("").astype(str),
        )
        .loc[lambda data: data["_property"].str.strip().ne("")]
        .groupby("_tier")["_property"]
        .nunique()
        .to_dict()
        if not eligible.empty
        else {}
    )
    source_cohort_counts = (
        _series(eligible, "purchase_channel", "unknown")
        .fillna("unknown")
        .astype(str)
        .value_counts()
        .to_dict()
    )
    category_cells = (
        eligible.groupby(["service_category", "sub_category"], dropna=False)
        .size()
        .ge(PRELIMINARY_MIN_TIER_OUTCOMES)
        .sum()
        if not eligible.empty
        and {"service_category", "sub_category"}.issubset(eligible.columns)
        else 0
    )
    final_count = int(prospective["eligible_completed_outcomes"])
    provenance_complete = (
        float(_present(eligible, "actual_source").mean())
        if not eligible.empty
        else 0.0
    )
    censoring_complete = (
        float(_known(frame, "censoring_status").mean())
        if not frame.empty
        else 0.0
    )
    return {
        "status": status,
        "mechanical_research_gate": (
            "READY_FOR_RESEARCH_REEVALUATION"
            if preliminary_ready
            else "APPROACHING_GATE"
            if integrity_ready
            else "NOT_READY"
        ),
        "moratorium_lifted": False,
        "automatic_retraining_or_promotion": False,
        "human_promotion_decision_required": True,
        "governed_gate_source": "ADR 0014",
        "outcome_completion": {
            "eligible_finalized_actuals": final_count,
            "eligible_outcome_rate": (
                float(final_count / len(frame)) if len(frame) else 0.0
            ),
            "independent_properties": int(prospective["unique_properties"]),
            "independent_projects": int(prospective["unique_projects"]),
            "outcome_provenance_completeness": provenance_complete,
            "censoring_completeness": censoring_complete,
            "integrity_min_outcomes": DATA_INTEGRITY_MIN_OUTCOMES,
            "integrity_min_properties": DATA_INTEGRITY_MIN_PROPERTIES,
            "preliminary_min_outcomes": PRELIMINARY_MIN_OUTCOMES,
            "preliminary_min_properties": PRELIMINARY_MIN_PROPERTIES,
            "preliminary_min_calendar_days": PRELIMINARY_MIN_DAYS,
        },
        "scope_coverage": scope["overall"],
        "linkage": linkage,
        "geography_and_time": {
            "independent_metros": metro_count,
            "independent_zips": zip_count,
            "calendar_days": int(prospective["observation_days"]),
            "historical_as_of_external_feature_coverage": float(
                historical_as_of_coverage
            ),
            "comparable_scopes_across_markets": 0,
        },
        "statistical_support": {
            "outcomes_per_evidence_tier": {
                str(key): int(value) for key, value in tier_counts.items()
            },
            "independent_properties_per_evidence_tier": {
                str(key): int(value)
                for key, value in properties_per_tier.items()
            },
            "minimum_outcomes_for_independent_tier_review": (
                PRELIMINARY_MIN_TIER_OUTCOMES
            ),
            "supported_category_subcategory_cells": int(category_cells),
            "calibration_sample_size": final_count,
            "upper_tail_outcome_count": int(
                pd.to_numeric(
                    _series(eligible, "actual_amount"), errors="coerce"
                ).ge(1712.0).sum()
            ),
            "source_cohort_counts": {
                str(key): int(value)
                for key, value in source_cohort_counts.items()
            },
            "fixtures_synthetic_benchmarks_quotes_count_toward_gate": False,
        },
        "blocking_reasons": [
            reason
            for condition, reason in (
                (
                    final_count < DATA_INTEGRITY_MIN_OUTCOMES,
                    f"needs {DATA_INTEGRITY_MIN_OUTCOMES} eligible finalized outcomes",
                ),
                (
                    int(prospective["unique_properties"])
                    < DATA_INTEGRITY_MIN_PROPERTIES,
                    f"needs {DATA_INTEGRITY_MIN_PROPERTIES} independent properties",
                ),
                (
                    int(prospective["observation_days"]) < PRELIMINARY_MIN_DAYS,
                    f"preliminary review needs {PRELIMINARY_MIN_DAYS} calendar days",
                ),
                (
                    not preliminary_ready,
                    "ADR-0014 preliminary prospective review gate is not met",
                ),
            )
            if condition
        ],
    }

"""Promotion policy for experimental candidate pricing zones.

A map boundary is not a pricing zone. Candidate zones default to experimental
diagnostics and can only move toward pricing use when category-specific evidence
passes support, validation, concentration, temporal, and review gates.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import pandas as pd

from realbooks_cost_model.geo.taxonomy import GeoPricingRole, GeoValidationStatus
from realbooks_cost_model.geo.zone_validation_result import ZoneValidationResult


ZoneValidationStatus = GeoValidationStatus
"""Compatibility alias for the controlled geography validation taxonomy."""


class ZoneSupportStatus(StrEnum):
    """Controlled support-strength labels."""

    INSUFFICIENT_SUPPORT = "insufficient_support"
    WEAK_SUPPORT = "weak_support"
    MODERATE_SUPPORT = "moderate_support"
    STRONG_SUPPORT = "strong_support"


@dataclass(frozen=True)
class ZonePromotionThresholds:
    """Configurable promotion thresholds."""

    min_zone_transactions: int = 50
    min_zone_service_transactions: int = 10
    min_vendors: int = 3
    min_properties: int = 10
    min_time_months: int = 6
    min_mae_improvement_pct: float = 0.05
    max_top_vendor_share: float = 0.60
    require_grouped_validation: bool = True
    require_temporal_validation: bool = True
    require_business_explanation: bool = True
    require_repeated_evaluations_for_canonical: bool = True


@dataclass(frozen=True)
class ZonePromotionDecision:
    """Promotion decision with blockers and metadata."""

    validation_status: str
    pricing_role: str
    support_status: str
    promotion_eligible: bool
    promotion_blockers: tuple[str, ...]
    evaluation_version: str
    candidate_zone_version: str


def get_default_zone_status() -> dict[str, str | bool | tuple[str, ...]]:
    """Default status for every candidate zone before evaluation."""
    return {
        "validation_status": ZoneValidationStatus.EXPERIMENTAL.value,
        "pricing_role": GeoPricingRole.CANDIDATE_FEATURE.value,
        "promotion_eligible": False,
        "promotion_blockers": ("not_evaluated",),
    }


def evaluate_zone_support(
    support_count: int,
    vendor_count: int = 0,
    property_count: int = 0,
    thresholds: ZonePromotionThresholds = ZonePromotionThresholds(),
) -> str:
    """Classify support strength for a zone-service pair."""
    if support_count < thresholds.min_zone_service_transactions:
        return ZoneSupportStatus.INSUFFICIENT_SUPPORT.value
    if vendor_count < thresholds.min_vendors or property_count < thresholds.min_properties:
        return ZoneSupportStatus.WEAK_SUPPORT.value
    if support_count < thresholds.min_zone_transactions:
        return ZoneSupportStatus.MODERATE_SUPPORT.value
    return ZoneSupportStatus.STRONG_SUPPORT.value


def evaluate_zone_promotion_eligibility(
    *,
    support_count: int,
    vendor_count: int,
    property_count: int,
    top_vendor_share: float | None,
    time_span_months: float | None,
    mae_improvement_pct: float | None,
    grouped_validation_passed: bool = False,
    temporal_validation_passed: bool | None = None,
    business_explanation_documented: bool = False,
    repeated_evaluation_count: int = 1,
    requested_status: str | None = None,
    thresholds: ZonePromotionThresholds = ZonePromotionThresholds(),
    evaluation_version: str = "unknown",
    candidate_zone_version: str = "unknown",
) -> ZonePromotionDecision:
    """Evaluate staged promotion eligibility for a zone-service pair."""
    support_status = evaluate_zone_support(support_count, vendor_count, property_count, thresholds)
    blockers: list[str] = []
    if support_status == ZoneSupportStatus.INSUFFICIENT_SUPPORT.value:
        blockers.append("insufficient_zone_service_support")
    if vendor_count < thresholds.min_vendors:
        blockers.append("insufficient_vendor_count")
    if property_count < thresholds.min_properties:
        blockers.append("insufficient_property_count")
    if top_vendor_share is not None and top_vendor_share > thresholds.max_top_vendor_share:
        blockers.append("top_vendor_share_exceeds_threshold")
    if time_span_months is None:
        if thresholds.require_temporal_validation:
            blockers.append("temporal_validation_unavailable")
    elif time_span_months < thresholds.min_time_months:
        blockers.append("insufficient_time_span")
    if mae_improvement_pct is None:
        blockers.append("missing_out_of_sample_mae_improvement")
    elif mae_improvement_pct < thresholds.min_mae_improvement_pct:
        blockers.append("mae_improvement_below_threshold")
    if thresholds.require_grouped_validation and not grouped_validation_passed:
        blockers.append("grouped_validation_required")
    if temporal_validation_passed is False:
        blockers.append("temporal_validation_failed")
    if thresholds.require_business_explanation and not business_explanation_documented:
        blockers.append("business_explanation_required")

    if requested_status == ZoneValidationStatus.CANONICAL_VALIDATED.value:
        if thresholds.require_repeated_evaluations_for_canonical and repeated_evaluation_count < 2:
            blockers.append("canonical_requires_repeated_evaluations")
        status = (
            ZoneValidationStatus.CANONICAL_VALIDATED.value
            if not blockers
            else _blocked_status(support_status, blockers)
        )
    elif blockers:
        status = _blocked_status(support_status, blockers)
    elif support_status in {ZoneSupportStatus.MODERATE_SUPPORT.value, ZoneSupportStatus.STRONG_SUPPORT.value}:
        status = ZoneValidationStatus.PROVISIONALLY_VALIDATED.value
    else:
        status = ZoneValidationStatus.UNDER_REVIEW.value

    pricing_role = (
        GeoPricingRole.CANONICAL_PRICING_ZONE.value
        if status == ZoneValidationStatus.CANONICAL_VALIDATED.value
        else GeoPricingRole.CANDIDATE_FEATURE.value
    )
    return ZonePromotionDecision(
        validation_status=status,
        pricing_role=pricing_role,
        support_status=support_status,
        promotion_eligible=status in {
            ZoneValidationStatus.PROVISIONALLY_VALIDATED.value,
            ZoneValidationStatus.CANONICAL_VALIDATED.value,
        },
        promotion_blockers=tuple(dict.fromkeys(blockers)),
        evaluation_version=evaluation_version,
        candidate_zone_version=candidate_zone_version,
    )


def explain_promotion_decision(decision: ZonePromotionDecision) -> str:
    """Return a concise stakeholder-safe explanation."""
    if decision.promotion_eligible:
        return (
            f"Zone-service pair is {decision.validation_status}; use remains "
            "controlled by validation status and documented evidence gates."
        )
    blockers = ", ".join(decision.promotion_blockers) or "not_evaluated"
    return f"Zone-service pair is not eligible for promotion: {blockers}."


def zone_validation_from_records(
    records: pd.DataFrame,
    zone_id: str,
    zone_name: str,
    service_category: str,
    subcategory: str | None = None,
    thresholds: ZonePromotionThresholds = ZonePromotionThresholds(),
    evaluation_version: str = "unknown",
    candidate_zone_version: str = "unknown",
) -> ZoneValidationResult:
    """Build a validation result from records for one zone/category segment."""
    segment = records.copy()
    if "candidate_pricing_zone" in segment.columns:
        segment = segment[segment["candidate_pricing_zone"].astype(str) == zone_id]
    if "service_category" in segment.columns:
        segment = segment[segment["service_category"].astype(str).str.lower() == service_category.lower()]
    if subcategory and "subcategory" in segment.columns:
        segment = segment[segment["subcategory"].astype(str).str.lower() == subcategory.lower()]
    support = int(len(segment))
    vendor_col = _first_present(segment, ("vendor_id", "vendor_name", "vendor"))
    property_col = _first_present(segment, ("property_id", "job_id", "project_id", "property_address"))
    vendor_count = int(segment[vendor_col].nunique()) if vendor_col else 0
    property_count = int(segment[property_col].nunique()) if property_col else 0
    top_vendor_share = _top_share(segment[vendor_col]) if vendor_col else None
    date_min, date_max, months = _date_span(segment)
    decision = evaluate_zone_promotion_eligibility(
        support_count=support,
        vendor_count=vendor_count,
        property_count=property_count,
        top_vendor_share=top_vendor_share,
        time_span_months=months,
        mae_improvement_pct=None,
        grouped_validation_passed=False,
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
        time_span_months=months,
        validation_status=decision.validation_status,
        pricing_role=decision.pricing_role,
        support_status=decision.support_status,
        promotion_eligible=decision.promotion_eligible,
        promotion_blockers=decision.promotion_blockers,
        warning_or_limitation=explain_promotion_decision(decision),
    )


def _blocked_status(support_status: str, blockers: list[str]) -> str:
    if "mae_improvement_below_threshold" in blockers:
        return ZoneValidationStatus.REJECTED.value
    if support_status == ZoneSupportStatus.INSUFFICIENT_SUPPORT.value:
        return ZoneValidationStatus.INSUFFICIENT_SUPPORT.value
    return ZoneValidationStatus.UNDER_REVIEW.value


def _first_present(df: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    return next((column for column in candidates if column in df.columns), None)


def _top_share(series: pd.Series) -> float | None:
    if series.empty:
        return None
    counts = series.dropna().astype(str).value_counts()
    if counts.empty:
        return None
    return float(counts.iloc[0] / counts.sum())


def _date_span(df: pd.DataFrame) -> tuple[str | None, str | None, float | None]:
    if "transaction_date" not in df.columns:
        return None, None, None
    dates = pd.to_datetime(df["transaction_date"], errors="coerce").dropna()
    if dates.empty:
        return None, None, None
    date_min = dates.min()
    date_max = dates.max()
    return date_min.date().isoformat(), date_max.date().isoformat(), float((date_max - date_min).days / 30.4375)

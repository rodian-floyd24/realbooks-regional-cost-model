"""Central governed product policy for positive-billing predictions.

The fitted estimator determines evidence. This module alone decides whether
that evidence may be presented as a planning estimate, which product status
applies, and how interval severity changes communication.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb


SERVING_POLICY_VERSION = "positive-billing-serving-policy.v1"
EVIDENCE_POLICY_VERSION = "artifact-support-routing.v1"
FEATURE_CONTRACT_VERSION = "category-subcategory-request-features.v1"
DESCRIPTIVE_REFERENCE_LABEL = "DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE"


class ProductStatus(StrEnum):
    PLANNING_ESTIMATE_AVAILABLE = "PLANNING_ESTIMATE_AVAILABLE"
    LOW_CONFIDENCE_PLANNING_ESTIMATE = "LOW_CONFIDENCE_PLANNING_ESTIMATE"
    CATEGORY_LEVEL_PLANNING_ESTIMATE = "CATEGORY_LEVEL_PLANNING_ESTIMATE"
    ABSTAIN_INSUFFICIENT_EVIDENCE = "ABSTAIN_INSUFFICIENT_EVIDENCE"
    ABSTAIN_UNVALIDATED_GRAIN = "ABSTAIN_UNVALIDATED_GRAIN"


@dataclass(frozen=True)
class ServingPolicyDecision:
    estimate_available: bool
    product_status: ProductStatus
    point_estimate: float | None
    interval_low: float | None
    interval_high: float | None
    interval_method: str
    interval_utility: iu.IntervalUtilityResult
    confidence_level: str
    status_explanation: str
    next_action_title: str
    next_action_body: str
    estimate_use_tier: str
    warnings: tuple[str, ...]
    manual_review_reasons: tuple[str, ...]
    descriptive_reference_value: float | None = None


def apply_positive_billing_serving_policy(
    prediction: pb.PositiveBillingPrediction,
) -> ServingPolicyDecision:
    """Map fitted evidence to one product behavior with abstention precedence."""

    tier = prediction.evidence_tier
    if tier == pb.EvidenceTier.global_fallback:
        return ServingPolicyDecision(
            estimate_available=False,
            product_status=ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE,
            point_estimate=None,
            interval_low=None,
            interval_high=None,
            interval_method="not_available_abstained",
            interval_utility=iu.unavailable_interval_utility(
                "Global fallback abstains before interval-severity evaluation."
            ),
            confidence_level="none",
            status_explanation=(
                "The system lacks sufficiently relevant category-level evidence "
                "for a validated numerical prediction."
            ),
            next_action_title="Estimate unavailable",
            next_action_body=(
                "Provide a recognized service category and, when possible, a "
                "controlled subcategory or obtain external pricing evidence."
            ),
            estimate_use_tier="manual_review",
            warnings=(
                "No validated point estimate or predictive interval is available.",
            ),
            manual_review_reasons=(
                "global fallback abstained because category-level evidence is unavailable",
            ),
            descriptive_reference_value=prediction.point_estimate,
        )

    utility = iu.evaluate_interval_utility(
        prediction.point_estimate,
        prediction.interval_low,
        prediction.interval_high,
    )
    interval_warning = (
        (f"{utility.warning_code}: {utility.explanation}",)
        if utility.warning_status and utility.warning_code
        else ()
    )
    severity_review = (
        ("predictive interval is very broad relative to the point estimate",)
        if utility.severity == iu.IntervalSeverity.VERY_BROAD.value
        else ()
    )

    if tier == pb.EvidenceTier.supported_subcategory:
        low_confidence = prediction.confidence in {"low", "none"}
        return ServingPolicyDecision(
            estimate_available=True,
            product_status=ProductStatus.PLANNING_ESTIMATE_AVAILABLE,
            point_estimate=prediction.point_estimate,
            interval_low=prediction.interval_low,
            interval_high=prediction.interval_high,
            interval_method="fixed_tail_log_split_conformal_90pct",
            interval_utility=utility,
            confidence_level=prediction.confidence,
            status_explanation=(
                "The recognized subcategory meets the governed support threshold; "
                "the selected partial-pooling formula still applies."
            ),
            next_action_title=(
                "Get a written quote before budgeting"
                if low_confidence
                else "Controlled planning estimate available"
            ),
            next_action_body=(
                "The supported evidence tier is available for controlled planning, "
                "but this request's confidence diagnostics require a written quote "
                "before committing a budget."
                if low_confidence
                else "Use this as an internal planning range, not a quote or guaranteed price."
            ),
            estimate_use_tier=(
                "written_quote_required"
                if low_confidence
                else (
                    "manual_review"
                    if utility.severity == iu.IntervalSeverity.VERY_BROAD.value
                    else "planning_allowance"
                )
            ),
            warnings=interval_warning,
            manual_review_reasons=severity_review,
        )

    if tier == pb.EvidenceTier.partially_pooled_subcategory:
        return ServingPolicyDecision(
            estimate_available=True,
            product_status=ProductStatus.LOW_CONFIDENCE_PLANNING_ESTIMATE,
            point_estimate=prediction.point_estimate,
            interval_low=prediction.interval_low,
            interval_high=prediction.interval_high,
            interval_method="fixed_tail_log_split_conformal_90pct",
            interval_utility=utility,
            confidence_level="low",
            status_explanation=(
                "The requested subcategory has limited direct evidence and borrows "
                "materially from its parent category. Retrospective property-holdout "
                "MAE was $802.64 versus $327.63 for supported subcategories, and "
                "coverage was 89.39%, slightly below the nominal 90% target."
            ),
            next_action_title="Get a written quote before budgeting",
            next_action_body=(
                "Use only for early planning and obtain external pricing evidence "
                "before committing a budget."
            ),
            estimate_use_tier="written_quote_required",
            warnings=(
                "Limited subcategory evidence; the estimate is partially pooled.",
            )
            + interval_warning,
            manual_review_reasons=(
                "recognized subcategory has limited direct evidence",
            )
            + severity_review,
        )

    if tier == pb.EvidenceTier.parent_category_fallback:
        return ServingPolicyDecision(
            estimate_available=True,
            product_status=ProductStatus.CATEGORY_LEVEL_PLANNING_ESTIMATE,
            point_estimate=prediction.point_estimate,
            interval_low=prediction.interval_low,
            interval_high=prediction.interval_high,
            interval_method="fixed_tail_log_split_conformal_90pct",
            interval_utility=utility,
            confidence_level="low",
            status_explanation=(
                "The requested subcategory was unavailable, unknown, or unsupported. "
                "The estimate uses broader parent-category evidence and is less "
                "scope-specific. Favorable natural-validation MAE does not prove "
                "that fallback is superior."
            ),
            next_action_title="Get a written quote before budgeting",
            next_action_body=(
                "Treat this as a broad category planning estimate and obtain more "
                "scope-specific external evidence before budgeting."
            ),
            estimate_use_tier="written_quote_required",
            warnings=(
                "Category-level fallback used; independent subcategory precision is unavailable.",
            )
            + interval_warning,
            manual_review_reasons=(
                "requested subcategory is represented only by parent-category evidence",
            )
            + severity_review,
        )

    raise ValueError(f"unsupported evidence tier: {tier}")

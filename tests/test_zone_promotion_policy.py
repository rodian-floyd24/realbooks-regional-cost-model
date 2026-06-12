from realbooks_cost_model.geo.taxonomy import GeoPricingRole
from realbooks_cost_model.geo.zone_promotion_policy import (
    ZonePromotionThresholds,
    ZoneValidationStatus,
    evaluate_zone_promotion_eligibility,
    evaluate_zone_support,
    get_default_zone_status,
)


def test_candidate_zones_default_to_experimental_candidate_feature():
    status = get_default_zone_status()

    assert status["validation_status"] == ZoneValidationStatus.EXPERIMENTAL.value
    assert status["pricing_role"] == GeoPricingRole.CANDIDATE_FEATURE.value
    assert not status["promotion_eligible"]


def test_insufficient_observations_block_promotion():
    decision = evaluate_zone_promotion_eligibility(
        support_count=5,
        vendor_count=3,
        property_count=10,
        top_vendor_share=0.3,
        time_span_months=12,
        mae_improvement_pct=0.10,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
    )

    assert decision.validation_status == ZoneValidationStatus.INSUFFICIENT_SUPPORT.value
    assert "insufficient_zone_service_support" in decision.promotion_blockers


def test_high_top_vendor_share_blocks_promotion():
    decision = evaluate_zone_promotion_eligibility(
        support_count=60,
        vendor_count=3,
        property_count=20,
        top_vendor_share=0.75,
        time_span_months=12,
        mae_improvement_pct=0.10,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
    )

    assert not decision.promotion_eligible
    assert "top_vendor_share_exceeds_threshold" in decision.promotion_blockers


def test_no_grouped_validation_blocks_canonical():
    decision = evaluate_zone_promotion_eligibility(
        support_count=100,
        vendor_count=6,
        property_count=30,
        top_vendor_share=0.30,
        time_span_months=12,
        mae_improvement_pct=0.10,
        grouped_validation_passed=False,
        temporal_validation_passed=True,
        business_explanation_documented=True,
        requested_status=ZoneValidationStatus.CANONICAL_VALIDATED.value,
    )

    assert decision.validation_status != ZoneValidationStatus.CANONICAL_VALIDATED.value
    assert "grouped_validation_required" in decision.promotion_blockers


def test_zone_can_become_under_review_when_support_is_adequate_but_evidence_missing():
    decision = evaluate_zone_promotion_eligibility(
        support_count=25,
        vendor_count=3,
        property_count=10,
        top_vendor_share=0.30,
        time_span_months=12,
        mae_improvement_pct=None,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
    )

    assert decision.validation_status == ZoneValidationStatus.UNDER_REVIEW.value
    assert "missing_out_of_sample_mae_improvement" in decision.promotion_blockers


def test_zone_can_become_provisionally_validated_when_gates_pass():
    decision = evaluate_zone_promotion_eligibility(
        support_count=60,
        vendor_count=4,
        property_count=15,
        top_vendor_share=0.40,
        time_span_months=12,
        mae_improvement_pct=0.08,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
    )

    assert decision.validation_status == ZoneValidationStatus.PROVISIONALLY_VALIDATED.value
    assert decision.promotion_eligible


def test_zone_cannot_become_canonical_in_one_evaluation_cycle():
    decision = evaluate_zone_promotion_eligibility(
        support_count=100,
        vendor_count=6,
        property_count=30,
        top_vendor_share=0.30,
        time_span_months=18,
        mae_improvement_pct=0.12,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
        requested_status=ZoneValidationStatus.CANONICAL_VALIDATED.value,
        repeated_evaluation_count=1,
    )

    assert decision.validation_status != ZoneValidationStatus.CANONICAL_VALIDATED.value
    assert "canonical_requires_repeated_evaluations" in decision.promotion_blockers


def test_zone_can_become_canonical_after_repeated_passing_evaluations():
    decision = evaluate_zone_promotion_eligibility(
        support_count=100,
        vendor_count=6,
        property_count=30,
        top_vendor_share=0.30,
        time_span_months=18,
        mae_improvement_pct=0.12,
        grouped_validation_passed=True,
        temporal_validation_passed=True,
        business_explanation_documented=True,
        requested_status=ZoneValidationStatus.CANONICAL_VALIDATED.value,
        repeated_evaluation_count=2,
    )

    assert decision.validation_status == ZoneValidationStatus.CANONICAL_VALIDATED.value
    assert decision.pricing_role == GeoPricingRole.CANONICAL_PRICING_ZONE.value
    assert decision.promotion_eligible


def test_support_status_labels_are_distinct():
    thresholds = ZonePromotionThresholds()

    assert evaluate_zone_support(5, 1, 1, thresholds) == "insufficient_support"
    assert evaluate_zone_support(10, 1, 10, thresholds) == "weak_support"
    assert evaluate_zone_support(20, 3, 10, thresholds) == "moderate_support"
    assert evaluate_zone_support(50, 3, 10, thresholds) == "strong_support"

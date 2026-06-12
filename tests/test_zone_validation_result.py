from realbooks_cost_model.geo.zone_validation_result import ZoneValidationResult


def test_zone_validation_result_serializes_category_specific_fields():
    result = ZoneValidationResult(
        zone_id="CAND_SARASOTA_CORE_COASTAL",
        zone_name="Sarasota Core / Coastal",
        service_category="painting",
        subcategory="exterior_painting",
        support_count=25,
        vendor_count=4,
        property_count=12,
        top_vendor_share=0.4,
        baseline_mae=100.0,
        zone_mae=90.0,
        mae_improvement_pct=0.10,
        zone_multiplier=1.1,
        validation_status="under_review",
        support_status="moderate_support",
        promotion_blockers=("business_explanation_required",),
    )

    payload = result.to_dict()

    assert payload["zone_id"] == "CAND_SARASOTA_CORE_COASTAL"
    assert payload["service_category"] == "painting"
    assert payload["subcategory"] == "exterior_painting"
    assert payload["promotion_blockers"] == ("business_explanation_required",)

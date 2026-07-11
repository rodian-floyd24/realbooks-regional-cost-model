import pandas as pd

from realbooks_cost_model.geo.zone_promotion_policy import ZoneValidationStatus
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


def _zone_transactions(count: int = 16) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "service_category": "flooring",
                "zip_code": "34232",
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "observed_cost": 1000 + index,
            }
            for index in range(count)
        ]
    )


def _reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "zip_code": "34233",
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
            },
            {
                "zip_code": "34232",
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
            },
        ]
    )


def test_resolver_blocks_zone_pricing_when_validation_not_supplied():
    """Conservative by default: no validation results -> zone never prices."""
    result = resolve_price_for_location(
        "flooring",
        "34233",
        _zone_transactions(16),
        _reference(),
        min_support_config={"nearest_zip": 100, "county": 100, "cbsa": 100, "state": 100},
    )

    assert result["selected_geo_level"] == "service_category_baseline"
    assert any(
        item["geo_level"] == "zone"
        and item["decision"] == "rejected"
        and item["reason"] == "zone_validation_not_supplied"
        for item in result["fallback_trace"]
    )
    assert "no zone-validation results were supplied" in " ".join(result["warnings"])
    assert "ZONE_VALIDATION_NOT_SUPPLIED" in result["warning_codes"]


def test_resolver_allows_canonical_validated_zone_without_opt_in_flag():
    validation = pd.DataFrame(
        [
            {
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "service_category": "flooring",
                "validation_status": ZoneValidationStatus.CANONICAL_VALIDATED.value,
                "pricing_role": "canonical_pricing_zone",
                "support_count": 16,
                "promotion_eligible": True,
                "promotion_blockers": (),
                "warning_or_limitation": None,
            }
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "34233",
        _zone_transactions(16),
        _reference(),
        min_support_config={"nearest_zip": 100},
        zone_validation_results=validation,
    )

    assert result["selected_geo_level"] == "zone"
    assert result["zone_validation_status"] == ZoneValidationStatus.CANONICAL_VALIDATED.value


def test_resolver_does_not_use_experimental_zone_when_validation_is_supplied():
    validation = pd.DataFrame(
        [
            {
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "service_category": "flooring",
                "validation_status": ZoneValidationStatus.EXPERIMENTAL.value,
                "pricing_role": "candidate_feature",
                "support_count": 16,
                "promotion_eligible": False,
                "promotion_blockers": ("not_validated",),
                "warning_or_limitation": "experimental only",
            }
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "34233",
        _zone_transactions(16),
        _reference(),
        min_support_config={"nearest_zip": 100, "county": 100, "cbsa": 100, "state": 100},
        zone_validation_results=validation,
    )

    assert result["selected_geo_level"] == "service_category_baseline"
    assert any(item["geo_level"] == "zone" and item["decision"] == "rejected" for item in result["fallback_trace"])
    assert "diagnostics only" in " ".join(result["warnings"])


def test_resolver_can_use_provisionally_validated_zone_when_enabled():
    validation = pd.DataFrame(
        [
            {
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "service_category": "flooring",
                "validation_status": ZoneValidationStatus.PROVISIONALLY_VALIDATED.value,
                "pricing_role": "candidate_feature",
                "support_count": 16,
                "promotion_eligible": True,
                "promotion_blockers": (),
                "warning_or_limitation": "provisional only",
            }
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "34233",
        _zone_transactions(16),
        _reference(),
        min_support_config={"nearest_zip": 100},
        zone_validation_results=validation,
        enable_provisionally_validated_zones=True,
    )

    assert result["selected_geo_level"] == "zone"
    assert result["zone_validation_status"] == ZoneValidationStatus.PROVISIONALLY_VALIDATED.value
    assert result["zone_promotion_eligible"]


def test_resolver_includes_zone_promotion_blockers_for_zone_output():
    validation = pd.DataFrame(
        [
            {
                "zone_id": "CAND_SARASOTA_CORE_COASTAL",
                "service_category": "flooring",
                "validation_status": ZoneValidationStatus.PROVISIONALLY_VALIDATED.value,
                "pricing_role": "candidate_feature",
                "support_count": 16,
                "promotion_eligible": True,
                "promotion_blockers": ("use_with_warning",),
                "warning_or_limitation": "moderate confidence",
            }
        ]
    )

    result = resolve_price_for_location(
        "flooring",
        "34233",
        _zone_transactions(16),
        _reference(),
        min_support_config={"nearest_zip": 100},
        zone_validation_results=validation,
        enable_provisionally_validated_zones=True,
    )

    assert result["zone_support_count"] == 16
    assert result["zone_service_support_count"] == 16
    assert result["zone_promotion_blockers"] == ("use_with_warning",)
    assert result["zone_warning_or_limitation"] == "moderate confidence"

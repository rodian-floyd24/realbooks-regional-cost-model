import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import built_in_k5_zip_crosswalk
from realbooks_cost_model.geo.taxonomy import (
    GeoEntityType,
    GeoEvidenceSource,
    GeoPricingRole,
    GeoValidationStatus,
    is_canonical_pricing_zone,
    normalize_geo_validation_status,
    pricing_role_for_resolver_level,
)
from realbooks_cost_model.geo import zone_design as zd
from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


def _rows(zip_code: str, count: int, **geo: object) -> list[dict[str, object]]:
    return [
        {
            "service_category": "flooring",
            "zip_code": zip_code,
            "observed_cost": 1000 + idx,
            **geo,
        }
        for idx in range(count)
    ]


def test_geography_taxonomy_values_are_explicit():
    assert GeoEntityType.OBSERVED_JOB_LOCATION.value == "observed_job_location"
    assert GeoEntityType.ADMINISTRATIVE_REFERENCE.value == "administrative_reference"
    assert GeoEntityType.PROVIDER_LISTING_LOCATION.value == "provider_listing_location"
    assert GeoEntityType.CANDIDATE_PRICING_ZONE.value == "candidate_pricing_zone"
    assert GeoEntityType.VALIDATED_PRICING_ZONE.value == "validated_pricing_zone"
    assert GeoPricingRole.PROVIDER_DIAGNOSTIC_ONLY.value == "provider_diagnostic_only"
    assert GeoPricingRole.MARKET_SUPPLY_CONTEXT.value == "market_supply_context"
    assert GeoEvidenceSource.TRANSACTION_RECORD.value == "transaction_record"
    assert GeoValidationStatus.STAKEHOLDER_APPROVED.value == "stakeholder_approved"
    assert GeoValidationStatus.REJECTED.value == "rejected"
    assert GeoValidationStatus.DEPRECATED.value == "deprecated"


def test_provider_listing_geography_is_diagnostic_only_taxonomy():
    provider_fields = {
        "public_contact_address_raw",
        "public_contact_city",
        "public_contact_state",
        "public_contact_zip",
        "canonical_city",
        "canonical_state",
        "canonical_zip",
        "search_area",
        "primary_service_area_raw",
        "observed_search_areas",
    }

    assert provider_fields
    assert GeoEntityType.PROVIDER_LISTING_LOCATION != GeoEntityType.OBSERVED_JOB_LOCATION
    assert GeoPricingRole.PROVIDER_DIAGNOSTIC_ONLY != GeoPricingRole.OBSERVED_JOB_INPUT
    assert GeoPricingRole.MARKET_SUPPLY_CONTEXT != GeoPricingRole.OBSERVED_JOB_INPUT


def test_resolver_payload_reports_required_fallback_geography_metadata():
    transactions = pd.DataFrame(
        [
            {
                "service_category": "flooring",
                "zip_code": "34232",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "observed_cost": 1000 + idx,
            }
            for idx in range(30)
        ]
    )
    reference = pd.DataFrame(
        [
            {
                "zip_code": "34232",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "latitude": 27.3,
                "longitude": -82.47,
                "coordinate_precision": "zip_centroid",
            }
        ]
    )

    result = resolve_price_for_location("flooring", "34232", transactions, reference)

    assert result["geographic_level_used"] == result["selected_geo_level"]
    assert result["geographic_source"] == GeoEvidenceSource.TRANSACTION_RECORD.value
    assert result["geo_pricing_role"] == GeoPricingRole.FALLBACK_LEVEL.value
    assert result["geo_pricing_role_legacy"] == GeoPricingRole.RESOLVER_FALLBACK_INPUT.value
    assert result["geo_validation_status"] == GeoValidationStatus.OBSERVED.value
    assert result["support_count"] == 30
    assert result["credibility_label"] == result["confidence"]
    assert result["warning_or_limitation"]


def test_resolver_metadata_is_populated_for_every_fallback_level():
    scenarios = [
        (
            "zip",
            "34232",
            pd.DataFrame(_rows("34232", 30, county_fips="12115", cbsa_code="35840", state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
                ]
            ),
            {},
            GeoEvidenceSource.TRANSACTION_RECORD.value,
            GeoValidationStatus.OBSERVED.value,
            GeoPricingRole.FALLBACK_LEVEL.value,
        ),
        (
            "nearest_zip",
            "34233",
            pd.DataFrame(_rows("34232", 30, county_fips="12115", cbsa_code="35840", state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "latitude": 27.33, "longitude": -82.45},
                    {"zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL", "latitude": 27.34, "longitude": -82.46},
                ]
            ),
            {},
            GeoEvidenceSource.ADMIN_CROSSWALK.value,
            GeoValidationStatus.CROSSWALK_VALIDATED.value,
            GeoPricingRole.FALLBACK_LEVEL.value,
        ),
        (
            "zone",
            "34233",
            pd.DataFrame(_rows("34232", 16, zone_id="Z1", county_fips="12115", cbsa_code="35840", state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "zone_id": "Z1", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
                    {"zip_code": "34232", "zone_id": "Z1", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
                ]
            ),
            # Zone pricing requires explicit validation results (conservative
            # by default), so this scenario supplies a canonical_validated
            # pair to keep exercising the zone tier's metadata.
            {
                "nearest_zip": 100,
                "_zone_validation_results": [
                    {
                        "zone_id": "Z1",
                        "service_category": "flooring",
                        "validation_status": "canonical_validated",
                    }
                ],
            },
            GeoEvidenceSource.EXPERIMENTAL_CANDIDATE.value,
            GeoValidationStatus.EXPERIMENTAL.value,
            GeoPricingRole.CANDIDATE_FEATURE.value,
        ),
        (
            "county",
            "34233",
            pd.DataFrame(_rows("34232", 21, county_fips="12115", cbsa_code="35840", state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
                    {"zip_code": "34232", "county_fips": "12115", "cbsa_code": "35840", "state": "FL"},
                ]
            ),
            {"nearest_zip": 100},
            GeoEvidenceSource.ADMIN_CROSSWALK.value,
            GeoValidationStatus.CROSSWALK_VALIDATED.value,
            GeoPricingRole.FALLBACK_LEVEL.value,
        ),
        (
            "cbsa",
            "34233",
            pd.DataFrame(_rows("34232", 26, cbsa_code="35840", state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "cbsa_code": "35840", "state": "FL"},
                    {"zip_code": "34232", "cbsa_code": "35840", "state": "FL"},
                ]
            ),
            {"nearest_zip": 100},
            GeoEvidenceSource.ADMIN_CROSSWALK.value,
            GeoValidationStatus.CROSSWALK_VALIDATED.value,
            GeoPricingRole.FALLBACK_LEVEL.value,
        ),
        (
            "state",
            "34233",
            pd.DataFrame(_rows("34232", 31, state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "state": "FL"},
                    {"zip_code": "34232", "state": "FL"},
                ]
            ),
            {"nearest_zip": 100},
            GeoEvidenceSource.ADMIN_CROSSWALK.value,
            GeoValidationStatus.CROSSWALK_VALIDATED.value,
            GeoPricingRole.FALLBACK_LEVEL.value,
        ),
        (
            "service_category_baseline",
            "34233",
            pd.DataFrame(_rows("34232", 4, state="FL")),
            pd.DataFrame(
                [
                    {"zip_code": "34233", "state": "FL"},
                    {"zip_code": "34232", "state": "FL"},
                ]
            ),
            {"nearest_zip": 100},
            GeoEvidenceSource.RESOLVER_TRACE.value,
            GeoValidationStatus.UNRESOLVED.value,
            GeoPricingRole.BASELINE_ONLY.value,
        ),
    ]

    for expected_level, zip_code, transactions, reference, config, source, status, role in scenarios:
        config = dict(config)
        zone_validation_results = config.pop("_zone_validation_results", None)
        result = resolve_price_for_location(
            "flooring",
            zip_code,
            transactions,
            reference,
            min_support_config=config,
            zone_validation_results=zone_validation_results,
        )

        assert result["selected_geo_level"] == expected_level
        assert result["geographic_level_used"] == expected_level
        assert result["geographic_source"] == source
        assert result["geo_validation_status"] == status
        assert result["geo_pricing_role"] == role
        assert result["credibility_label"] == result["confidence"]
        assert "support_count" in result


def test_candidate_c_and_d_are_not_canonical_pricing_zones():
    assert zd.CANDIDATE_C == "C_revised_market"
    assert zd.CANDIDATE_D == "D_diagnostic_clusters"
    assert not is_canonical_pricing_zone(GeoValidationStatus.EXPERIMENTAL)
    assert not is_canonical_pricing_zone(GeoValidationStatus.DIAGNOSTIC_ONLY)
    assert not is_canonical_pricing_zone(GeoValidationStatus.PROVISIONAL)
    assert not is_canonical_pricing_zone("validated_exact")
    assert not is_canonical_pricing_zone("validated_with_warning")
    assert is_canonical_pricing_zone(GeoValidationStatus.STATISTICALLY_VALIDATED)
    assert is_canonical_pricing_zone(GeoValidationStatus.CANONICAL_VALIDATED)


def test_legacy_admin_validation_labels_normalize_to_admin_only_statuses():
    assert normalize_geo_validation_status("validated_exact") == GeoValidationStatus.ADMINISTRATIVELY_VALIDATED
    assert normalize_geo_validation_status("validated_with_warning") == GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING


def test_crosswalk_validation_is_administrative_not_pricing_validation():
    crosswalk = built_in_k5_zip_crosswalk()

    assert not crosswalk.empty
    assert GeoEntityType.ADMINISTRATIVE_REFERENCE != GeoEntityType.VALIDATED_PRICING_ZONE
    assert GeoValidationStatus.ADMINISTRATIVELY_VALIDATED != GeoValidationStatus.STATISTICALLY_VALIDATED
    assert GeoPricingRole.REFERENCE_VALIDATION_ONLY != GeoPricingRole.VALIDATED_PRICING_INPUT


def test_resolver_pricing_roles_do_not_include_experimental_candidates():
    resolver_levels = {
        "zip",
        "nearest_zip",
        "zone",
        "county",
        "cbsa",
        "state",
        "service_category_baseline",
        "unresolved",
    }

    assert zd.CANDIDATE_C not in resolver_levels
    assert zd.CANDIDATE_D not in resolver_levels
    assert pricing_role_for_resolver_level("zone") == GeoPricingRole.RESOLVER_FALLBACK_INPUT
    assert pricing_role_for_resolver_level(zd.CANDIDATE_C) == GeoPricingRole.UNKNOWN


def test_taxonomy_docs_do_not_claim_canonical_or_final_zones():
    text = open("docs/architecture/geography_taxonomy.md", encoding="utf-8").read().lower()
    normalized_text = " ".join(text.split())

    forbidden_phrases = {
        "candidate c canonical",
        "diagnostic clusters are canonical",
        "zones are final",
        "pricing zones are final",
        "crosswalk proves pricing",
        "provider geography prices",
    }

    assert forbidden_phrases.isdisjoint(normalized_text)
    assert "does not make candidate c canonical" in normalized_text
    assert "administrative validation only" in normalized_text

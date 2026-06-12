"""Experimental local-market candidate pricing-zone vocabulary.

These zones are human-designed hypotheses for Sarasota/Venice/Bradenton area
analysis. They are not canonical pricing zones and must not be promoted without
explicit out-of-sample evidence gates and stakeholder review.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from realbooks_cost_model.geo.geography_schema import CandidatePricingZone
from realbooks_cost_model.geo.taxonomy import GeoPricingRole, GeoValidationStatus
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


EXPERIMENTAL_PRICING_ROLE = GeoPricingRole.CANDIDATE_FEATURE.value
EXPERIMENTAL_VALIDATION_STATUS = GeoValidationStatus.EXPERIMENTAL.value


@lru_cache(maxsize=1)
def get_local_candidate_pricing_zones() -> tuple[CandidatePricingZone, ...]:
    """Return the current experimental local candidate-zone vocabulary."""
    common_limitations = (
        "Experimental hypothesis only; not a canonical pricing market.",
        "Requires grouped out-of-sample validation before pricing promotion.",
        "ZIP coverage is intentionally incomplete where the repo lacks evidence.",
    )
    return (
        CandidatePricingZone(
            zone_id="CAND_SARASOTA_CORE_COASTAL",
            zone_name="Sarasota Core / Coastal",
            included_zips=("34232", "34236", "34239", "34242"),
            assumption_basis=(
                "Existing Sarasota provisional mappings and observed K5 ZIPs.",
                "Coastal/core split may proxy finish expectations and access constraints.",
            ),
            validation_status=EXPERIMENTAL_VALIDATION_STATUS,
            pricing_role=EXPERIMENTAL_PRICING_ROLE,
            known_limitations=common_limitations,
        ),
        CandidatePricingZone(
            zone_id="CAND_VENICE_SOUTH_SARASOTA",
            zone_name="Venice / South Sarasota",
            included_zips=("34275", "34285", "34292", "34293"),
            assumption_basis=(
                "Existing Venice/Osprey/Nokomis grouping in repo zone vocabulary.",
                "Designed to test whether southern/coastal Sarasota behaves differently.",
            ),
            validation_status=EXPERIMENTAL_VALIDATION_STATUS,
            pricing_role=EXPERIMENTAL_PRICING_ROLE,
            known_limitations=common_limitations,
        ),
        CandidatePricingZone(
            zone_id="CAND_NORTH_PORT_INLAND_SOUTH",
            zone_name="North Port / Inland South",
            included_zips=("34286", "34287", "34288", "34289", "34291"),
            assumption_basis=(
                "Existing North Port / inland south candidate grouping.",
                "Tests travel-time and inland/southern Sarasota hypotheses.",
            ),
            validation_status=EXPERIMENTAL_VALIDATION_STATUS,
            pricing_role=EXPERIMENTAL_PRICING_ROLE,
            known_limitations=common_limitations,
        ),
        CandidatePricingZone(
            zone_id="CAND_BRADENTON_WEST_MANATEE",
            zone_name="Bradenton / West Manatee",
            included_zips=("34205",),
            assumption_basis=(
                "Existing Bradenton Core static mapping.",
                "Coverage is sparse; additional Manatee ZIPs should not be guessed.",
            ),
            validation_status=EXPERIMENTAL_VALIDATION_STATUS,
            pricing_role=EXPERIMENTAL_PRICING_ROLE,
            known_limitations=(
                *common_limitations,
                "TODO: add West Manatee ZIPs only from approved reference data.",
            ),
        ),
        CandidatePricingZone(
            zone_id="CAND_LAKEWOOD_RANCH_EAST_MANATEE",
            zone_name="Lakewood Ranch / East Manatee",
            included_zips=("34243",),
            assumption_basis=(
                "Existing Lakewood-Ranch-adjacent / Sarasota-Manatee border mapping.",
                "Tests whether border/east Manatee access patterns differ.",
            ),
            validation_status=EXPERIMENTAL_VALIDATION_STATUS,
            pricing_role=EXPERIMENTAL_PRICING_ROLE,
            known_limitations=(
                *common_limitations,
                "34243 is multi-county-sensitive and requires administrative review.",
            ),
        ),
    )


@lru_cache(maxsize=1)
def candidate_zone_by_zip() -> dict[str, CandidatePricingZone]:
    """Return ZIP -> candidate-zone mapping for known experimental ZIPs."""
    mapping: dict[str, CandidatePricingZone] = {}
    for zone in get_local_candidate_pricing_zones():
        for zip_code in zone.included_zips:
            mapping[zip_code] = zone
    return mapping


def assign_candidate_pricing_zone(zip_code: Any) -> CandidatePricingZone | None:
    """Return an experimental candidate zone for ZIP, or None when unknown."""
    try:
        normalized_zip = normalize_zip_code(zip_code)
    except ValueError:
        return None
    return candidate_zone_by_zip().get(normalized_zip)


def assert_not_canonical(zone: CandidatePricingZone | None) -> None:
    """Raise if a candidate-zone fixture is accidentally marked canonical."""
    if zone is None:
        return
    if zone.validation_status == GeoValidationStatus.CANONICAL_VALIDATED.value:
        raise AssertionError(f"Candidate zone cannot be canonical: {zone.zone_id}")
    if zone.pricing_role == GeoPricingRole.CANONICAL_PRICING_ZONE.value:
        raise AssertionError(f"Candidate zone cannot be a canonical pricing zone: {zone.zone_id}")

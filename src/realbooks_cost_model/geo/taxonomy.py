"""Controlled geography taxonomy for rehab-cost estimation.

The enums in this module separate observed job geography, reference geography,
provider/listing geography, candidate pricing zones, statistically validated
pricing zones, and resolver fallback geography. They are additive metadata and
do not change resolver behavior.
"""

from __future__ import annotations

from enum import StrEnum


class GeoEntityType(StrEnum):
    """What kind of geography a field represents."""

    ADDRESS = "address"
    COORDINATE = "coordinate"
    ZIP = "zip"
    CITY_PLACE = "city_place"
    COUNTY = "county"
    CBSA = "cbsa"
    STATE = "state"
    CENSUS_TRACT = "census_tract"
    CANDIDATE_PRICING_ZONE_VALUE = "candidate_pricing_zone"
    OBSERVED_JOB_LOCATION = "observed_job_location"
    ADMINISTRATIVE_REFERENCE = "administrative_reference"
    PROVIDER_LISTING_LOCATION = "provider_listing_location"
    CANDIDATE_PRICING_ZONE = "candidate_pricing_zone"
    VALIDATED_PRICING_ZONE = "validated_pricing_zone"
    RESOLVER_FALLBACK = "resolver_fallback"
    DIAGNOSTIC_CLUSTER = "diagnostic_cluster"
    SERVICE_CATEGORY_BASELINE = "service_category_baseline"
    SYNTHETIC_SCENARIO_PRIOR = "synthetic_scenario_prior"
    UNKNOWN = "unknown"


class GeoPrecision(StrEnum):
    """Spatial precision of the geography value."""

    EXACT_ADDRESS = "exact_address"
    COORDINATE = "coordinate"
    ADDRESS = "address"
    PARCEL = "parcel"
    ROOFTOP = "rooftop"
    STREET = "street"
    ZIP = "zip"
    ZIP_CENTROID = "zip_centroid"
    CITY = "city"
    COUNTY = "county"
    CBSA = "cbsa"
    STATE = "state"
    ZONE = "zone"
    REGIONAL = "regional"
    SERVICE_CATEGORY = "service_category"
    UNKNOWN = "unknown"


class GeoEvidenceSource(StrEnum):
    """Where the geography evidence came from."""

    USER_INPUT = "user_input"
    TRANSACTION_RECORD = "transaction_record"
    OFFICIAL_GIS = "official_gis"
    CENSUS_TIGER = "census_tiger"
    COUNTY_GIS = "county_gis"
    MANUAL_MAPPING = "manual_mapping"
    DERIVED = "derived"
    EXPERIMENTAL_CANDIDATE = "experimental_candidate"
    LIVE_TRANSACTION = "live_transaction"
    HISTORICAL_TRANSACTION = "historical_transaction"
    EXTERNAL_BENCHMARK = "external_benchmark"
    SEED_ASSUMPTION = "seed_assumption"
    ADMIN_CROSSWALK = "admin_crosswalk"
    PROVIDER_LISTING = "provider_listing"
    PROVIDER_REGISTRY = "provider_registry"
    SEARCH_SURFACE = "search_surface"
    HUMAN_ZONE_DESIGN = "human_zone_design"
    STATISTICAL_VALIDATION = "statistical_validation"
    RESOLVER_TRACE = "resolver_trace"
    SYNTHETIC_SCENARIO_PRIOR = "synthetic_scenario_prior"
    UNKNOWN = "unknown"


class GeoPricingRole(StrEnum):
    """How a geography value may be used in pricing."""

    INPUT_LOCATION = "input_location"
    REFERENCE_GEOGRAPHY = "reference_geography"
    FALLBACK_LEVEL = "fallback_level"
    CANDIDATE_FEATURE = "candidate_feature"
    CANONICAL_PRICING_ZONE = "canonical_pricing_zone"
    DIAGNOSTIC_ONLY = "diagnostic_only"
    OBSERVED_JOB_INPUT = "observed_job_input"
    REFERENCE_VALIDATION_ONLY = "reference_validation_only"
    MARKET_SUPPLY_CONTEXT = "market_supply_context"
    PROVIDER_DIAGNOSTIC_ONLY = "provider_diagnostic_only"
    CANDIDATE_ZONE_EXPERIMENTAL = "candidate_zone_experimental"
    VALIDATED_PRICING_INPUT = "validated_pricing_input"
    RESOLVER_FALLBACK_INPUT = "resolver_fallback_input"
    BASELINE_ONLY = "baseline_only"
    NOT_FOR_PRICING = "not_for_pricing"
    UNKNOWN = "unknown"


class GeoValidationStatus(StrEnum):
    """Validation state of the geography value for pricing use."""

    OFFICIAL_REFERENCE = "official_reference"
    CROSSWALK_VALIDATED = "crosswalk_validated"
    CANONICAL_VALIDATED = "canonical_validated"
    OBSERVED = "observed"
    ADMINISTRATIVELY_VALIDATED = "administratively_validated"
    ADMIN_VALIDATED_WITH_WARNING = "admin_validated_with_warning"
    PROVISIONAL = "provisional"
    EXPERIMENTAL = "experimental"
    UNDER_REVIEW = "under_review"
    PROVISIONALLY_VALIDATED = "provisionally_validated"
    INSUFFICIENT_SUPPORT = "insufficient_support"
    STATISTICALLY_PROMISING_PENDING_REVIEW = "statistically_promising_pending_review"
    STATISTICALLY_VALIDATED = "statistically_validated"
    STAKEHOLDER_APPROVED = "stakeholder_approved"
    REJECTED = "rejected"
    RETIRED = "retired"
    DEPRECATED = "deprecated"
    DIAGNOSTIC_ONLY = "diagnostic_only"
    UNRESOLVED = "unresolved"
    UNKNOWN = "unknown"


class CredibilityLabel(StrEnum):
    """Human-readable support strength for fallback estimates."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


RESOLVER_GEO_LEVEL_PRICING_ROLES: dict[str, GeoPricingRole] = {
    "zip": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "nearest_zip": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "zone": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "county": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "cbsa": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "state": GeoPricingRole.RESOLVER_FALLBACK_INPUT,
    "service_category_baseline": GeoPricingRole.BASELINE_ONLY,
    # Synthetic scenario priors carry no geographic pricing signal; the
    # estimate is a planning range, never a pricing-grade geography result.
    "synthetic_scenario_prior": GeoPricingRole.NOT_FOR_PRICING,
    "unresolved": GeoPricingRole.NOT_FOR_PRICING,
}


EXPERIMENTAL_ZONE_VALIDATION_STATUSES: set[GeoValidationStatus] = {
    GeoValidationStatus.PROVISIONAL,
    GeoValidationStatus.EXPERIMENTAL,
    GeoValidationStatus.INSUFFICIENT_SUPPORT,
    GeoValidationStatus.STATISTICALLY_PROMISING_PENDING_REVIEW,
}


LEGACY_ADMIN_VALIDATION_STATUS_ALIASES: dict[str, GeoValidationStatus] = {
    "validated_exact": GeoValidationStatus.ADMINISTRATIVELY_VALIDATED,
    "validated_with_warning": GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING,
    "admin_validated_exact": GeoValidationStatus.ADMINISTRATIVELY_VALIDATED,
    "administrative_validation_with_warning": GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING,
}


def pricing_role_for_resolver_level(geo_level: str) -> GeoPricingRole:
    """Return the taxonomy pricing role for an existing resolver level."""
    return RESOLVER_GEO_LEVEL_PRICING_ROLES.get(geo_level, GeoPricingRole.UNKNOWN)


def is_canonical_pricing_zone(status: GeoValidationStatus | str) -> bool:
    """Return True only for explicitly statistically validated pricing zones."""
    value = normalize_geo_validation_status(status)
    return value in {
        GeoValidationStatus.CANONICAL_VALIDATED,
        GeoValidationStatus.STATISTICALLY_VALIDATED,
    }


def normalize_geo_validation_status(status: GeoValidationStatus | str) -> GeoValidationStatus:
    """Normalize legacy/safe geography statuses into the controlled taxonomy.

    Legacy strings such as ``validated_exact`` and ``validated_with_warning``
    refer only to administrative ZIP/county/CBSA checks. They must not be
    interpreted as statistically validated pricing zones.
    """
    if isinstance(status, GeoValidationStatus):
        return status
    normalized = str(status).strip().lower()
    if normalized in LEGACY_ADMIN_VALIDATION_STATUS_ALIASES:
        return LEGACY_ADMIN_VALIDATION_STATUS_ALIASES[normalized]
    return GeoValidationStatus(normalized)

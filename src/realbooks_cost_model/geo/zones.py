from dataclasses import dataclass
from functools import lru_cache

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


DEFAULT_MVP_MARKET_STATE = "FL"
"""Default state for the current K5/Florida MVP market configuration."""


@dataclass(frozen=True)
class PricingZone:
    """Business-interpretable candidate pricing geography for rehab analysis.

    A zone ID is not pricing truth by itself. Local geography must be tested
    against support counts and holdout error before it can override broader
    service-category baselines.
    """

    zone_id: str
    zone_name: str
    county: str
    state: str
    description: str
    included_zip_codes: tuple[str, ...]
    expected_cost_behavior: str
    assumptions: tuple[str, ...]


@dataclass(frozen=True)
class ZoneAssignment:
    """Structured result of regional cost-zone assignment."""

    zip_code: str
    regional_cost_zone: str
    zone_name: str
    fallback_used: str


@dataclass(frozen=True)
class ProvisionalRegionAssignment:
    """Auditable MVP region-zone assignment for prepared transaction data."""

    region_zone_id: str
    region_zone_name: str
    geo_assignment_method: str


STATIC_ZIP_TO_ZONE = {
    "34232": ("SRQ_CENTRAL_LWR_ADJACENT", "Central Sarasota / Lakewood Ranch-adjacent"),
    "34236": ("SRQ_COASTAL_CORE", "Sarasota Coastal Core"),
    "34238": ("SRQ_CENTRAL_LWR_ADJACENT", "Central Sarasota / Lakewood Ranch-adjacent"),
    "34239": ("SRQ_CENTRAL_CORE", "Central Sarasota Core"),
    "34243": ("MANATEE_SOUTH", "South Manatee"),
    "34205": ("BRADENTON_CORE", "Bradenton Core"),
}
# NOTE: This coarse "static" ZIP->zone vocabulary (SRQ_COASTAL_CORE,
# SRQ_CENTRAL_CORE, MANATEE_SOUTH, ...) is DELIBERATELY DISTINCT from the
# provisional four-zone hypothesis set in `get_initial_sarasota_zones()`
# (SRQ_COASTAL_PREMIUM_BARRIER, ...). `assign_regional_cost_zone()` uses this
# table; `assign_zip_to_initial_zone()` uses the provisional zones. They are two
# different layers and may return different zone IDs for the same ZIP by design;
# the test suite locks both. Reconciling them into a single documented zone
# vocabulary is a Phase-2 item that needs team sign-off, not a silent edit.
"""Florida/K5 MVP ZIP-to-zone seed mappings, not a national lookup table."""

COUNTY_TO_ZONE = {
    ("sarasota", "FL"): ("SARASOTA_COUNTY_GENERAL", "Sarasota County General"),
    ("manatee", "FL"): ("MANATEE_COUNTY_GENERAL", "Manatee County General"),
}

STATE_TO_ZONE = {
    "FL": ("FL_GENERAL", "Florida General"),
}
"""Current MVP state fallback mappings. Extend through approved reference data."""

CITY_COUNTY_TO_ZONE = {
    ("sarasota", "sarasota", "FL"): ("SARASOTA_COUNTY_GENERAL", "Sarasota County General"),
    ("venice", "sarasota", "FL"): ("SRQ_VENICE_OSPREY_NOKOMIS", "Venice / Osprey / Nokomis"),
    ("nokomis", "sarasota", "FL"): ("SRQ_VENICE_OSPREY_NOKOMIS", "Venice / Osprey / Nokomis"),
    ("osprey", "sarasota", "FL"): ("SRQ_VENICE_OSPREY_NOKOMIS", "Venice / Osprey / Nokomis"),
    ("north port", "sarasota", "FL"): (
        "SRQ_NORTH_PORT_ENGLEWOOD_SOUTH",
        "North Port / Englewood / Southern Sarasota County",
    ),
    ("bradenton", "manatee", "FL"): ("BRADENTON_CORE", "Bradenton Core"),
}




_COMMON_ASSUMPTIONS = (
    "ZIP mappings are provisional and must be verified against authoritative ZIP boundary data.",
    "Zones are starting hypotheses, not final model output.",
    "Observed RealBooks transaction costs should override these hypotheses when enough validated data exists.",
)


@lru_cache(maxsize=1)
def get_initial_sarasota_zones() -> tuple[PricingZone, ...]:
    """
    Return first-pass Sarasota County pricing zones.

    The zones are business hypotheses for prototype analysis. They should later
    be validated with supplier locations, contractor density, observed rehab
    costs, permit activity, and drive-time distance.
    """
    # Provisional ZIP assignments only. Do not treat these as final statistical
    # regions until validated against observed costs and approved reference data.
    return (
        PricingZone(
            zone_id="SRQ_CENTRAL_LWR_ADJACENT",
            zone_name="Central Sarasota / Lakewood Ranch-adjacent",
            county="Sarasota",
            state="FL",
            description=(
                "Central Sarasota and I-75-adjacent markets with relatively strong "
                "supplier access and contractor availability. Includes provisional "
                "Sarasota ZIPs that may overlap with mixed residential and investor activity."
            ),
            included_zip_codes=(
                "34232",
                "34233",
                "34235",
                "34237",
                "34239",
                "34240",
                "34241",
                "34243",
            ),
            expected_cost_behavior=(
                "Expected to sit near the county baseline, with moderate labor access "
                "and less coastal-premium pressure than barrier island areas."
            ),
            assumptions=(
                *_COMMON_ASSUMPTIONS,
                "Lakewood Ranch-adjacent ZIP assignment is approximate and may include Manatee County overlap.",
            ),
        ),
        PricingZone(
            zone_id="SRQ_COASTAL_PREMIUM_BARRIER",
            zone_name="Coastal / Premium Barrier Island",
            county="Sarasota",
            state="FL",
            description=(
                "Coastal and barrier-island markets where access constraints, finish "
                "expectations, flood exposure, permitting complexity, and premium property "
                "values may increase rehab costs."
            ),
            included_zip_codes=("34228", "34236", "34242"),
            expected_cost_behavior=(
                "Expected to run above county baseline for many trades, especially where "
                "finish quality, access constraints, or coastal conditions affect scope."
            ),
            assumptions=(
                *_COMMON_ASSUMPTIONS,
                "Barrier-island cost premium is a hypothesis requiring validation from observed jobs and permits.",
            ),
        ),
        PricingZone(
            zone_id="SRQ_VENICE_OSPREY_NOKOMIS",
            zone_name="Venice / Osprey / Nokomis",
            county="Sarasota",
            state="FL",
            description=(
                "Mid-to-south Sarasota County coastal mainland markets, including Venice, "
                "Osprey, and Nokomis. These areas may blend retiree-market finish expectations "
                "with better mainland access than barrier islands."
            ),
            included_zip_codes=("34229", "34275", "34285", "34292", "34293"),
            expected_cost_behavior=(
                "Expected to be moderately above or near county baseline depending on trade, "
                "property age, finish level, and coastal proximity."
            ),
            assumptions=(
                *_COMMON_ASSUMPTIONS,
                "Venice-area ZIP grouping is provisional and may need finer separation by coastal proximity.",
            ),
        ),
        PricingZone(
            zone_id="SRQ_NORTH_PORT_ENGLEWOOD_SOUTH",
            zone_name="North Port / Englewood / Southern Sarasota County",
            county="Sarasota",
            state="FL",
            description=(
                "Southern Sarasota County and inland/southern markets where lower property "
                "values may reduce finish expectations, but contractor travel time and supplier "
                "distance may affect some categories."
            ),
            included_zip_codes=("34223", "34224", "34286", "34287", "34288", "34289", "34291"),
            expected_cost_behavior=(
                "Expected to be near or below county baseline for some finish-sensitive work, "
                "with possible upward pressure where travel time or trade availability is limited."
            ),
            assumptions=(
                *_COMMON_ASSUMPTIONS,
                "Englewood ZIPs may cross county boundaries and require county-specific verification.",
            ),
        ),
    )


def assign_regional_cost_zone(
    zip_code: object,
    county: str | None = None,
    state: str | None = DEFAULT_MVP_MARKET_STATE,
) -> ZoneAssignment:
    """
    Assign a candidate MVP regional cost zone from ZIP, then county, then state.

    ZIP codes are normalized before lookup. Explicit ZIP mappings are used
    first; unknown ZIPs fall back to county-level and then state-level zones.
    The returned zone is an auditable candidate geography, not a final pricing
    factor. The bundled mappings are Florida/K5 MVP reference data; future
    Georgia/Texas expansion should add approved market-specific reference data
    instead of treating these mappings as national defaults.
    """
    normalized_zip = normalize_zip_code(zip_code)

    if normalized_zip in STATIC_ZIP_TO_ZONE:
        zone_id, zone_name = STATIC_ZIP_TO_ZONE[normalized_zip]
        return ZoneAssignment(
            zip_code=normalized_zip,
            regional_cost_zone=zone_id,
            zone_name=zone_name,
            fallback_used="zip",
        )

    normalized_state = state.strip().upper() if state else None

    if county and normalized_state:
        county_key = (county.strip().lower(), normalized_state)
        if county_key in COUNTY_TO_ZONE:
            zone_id, zone_name = COUNTY_TO_ZONE[county_key]
            return ZoneAssignment(
                zip_code=normalized_zip,
                regional_cost_zone=zone_id,
                zone_name=zone_name,
                fallback_used="county",
            )

    if normalized_state in STATE_TO_ZONE:
        zone_id, zone_name = STATE_TO_ZONE[normalized_state]
        return ZoneAssignment(
            zip_code=normalized_zip,
            regional_cost_zone=zone_id,
            zone_name=zone_name,
            fallback_used="state",
        )

    return ZoneAssignment(
        zip_code=normalized_zip,
        regional_cost_zone="UNKNOWN",
        zone_name="Unknown",
        fallback_used="unknown",
    )


def assign_provisional_region_zone(
    zip_code: object,
    city: str | None = None,
    county: str | None = None,
    state: str | None = None,
    metro_area: str | None = None,
) -> ProvisionalRegionAssignment:
    """
    Assign an auditable provisional MVP region zone candidate.

    Fallback order is explicit: exact ZIP, city/county, county, state, then
    unknown. The bundled lookup tables are Florida/K5 MVP seed mappings, not a
    universal zone system. `metro_area` is accepted for future reference
    mappings; no current trusted metro-level lookup exists in the repository.
    Service-category baselines remain the pricing fallback when geographic
    support is weak.
    """
    del metro_area

    try:
        normalized_zip = normalize_zip_code(zip_code)
    except ValueError:
        normalized_zip = None

    if normalized_zip is not None:
        initial_zone_id = get_initial_sarasota_zone_map().get(normalized_zip)
        if initial_zone_id is not None:
            zone = get_zone_by_id(initial_zone_id)
            return ProvisionalRegionAssignment(
                region_zone_id=initial_zone_id,
                region_zone_name=zone.zone_name if zone else initial_zone_id,
                geo_assignment_method="zip_exact",
            )

        if normalized_zip in STATIC_ZIP_TO_ZONE:
            zone_id, zone_name = STATIC_ZIP_TO_ZONE[normalized_zip]
            return ProvisionalRegionAssignment(
                region_zone_id=zone_id,
                region_zone_name=zone_name,
                geo_assignment_method="zip_exact",
            )

    normalized_state = state.strip().upper() if state else None
    normalized_county = county.strip().lower() if county else None
    normalized_city = city.strip().lower() if city else None

    if normalized_city and normalized_county and normalized_state:
        city_county_key = (normalized_city, normalized_county, normalized_state)
        if city_county_key in CITY_COUNTY_TO_ZONE:
            zone_id, zone_name = CITY_COUNTY_TO_ZONE[city_county_key]
            return ProvisionalRegionAssignment(
                region_zone_id=zone_id,
                region_zone_name=zone_name,
                geo_assignment_method="city_county_fallback",
            )

    if normalized_county and normalized_state:
        county_key = (normalized_county, normalized_state)
        if county_key in COUNTY_TO_ZONE:
            zone_id, zone_name = COUNTY_TO_ZONE[county_key]
            return ProvisionalRegionAssignment(
                region_zone_id=zone_id,
                region_zone_name=zone_name,
                geo_assignment_method="county_fallback",
            )

    if normalized_state in STATE_TO_ZONE:
        zone_id, zone_name = STATE_TO_ZONE[normalized_state]
        return ProvisionalRegionAssignment(
            region_zone_id=zone_id,
            region_zone_name=zone_name,
            geo_assignment_method="state_fallback",
        )

    return ProvisionalRegionAssignment(
        region_zone_id="UNKNOWN",
        region_zone_name="Unknown",
        geo_assignment_method="unknown",
    )


@lru_cache(maxsize=1)
def get_initial_sarasota_zone_map() -> dict[str, str]:
    """Return a provisional mapping from Sarasota ZIP code string to zone ID."""
    zone_map: dict[str, str] = {}

    for zone in get_initial_sarasota_zones():
        for zip_code in zone.included_zip_codes:
            zone_map[zip_code] = zone.zone_id

    return zone_map


def assign_zip_to_initial_zone(zip_code: object) -> str | None:
    """
    Assign a ZIP code to a provisional Sarasota pricing zone.

    Returns the zone ID when the ZIP appears in the current provisional mapping,
    otherwise returns None.
    """
    try:
        normalized_zip = normalize_zip_code(zip_code)
    except ValueError:
        return None

    return get_initial_sarasota_zone_map().get(normalized_zip)


def get_zone_by_id(zone_id: str) -> PricingZone | None:
    """Return a provisional Sarasota pricing zone by ID, or None when unknown."""
    for zone in get_initial_sarasota_zones():
        if zone.zone_id == zone_id:
            return zone

    return None


def list_zone_assumptions() -> dict[str, list[str]]:
    """Return assumptions keyed by provisional Sarasota pricing zone ID."""
    return {
        zone.zone_id: list(zone.assumptions)
        for zone in get_initial_sarasota_zones()
    }

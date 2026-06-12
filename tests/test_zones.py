from realbooks_cost_model.geo.zipcodes import normalize_zip_code
from realbooks_cost_model.geo.zones import (
    PricingZone,
    ZoneAssignment,
    assign_regional_cost_zone,
    assign_zip_to_initial_zone,
    get_initial_sarasota_zones,
    get_initial_sarasota_zone_map,
    get_zone_by_id,
    list_zone_assumptions,
)


def test_assign_known_zip_to_static_zone():
    result = assign_regional_cost_zone("34232")

    assert isinstance(result, ZoneAssignment)
    assert result.zip_code == "34232"
    assert result.regional_cost_zone == "SRQ_CENTRAL_LWR_ADJACENT"
    assert result.zone_name == "Central Sarasota / Lakewood Ranch-adjacent"
    assert result.fallback_used == "zip"


def test_assign_zip_plus_four_to_static_zone():
    result = assign_regional_cost_zone("34236-1234")

    assert result.zip_code == "34236"
    assert result.regional_cost_zone == "SRQ_COASTAL_CORE"
    assert result.fallback_used == "zip"


def test_assign_unknown_zip_to_county_zone():
    result = assign_regional_cost_zone("34999", county="Sarasota", state="FL")

    assert result.zip_code == "34999"
    assert result.regional_cost_zone == "SARASOTA_COUNTY_GENERAL"
    assert result.zone_name == "Sarasota County General"
    assert result.fallback_used == "county"


def test_assign_unknown_zip_to_state_zone():
    result = assign_regional_cost_zone("34999", county=None, state="FL")

    assert result.zip_code == "34999"
    assert result.regional_cost_zone == "FL_GENERAL"
    assert result.zone_name == "Florida General"
    assert result.fallback_used == "state"


def test_assign_unknown_zip_to_unknown_zone_when_no_fallback_matches():
    result = assign_regional_cost_zone("34999", county=None, state=None)

    assert result.zip_code == "34999"
    assert result.regional_cost_zone == "UNKNOWN"
    assert result.zone_name == "Unknown"
    assert result.fallback_used == "unknown"


def test_assign_regional_cost_zone_normalizes_county_and_state():
    result = assign_regional_cost_zone("34999", county=" manatee ", state=" fl ")

    assert result.regional_cost_zone == "MANATEE_COUNTY_GENERAL"
    assert result.fallback_used == "county"


def test_get_initial_sarasota_zones_returns_nonempty_tuple_of_pricing_zones():
    zones = get_initial_sarasota_zones()

    assert isinstance(zones, tuple)
    assert zones
    assert all(isinstance(zone, PricingZone) for zone in zones)


def test_zone_ids_and_included_zips_are_unique_and_normalized():
    zones = get_initial_sarasota_zones()
    zone_ids = [zone.zone_id for zone in zones]
    included_zips = [
        zip_code
        for zone in zones
        for zip_code in zone.included_zip_codes
    ]

    assert len(zone_ids) == len(set(zone_ids))
    assert len(included_zips) == len(set(included_zips))
    assert all(normalize_zip_code(zip_code) == zip_code for zip_code in included_zips)


def test_zone_ids_are_unique():
    zone_ids = [zone.zone_id for zone in get_initial_sarasota_zones()]

    assert len(zone_ids) == len(set(zone_ids))


def test_included_zip_codes_are_unique_across_zones():
    all_zip_codes = [
        zip_code
        for zone in get_initial_sarasota_zones()
        for zip_code in zone.included_zip_codes
    ]

    assert len(all_zip_codes) == len(set(all_zip_codes))


def test_zone_zip_codes_are_valid_normalized_strings():
    for zone in get_initial_sarasota_zones():
        for zip_code in zone.included_zip_codes:
            assert normalize_zip_code(zip_code) == zip_code


def test_known_provisional_zips_map_to_expected_zones():
    assert assign_zip_to_initial_zone("34232") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34237") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34239") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34241") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34242") == "SRQ_COASTAL_PREMIUM_BARRIER"
    assert assign_zip_to_initial_zone("34285") == "SRQ_VENICE_OSPREY_NOKOMIS"
    assert assign_zip_to_initial_zone("34287") == "SRQ_NORTH_PORT_ENGLEWOOD_SOUTH"


def test_unknown_zip_returns_none():
    assert assign_zip_to_initial_zone("99999") is None
    assert assign_zip_to_initial_zone("") is None
    assert assign_zip_to_initial_zone(None) is None
    assert assign_zip_to_initial_zone("invalid") is None
    assert assign_zip_to_initial_zone("34232.0") is None


def test_zip_code_input_is_normalized_as_string():
    assert assign_zip_to_initial_zone(34232) == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone(" 34242 ") == "SRQ_COASTAL_PREMIUM_BARRIER"


def test_zip_plus_four_input_maps_using_first_five_digits():
    assert assign_zip_to_initial_zone("34232-1234") == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assign_zip_to_initial_zone("34242-1234") == "SRQ_COASTAL_PREMIUM_BARRIER"


def test_zone_map_preserves_zip_codes_as_strings():
    zone_map = get_initial_sarasota_zone_map()

    assert zone_map["34232"] == "SRQ_CENTRAL_LWR_ADJACENT"
    assert all(isinstance(zip_code, str) for zip_code in zone_map)


def test_zone_definitions_include_assumptions_and_descriptions():
    zones = get_initial_sarasota_zones()

    assert len(zones) == 4

    for zone in zones:
        assert zone.description
        assert zone.expected_cost_behavior
        assert zone.assumptions
        assert zone.included_zip_codes
        assert isinstance(zone.assumptions, tuple)
        assert isinstance(zone.included_zip_codes, tuple)
        assert all(isinstance(zip_code, str) for zip_code in zone.included_zip_codes)
        assert "Sarasota" in zone.county
        assert zone.state == "FL"


def test_zone_nested_collections_are_tuples():
    for zone in get_initial_sarasota_zones():
        assert isinstance(zone.included_zip_codes, tuple)
        assert isinstance(zone.assumptions, tuple)


def test_get_zone_by_id_returns_matching_zone_or_none():
    zone = get_zone_by_id("SRQ_CENTRAL_LWR_ADJACENT")

    assert zone is not None
    assert zone.zone_name == "Central Sarasota / Lakewood Ranch-adjacent"
    assert get_zone_by_id("UNKNOWN") is None


def test_list_zone_assumptions_includes_provisional_warning():
    assumptions = list_zone_assumptions()

    assert set(assumptions) == {zone.zone_id for zone in get_initial_sarasota_zones()}

    for zone_assumptions in assumptions.values():
        assert any("provisional" in assumption.lower() for assumption in zone_assumptions)
        assert any("not final model output" in assumption.lower() for assumption in zone_assumptions)

from realbooks_cost_model.geo.location_enums import infer_location_confidence, infer_location_role


def test_listing_with_search_area_but_no_hq_address_becomes_service_area_only():
    record = {"search_area": "Sarasota", "primary_service_area_raw": "Sarasota County"}

    assert infer_location_role(record) == "service_area"
    assert infer_location_confidence(record) == "service_area_only"


def test_listing_with_zip_centroid_coordinates_gets_zip_centroid_only_confidence():
    assert infer_location_confidence({"coordinate_precision": "zip_centroid", "public_contact_address_raw": "100 Main St"}) == "zip_centroid_only"


def test_suite_mismatch_gets_suite_conflict():
    record = {"source_notes": "Suite mismatch between listing and registry."}

    assert infer_location_confidence(record) == "suite_conflict"


def test_registry_public_address_mismatch_gets_registry_conflict():
    record = {
        "public_contact_address_raw": "100 Main St",
        "registry_principal_address_raw": "200 Main St",
    }

    assert infer_location_confidence(record) == "registry_conflict"


def test_home_based_candidate_gets_home_based():
    assert infer_location_confidence({"source_notes": "Home based residential business"}) == "home_based"


def test_industrial_address_candidate_gets_industrial_shop():
    assert infer_location_confidence({"public_contact_address_raw": "20 Industrial Way Shop B"}) == "industrial_shop"


def test_out_of_metro_provider_gets_outside_search_metro_hq():
    assert infer_location_confidence({"source_notes": "Provider HQ is outside search metro"}) == "outside_search_metro_hq"


def test_unknown_or_insufficient_data_returns_missing_address_or_unknown():
    assert infer_location_role({}) == "unknown"
    assert infer_location_confidence({}) == "missing_address"

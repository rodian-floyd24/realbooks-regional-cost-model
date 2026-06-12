from realbooks_cost_model.geo.location_flags import derive_location_flags


def test_public_address_differs_from_registry_address():
    flags = derive_location_flags(
        {
            "public_contact_address_raw": "100 Main St",
            "registry_principal_address_raw": "200 Main St",
            "public_contact_zip": "34232",
        }
    )

    assert "registry_conflict" in flags
    assert "address_conflict" in flags


def test_suite_102_vs_103_triggers_suite_conflict():
    flags = derive_location_flags(
        {
            "public_contact_address_raw": "100 Main St Suite 102",
            "registry_principal_address_raw": "100 Main St Suite 103",
            "public_contact_zip": "34232",
        }
    )

    assert "suite_conflict" in flags


def test_missing_address_with_service_area_triggers_service_area_only():
    flags = derive_location_flags({"primary_service_area_raw": "Sarasota County", "public_contact_zip": "34232"})

    assert "service_area_only" in flags
    assert "missing_address" in flags


def test_zip_centroid_coordinate_triggers_low_precision_flags():
    flags = derive_location_flags({"public_contact_address_raw": "100 Main St", "public_contact_zip": "34232", "coordinate_precision": "zip_centroid"})

    assert "zip_centroid_approximation" in flags
    assert "low_geocode_precision" in flags


def test_provider_appearing_in_multiple_search_areas_triggers_cross_city_listing():
    flags = derive_location_flags({"observed_search_areas": ["Sarasota", "Bradenton", "Venice"], "public_contact_zip": "34232"})

    assert "cross_city_listing" in flags


def test_provider_city_differs_from_search_city_triggers_search_area_inflation():
    flags = derive_location_flags({"search_area": "Venice", "canonical_city": "Sarasota", "public_contact_zip": "34232"})

    assert "search_area_inflation" in flags


def test_out_of_metro_zip_triggers_out_of_metro_hq():
    flags = derive_location_flags({"public_contact_address_raw": "100 Main St", "public_contact_zip": "33101"}, allowed_metro_zips={"34232"})

    assert "out_of_metro_hq" in flags


def test_missing_zip_and_address_flags_and_deduplication():
    flags = derive_location_flags({"flags": ["missing_zip", "missing_zip"]})

    assert flags.count("missing_zip") == 1
    assert "missing_address" in flags

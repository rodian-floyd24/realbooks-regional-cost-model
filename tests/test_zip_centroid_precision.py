import pytest
from pydantic import ValidationError

from realbooks_cost_model.geo.provider_schema import ProviderListingInstance
from realbooks_cost_model.geo.zipcodes import lookup_zip_centroid


def test_zip_centroid_lookup_returns_precision_and_flags():
    result = lookup_zip_centroid(
        "34232",
        [{"zip_code": "34232", "latitude": 27.30, "longitude": -82.47}],
    )

    assert result["coordinate_precision"] == "zip_centroid"
    assert "zip_centroid_approximation" in result["flags"]
    assert "low_geocode_precision" in result["flags"]


def test_missing_coordinate_precision_fails_provider_schema_validation():
    with pytest.raises(ValidationError):
        ProviderListingInstance(
            source_platform="angi",
            source_category="plumbing",
            business_display_name="Acme",
            service_categories=["plumbing"],
        )


def test_provider_listing_schema_accepts_zip_centroid_but_marks_not_exact():
    listing = ProviderListingInstance(
        source_platform="angi",
        source_category="plumbing",
        business_display_name="Acme",
        service_categories=["plumbing"],
        public_contact_zip="34232",
        latitude=27.30,
        longitude=-82.47,
        coordinate_precision="zip_centroid",
    )

    assert listing.coordinate_precision == "zip_centroid"
    assert listing.coordinate_precision != "rooftop"
    assert "zip_centroid_approximation" in listing.flags


def test_no_zip_centroid_function_labels_coordinates_as_rooftop_or_exact():
    result = lookup_zip_centroid("34232", [{"zip_code": "34232", "latitude": 27.30, "longitude": -82.47}])

    assert result["coordinate_precision"] != "rooftop"
    assert result["coordinate_precision"] != "exact"

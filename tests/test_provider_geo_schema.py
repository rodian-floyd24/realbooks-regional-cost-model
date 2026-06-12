import pytest
from pydantic import ValidationError

from realbooks_cost_model.geo.provider_schema import CanonicalProviderEntity, ProviderListingInstance


def _listing_payload(**overrides):
    payload = {
        "listing_id": "angi_1",
        "source_platform": "Angi",
        "source_category": "Plumbing",
        "search_area": "Sarasota",
        "search_area_state": "fl",
        "business_display_name": "Acme Plumbing LLC",
        "service_categories": ["Plumbing", "plumbing", "Drain Cleaning"],
        "public_contact_address_raw": "100 Main St",
        "public_contact_city": "Sarasota",
        "public_contact_state": "FL",
        "public_contact_zip": "34232",
        "phone": "(941) 555-0100",
        "website": "https://www.acme.example/services",
        "rating": 4.8,
        "review_count": 12,
        "price_indicators": ["fe", " es "],
        "primary_service_area_raw": "Sarasota County",
        "hours_raw": "",
        "license_raw": "",
        "latitude": 27.30,
        "longitude": -82.47,
        "coordinate_precision": "zip_centroid",
        "location_role": "unknown",
        "location_confidence": "unknown",
        "flags": [],
        "source_notes": "",
    }
    payload.update(overrides)
    return payload


def test_valid_listing_instance_with_zip_centroid_coordinates():
    listing = ProviderListingInstance(**_listing_payload())

    assert listing.source_platform == "angi"
    assert listing.source_category == "plumbing"
    assert listing.public_contact_zip == "34232"
    assert listing.coordinate_precision == "zip_centroid"
    assert "zip_centroid_approximation" in listing.flags
    assert "low_geocode_precision" in listing.flags


def test_valid_canonical_provider_built_from_repeated_listing_rows():
    entity = CanonicalProviderEntity(
        provider_entity_id="provider_1",
        canonical_display_name="Acme Plumbing",
        legal_entity_name=None,
        normalized_business_name="acme plumbing",
        website_domain="acme.example",
        primary_phone="9415550100",
        public_contact_address_raw="100 Main St",
        registry_principal_address_raw=None,
        operating_address_raw=None,
        canonical_city="Sarasota",
        canonical_state="fl",
        canonical_zip="34232-1234",
        service_categories=["plumbing", "plumbing"],
        observed_search_areas=["Sarasota", "Bradenton", "Sarasota"],
        observed_source_platforms=["angi", "angi"],
        listing_instance_count=3,
        location_role="public_contact_address",
        location_confidence="exact_public_match",
        coordinate_precision="street",
        latitude=27.30,
        longitude=-82.47,
        flags=["cross_city_listing", "cross_city_listing"],
        evidence_listing_ids=["1", "2", "2"],
    )

    assert entity.canonical_zip == "34232"
    assert entity.service_categories == ["plumbing"]
    assert entity.observed_search_areas == ["Sarasota", "Bradenton"]
    assert entity.flags == ["cross_city_listing"]


def test_empty_strings_normalize_to_none():
    listing = ProviderListingInstance(**_listing_payload(listing_id="", phone="", website=""))

    assert listing.listing_id is None
    assert listing.phone is None
    assert listing.website is None


@pytest.mark.parametrize("field,value", [("latitude", 91), ("longitude", -181), ("rating", 5.5)])
def test_invalid_coordinate_or_rating_fails(field, value):
    with pytest.raises(ValidationError):
        ProviderListingInstance(**_listing_payload(**{field: value}))


def test_negative_review_count_fails():
    with pytest.raises(ValidationError):
        ProviderListingInstance(**_listing_payload(review_count=-1))


def test_zip_plus_four_normalizes_correctly():
    listing = ProviderListingInstance(**_listing_payload(public_contact_zip="34232-1234"))

    assert listing.public_contact_zip == "34232"


def test_invalid_zip_raises_validation_error():
    with pytest.raises(ValidationError):
        ProviderListingInstance(**_listing_payload(public_contact_zip="bad"))


def test_price_indicators_uppercase_and_service_categories_deduped():
    listing = ProviderListingInstance(**_listing_payload(price_indicators=["fe", "FE", "cc"]))

    assert listing.price_indicators == ["FE", "CC"]
    assert listing.service_categories == ["plumbing", "drain_cleaning"]

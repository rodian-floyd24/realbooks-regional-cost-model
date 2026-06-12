import pandas as pd

from realbooks_cost_model.geo.entity_resolution import (
    build_canonical_provider_entities,
    normalize_address_key,
    normalize_business_name,
    normalize_phone,
    normalize_website_domain,
)


def _row(listing_id, name, search_area="Sarasota", website=None, phone=None, address="100 Main St", category="plumbing"):
    return {
        "listing_id": listing_id,
        "source_platform": "angi",
        "source_category": category,
        "search_area": search_area,
        "search_area_state": "FL",
        "business_display_name": name,
        "service_categories": [category],
        "public_contact_address_raw": address,
        "public_contact_city": "Sarasota",
        "public_contact_state": "FL",
        "public_contact_zip": "34232",
        "phone": phone,
        "website": website,
        "rating": 4.5,
        "review_count": 5,
        "price_indicators": [],
        "coordinate_precision": "street",
        "location_role": "public_contact_address",
        "location_confidence": "exact_public_match",
        "flags": [],
    }


def test_normalizers_are_deterministic():
    assert normalize_business_name("Acme Plumbing, LLC") == "acme plumbing"
    assert normalize_website_domain("https://www.Example.com/path?q=1") == "example.com"
    assert normalize_phone("+1 (941) 555-0100") == "9415550100"
    assert normalize_address_key("100 Main Street Suite 2", "Sarasota", "fl", "34232") == "100 main st ste 2|sarasota|FL|34232"


def test_same_provider_across_search_areas_collapses_by_website_and_name():
    df = pd.DataFrame(
        [
            _row("1", "Acme Plumbing LLC", "Sarasota", website="https://www.acme.example"),
            _row("2", "Acme Plumbing Inc.", "Bradenton", website="http://acme.example/services"),
            _row("3", "Acme Plumbing", "Venice", website="acme.example"),
        ]
    )

    entities = build_canonical_provider_entities(df)

    assert len(entities) == 1
    assert entities.loc[0, "listing_instance_count"] == 3
    assert entities.loc[0, "observed_search_areas"] == ["Bradenton", "Sarasota", "Venice"]
    assert entities.loc[0, "service_categories"] == ["plumbing"]
    assert set(entities.loc[0, "evidence_listing_ids"]) == {"1", "2", "3"}


def test_same_provider_with_same_phone_and_name_collapses():
    df = pd.DataFrame([_row("1", "Acme Plumbing", phone="941-555-0100"), _row("2", "Acme Plumbing LLC", phone="(941) 555-0100")])

    assert len(build_canonical_provider_entities(df)) == 1


def test_same_provider_with_same_address_and_name_collapses():
    df = pd.DataFrame([_row("1", "Acme Plumbing", address="100 Main Street"), _row("2", "Acme Plumbing LLC", address="100 Main St")])

    assert len(build_canonical_provider_entities(df)) == 1


def test_different_providers_with_similar_names_do_not_collapse():
    df = pd.DataFrame(
        [
            _row("1", "Acme Plumbing", website="acme.example", address="100 Main St"),
            _row("2", "Acme Plumbing Pros", website="acmepros.example", address="200 Main St"),
        ]
    )

    assert len(build_canonical_provider_entities(df)) == 2


def test_missing_website_phone_address_does_not_crash():
    df = pd.DataFrame(
        [
            _row("1", "Acme Plumbing", website=None, phone=None, address=None),
            _row("2", "Beta Plumbing", website=None, phone=None, address=None),
        ]
    )

    entities = build_canonical_provider_entities(df)

    assert len(entities) == 2

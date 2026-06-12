import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


REFERENCE_DIR = Path("data/reference")


def test_provider_listing_template_exists_with_required_columns():
    path = REFERENCE_DIR / "provider_listing_instances_template.csv"
    required = [
        "listing_id",
        "source_platform",
        "source_category",
        "search_area",
        "search_area_state",
        "business_display_name",
        "service_categories",
        "public_contact_address_raw",
        "public_contact_city",
        "public_contact_state",
        "public_contact_zip",
        "phone",
        "website",
        "rating",
        "review_count",
        "price_indicators",
        "primary_service_area_raw",
        "hours_raw",
        "license_raw",
        "latitude",
        "longitude",
        "coordinate_precision",
        "location_role",
        "location_confidence",
        "flags",
        "source_notes",
    ]

    assert path.exists()
    assert list(pd.read_csv(path).columns) == required


def test_canonical_provider_template_exists_with_required_columns():
    path = REFERENCE_DIR / "canonical_provider_entities_template.csv"
    required = [
        "provider_entity_id",
        "canonical_display_name",
        "legal_entity_name",
        "normalized_business_name",
        "website_domain",
        "primary_phone",
        "public_contact_address_raw",
        "registry_principal_address_raw",
        "operating_address_raw",
        "canonical_city",
        "canonical_state",
        "canonical_zip",
        "service_categories",
        "observed_search_areas",
        "observed_source_platforms",
        "listing_instance_count",
        "location_role",
        "location_confidence",
        "coordinate_precision",
        "latitude",
        "longitude",
        "flags",
        "evidence_listing_ids",
        "entity_resolution_notes",
    ]

    assert path.exists()
    assert list(pd.read_csv(path).columns) == required


def test_k5_metro_zips_json_exists_and_contains_unique_valid_zips():
    path = REFERENCE_DIR / "k5_metro_zips.json"

    assert path.exists()
    payload = json.loads(path.read_text())
    zips = payload["zips"]

    assert len(zips) == len(set(zips))
    assert all(zip_code == normalize_zip_code(zip_code) for zip_code in zips)

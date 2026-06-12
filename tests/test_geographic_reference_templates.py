import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


REFERENCE_DIR = Path("data/reference")


def test_geographic_reference_template_exists_with_required_columns():
    path = REFERENCE_DIR / "geographic_pricing_reference_template.csv"
    required = [
        "zip_code",
        "city",
        "state",
        "county_name",
        "county_fips",
        "cbsa_code",
        "cbsa_name",
        "zone_id",
        "zone_name",
        "latitude",
        "longitude",
        "coordinate_precision",
        "source",
        "source_version",
        "effective_date",
        "notes",
    ]

    assert path.exists()
    assert list(pd.read_csv(path).columns) == required


def test_reference_files_exist_and_k5_zips_are_valid_unique_strings():
    for filename in [
        "zone_mappings.json",
        "k5_metro_zips.json",
        "provider_listing_instances_template.csv",
        "canonical_provider_entities_template.csv",
    ]:
        assert (REFERENCE_DIR / filename).exists()

    payload = json.loads((REFERENCE_DIR / "k5_metro_zips.json").read_text())
    assert len(payload["zips"]) == len(set(payload["zips"]))
    assert all(zip_code == normalize_zip_code(zip_code) for zip_code in payload["zips"])


def test_zone_mapping_zips_are_valid_and_zone_ids_present():
    payload = json.loads((REFERENCE_DIR / "zone_mappings.json").read_text())

    assert payload["mappings"]
    for zip_code, zone_id in payload["mappings"].items():
        assert normalize_zip_code(zip_code) == zip_code
        assert str(zone_id).strip()

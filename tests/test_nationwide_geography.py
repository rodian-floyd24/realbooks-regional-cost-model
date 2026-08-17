"""Offline and checked-artifact tests for nationwide geography."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import (
    DEFAULT_HUD_CROSSWALK_PATHS,
    DEFAULT_NATIONWIDE_CROSSWALK_PATH,
    default_zip_crosswalk_path,
    load_zip_crosswalk,
)
from realbooks_cost_model.geo.nationwide_geography import (
    OUTPUT_COLUMNS,
    parse_cbsa_delineation,
    parse_zcta_county_relationship,
    write_crosswalk,
)
from realbooks_cost_model.geo.official_geography import resolve_official_geography
from realbooks_cost_model.pricing.regional_adjustment import resolve_zip_to_county
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    resolve_price_for_location,
)


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = (
    ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.csv.gz"
)
MANIFEST = (
    ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.manifest.json"
)


def _relationship_bytes() -> bytes:
    columns = [
        "OID_ZCTA5_20",
        "GEOID_ZCTA5_20",
        "NAMELSAD_ZCTA5_20",
        "AREALAND_ZCTA5_20",
        "AREAWATER_ZCTA5_20",
        "MTFCC_ZCTA5_20",
        "CLASSFP_ZCTA5_20",
        "FUNCSTAT_ZCTA5_20",
        "OID_COUNTY_20",
        "GEOID_COUNTY_20",
        "NAMELSAD_COUNTY_20",
        "AREALAND_COUNTY_20",
        "AREAWATER_COUNTY_20",
        "MTFCC_COUNTY_20",
        "CLASSFP_COUNTY_20",
        "FUNCSTAT_COUNTY_20",
        "AREALAND_PART",
        "AREAWATER_PART",
    ]
    rows = [
        ["1", "01234", "ZCTA5 01234", "100", "0", "G6350", "B5", "S", "2", "01003", "Beta County", "1", "0", "G4020", "H1", "A", "40", "0"],
        ["1", "01234", "ZCTA5 01234", "100", "0", "G6350", "B5", "S", "1", "01001", "Alpha County", "1", "0", "G4020", "H1", "A", "60", "0"],
    ]
    return ("\ufeff" + "|".join(columns) + "\n" + "\n".join("|".join(row) for row in rows) + "\n").encode()


def test_zcta_relationship_retains_split_memberships_and_leading_zero():
    frame = parse_zcta_county_relationship(_relationship_bytes())

    assert frame["zip_code"].tolist() == ["01234", "01234"]
    assert frame["county_fips"].tolist() == ["01001", "01003"]
    assert frame["allocation_ratio"].tolist() == [0.6, 0.4]
    assert frame["is_operational_default"].tolist() == [True, False]
    assert frame["ambiguity_flag"].all()


def test_cbsa_delineation_builds_stable_county_fips():
    source = pd.DataFrame(
        [
            {
                "CBSA Code": "12340",
                "CBSA Title": "Test, AL",
                "Metropolitan/Micropolitan Statistical Area": "Metropolitan Statistical Area",
                "Metropolitan Division Code": None,
                "CSA Code": None,
                "Metropolitan Division Title": None,
                "CSA Title": None,
                "County/County Equivalent": "Alpha County",
                "State Name": "Alabama",
                "FIPS State Code": "01",
                "FIPS County Code": "001",
                "Central/Outlying County": "Central",
            }
        ]
    )
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        source.to_excel(writer, sheet_name="List 1", startrow=2, index=False)

    parsed = parse_cbsa_delineation(buffer.getvalue())

    assert parsed.loc[0, "county_fips"] == "01001"
    assert parsed.loc[0, "cbsa_code"] == "12340"
    assert parsed.loc[0, "cbsa_name"] == "Test, AL"


def test_checked_artifact_matches_manifest_and_has_nationwide_coverage():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    frame = pd.read_csv(ARTIFACT, dtype="string", low_memory=False)

    assert hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() == manifest["artifact"]["sha256"]
    assert len(frame) == manifest["artifact"]["row_count"] == 46940
    assert frame["zip_code"].nunique() == 33774
    assert frame["state_code"].nunique() == 52
    assert set(frame.loc[frame["state_code"].eq("FL"), "pricing_zone_id"].dropna()) == {
        "fl_miami_fort_lauderdale",
        "fl_southwest",
        "fl_tampa_bay",
        "fl_orlando_central",
        "fl_jacksonville_northeast",
        "fl_gainesville_north_central",
        "fl_panhandle",
    }
    assert frame.loc[frame["state_code"].eq("FL"), "county_fips"].nunique() == 67


def test_default_resolution_works_across_regions_and_preserves_authority_label():
    expected = {
        "00601": ("PR", "72001"),
        "02108": ("MA", "25025"),
        "33101": ("FL", "12086"),
        "90210": ("CA", "06037"),
        "99501": ("AK", "02020"),
        "96813": ("HI", "15003"),
    }
    assert default_zip_crosswalk_path() in DEFAULT_HUD_CROSSWALK_PATHS
    for zip_code, (state, county_fips) in expected.items():
        result = resolve_zip_to_county(zip_code)
        assert result is not None
        assert (result.state_code, result.county_fips) == (state, county_fips)
        assert result.crosswalk_version == "HUD-USPS-2026Q1"
        assert result.geography_kind == "hud_usps_exact_zip"
        assert result.allocation_ratio_basis in {
            "residential_address_ratio",
            "total_address_ratio_fallback",
        }


def test_official_geography_selects_default_and_warns_that_zcta_is_approximate():
    reference = pd.read_csv(ARTIFACT, dtype="string", low_memory=False)
    result = resolve_official_geography("34224", geo_reference=reference)

    assert result.county == "Charlotte County"
    assert result.cbsa_code == "39460"
    assert any("Census ZCTA approximation" in warning for warning in result.warnings)


def test_nationwide_reference_integrates_with_county_fallback_resolver():
    reference = load_zip_crosswalk()
    transactions = pd.DataFrame(
        [
            {
                "service_category": "painting",
                "zip_code": "90001",
                "observed_cost": 1000 + index,
            }
            for index in range(22)
        ]
    )

    result = resolve_price_for_location(
        "painting",
        "90210",
        transactions,
        reference,
        min_support_config={"nearest_zip": 100},
    )

    assert result["selected_geo_level"] == "county"
    assert result["selected_geo_id"] == "06037"
    assert result["state"] == "CA"
    assert any(
        "ZIP centroid coordinates are approximate" in warning
        for warning in result["warnings"]
    )


def test_deterministic_gzip_writer_has_stable_bytes(tmp_path):
    frame = pd.read_csv(ARTIFACT, dtype="string", nrows=2)
    assert list(frame.columns) == list(OUTPUT_COLUMNS)
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"

    write_crosswalk(first, frame)
    write_crosswalk(second, frame)

    assert first.read_bytes() == second.read_bytes()

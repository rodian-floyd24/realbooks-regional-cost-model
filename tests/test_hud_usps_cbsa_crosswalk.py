"""Offline contracts for matched HUD ZIP/county and ZIP/CBSA activation."""

from __future__ import annotations

import pytest

from realbooks_cost_model.geo.hud_usps_crosswalk import (
    CBSAIdentity,
    CountyIdentity,
    CrosswalkValidationError,
    complete_omb_non_cbsa_island_area_rows,
    compose_hud_zip_geography,
    hud_snapshot_url,
    normalize_hud_zip_cbsa_payload,
    normalize_hud_zip_county_payload,
)


def _payload(kind: str, results: list[dict[str, object]]) -> dict[str, object]:
    return {
        "data": [
            {
                "year": "2026",
                "quarter": "Q1",
                "input": "All",
                "crosswalk_type": f"zip-{kind}",
                "results": results,
            }
        ]
    }


def _row(zip_code: str, geoid: str, ratio: float) -> dict[str, object]:
    return {
        "zip": zip_code,
        "geoid": geoid,
        "res_ratio": ratio,
        "bus_ratio": ratio,
        "oth_ratio": ratio,
        "tot_ratio": ratio,
        "city": "Test City",
        "state": "FL",
    }


def test_type_three_url_is_official_zip_cbsa_request():
    url = hud_snapshot_url(2026, 1, crosswalk_type="cbsa")

    assert "type=3" in url
    assert "query=All" in url
    assert "year=2026" in url
    assert "quarter=1" in url


def test_cbsa_normalizer_retains_memberships_and_ranks_by_address_ratio():
    rows = normalize_hud_zip_cbsa_payload(
        _payload("cbsa", [_row("01234", "99999", 0.2), _row("01234", "33100", 0.8)]),
        {
            "33100": CBSAIdentity("33100", "Miami, FL", "Metropolitan Statistical Area"),
            "99999": CBSAIdentity("99999", "Not in a CBSA", "Non-CBSA"),
        },
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )

    assert [row["cbsa_code"] for row in rows] == ["33100", "99999"]
    assert rows[0]["is_operational_default"] is True
    assert rows[0]["allocation_ratio_basis"] == "residential_address_ratio"
    assert all(row["ambiguity_flag"] is True for row in rows)


def test_cbsa_normalizer_uses_documented_geoid_over_short_cbsa_field():
    row = _row("33101", "33100", 1.0)
    row["cbsa"] = "60"

    rows = normalize_hud_zip_cbsa_payload(
        _payload("cbsa", [row]),
        {
            "33100": CBSAIdentity(
                "33100", "Miami, FL", "Metropolitan Statistical Area"
            )
        },
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )

    assert rows[0]["cbsa_code"] == "33100"


def test_missing_island_area_cbsa_is_completed_as_explicit_non_cbsa():
    county_rows = normalize_hud_zip_county_payload(
        _payload("county", [_row("96950", "69110", 1.0)]),
        {"69110": CountyIdentity("69110", "Saipan Municipality", "MP")},
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )

    rows, completed = complete_omb_non_cbsa_island_area_rows(county_rows, [])

    assert completed == ("96950",)
    assert rows[0]["cbsa_code"] == "99999"
    assert rows[0]["allocation_ratio_basis"] == "omb_non_cbsa_island_area"
    assert rows[0]["source_name"] == "OMB CBSA delineation (derived non-CBSA)"


def test_composer_requires_matching_county_and_cbsa_zip_coverage():
    county_rows = normalize_hud_zip_county_payload(
        _payload("county", [_row("01234", "12086", 1.0)]),
        {"12086": CountyIdentity("12086", "Miami-Dade County", "FL")},
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )
    cbsa_rows = normalize_hud_zip_cbsa_payload(
        _payload("cbsa", [_row("99998", "33100", 1.0)]),
        {"33100": CBSAIdentity("33100", "Miami, FL", "Metropolitan Statistical Area")},
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )

    with pytest.raises(CrosswalkValidationError, match="coverage differs"):
        compose_hud_zip_geography(
            county_rows,
            cbsa_rows,
            florida_zone_rows=[
                {
                    "county_fips": "12086",
                    "pricing_zone_id": "fl_miami_fort_lauderdale",
                    "pricing_zone": "Miami/Fort Lauderdale",
                }
            ],
            source_file="test.csv.gz",
        )


def test_composer_applies_florida_zone_and_keeps_hud_authority():
    county_rows = normalize_hud_zip_county_payload(
        _payload("county", [_row("33101", "12086", 1.0)]),
        {"12086": CountyIdentity("12086", "Miami-Dade County", "FL")},
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )
    cbsa_rows = normalize_hud_zip_cbsa_payload(
        _payload("cbsa", [_row("33101", "33100", 1.0)]),
        {"33100": CBSAIdentity("33100", "Miami, FL", "Metropolitan Statistical Area")},
        year=2026,
        quarter=1,
        retrieval_date="2026-08-16",
    )

    runtime = compose_hud_zip_geography(
        county_rows,
        cbsa_rows,
        florida_zone_rows=[
            {
                "county_fips": "12086",
                "pricing_zone_id": "fl_miami_fort_lauderdale",
                "pricing_zone": "Miami/Fort Lauderdale",
            }
        ],
        source_file="test.csv.gz",
    )

    assert runtime.loc[0, "geography_kind"] == "hud_usps_exact_zip"
    assert runtime.loc[0, "county_fips"] == "12086"
    assert runtime.loc[0, "cbsa_code"] == "33100"
    assert runtime.loc[0, "pricing_zone_id"] == "fl_miami_fort_lauderdale"

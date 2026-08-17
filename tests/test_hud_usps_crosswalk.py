"""Offline contract tests for the opt-in HUD-USPS acquisition adapter."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from realbooks_cost_model.geo.hud_usps_crosswalk import (
    AGREED_HUD_QUARTER,
    AGREED_HUD_YEAR,
    CountyIdentity,
    CrosswalkValidationError,
    OUTPUT_COLUMNS,
    county_gazetteer_source,
    fetch_hud_snapshot,
    normalize_hud_zip_county_payload,
    parse_county_gazetteer,
    merge_county_identity_lookups,
    write_crosswalk_csv,
)


ROOT = Path(__file__).resolve().parents[1]


def _county_lookup() -> dict[str, CountyIdentity]:
    return {
        "01001": CountyIdentity("01001", "Alpha County", "AL"),
        "01003": CountyIdentity("01003", "Beta County", "AL"),
        "01005": CountyIdentity("01005", "Gamma County", "AL"),
    }


def _result(
    *,
    zip_code: str,
    county_fips: str,
    res_ratio: float,
    tot_ratio: float,
) -> dict[str, object]:
    return {
        "zip": zip_code,
        "geoid": county_fips,
        "res_ratio": res_ratio,
        "bus_ratio": 0.0,
        "oth_ratio": 0.0,
        "tot_ratio": tot_ratio,
        "city": "Test City",
        "state": "AL",
    }


def _payload(
    results: list[dict[str, object]],
    *,
    year: int = 2026,
    quarter: int = 2,
) -> dict[str, object]:
    # This mirrors the response envelope documented by HUD.  Values are
    # deliberately synthetic and never leave the test suite.
    return {
        "data": [
            {
                "year": str(year),
                "quarter": f"Q{quarter}",
                "input": "All",
                "crosswalk_type": "zip-county",
                "results": results,
            }
        ]
    }


def test_normalizer_retains_ambiguity_and_breaks_equal_ratio_tie_by_fips():
    rows = normalize_hud_zip_county_payload(
        _payload(
            [
                _result(
                    zip_code="01234",
                    county_fips="01003",
                    res_ratio=0.5,
                    tot_ratio=0.55,
                ),
                _result(
                    zip_code="01234",
                    county_fips="01001",
                    res_ratio=0.5,
                    tot_ratio=0.45,
                ),
            ]
        ),
        _county_lookup(),
        year=2026,
        quarter=2,
        retrieval_date="2026-08-13",
    )

    assert [row["county_fips"] for row in rows] == ["01001", "01003"]
    assert {row["zip_code"] for row in rows} == {"01234"}
    assert all(row["ambiguity_flag"] is True for row in rows)
    assert all(row["county_count"] == 2 for row in rows)
    assert all(row["tie_break_applied"] is True for row in rows)
    assert rows[0]["is_operational_default"] is True
    assert rows[0]["resolution_rank"] == 1
    assert rows[0]["allocation_ratio_basis"] == "residential_address_ratio"
    assert rows[0]["resolution_method"].startswith("highest_residential")
    assert rows[0]["crosswalk_version"] == "HUD-USPS-2026Q2"


def test_normalizer_falls_back_to_total_ratio_only_when_residential_is_zero():
    rows = normalize_hud_zip_county_payload(
        _payload(
            [
                _result(
                    zip_code="99999",
                    county_fips="01001",
                    res_ratio=0.0,
                    tot_ratio=0.2,
                ),
                _result(
                    zip_code="99999",
                    county_fips="01005",
                    res_ratio=0.0,
                    tot_ratio=0.8,
                ),
            ]
        ),
        _county_lookup(),
        year=2026,
        quarter=2,
        retrieval_date="2026-08-13",
    )

    assert rows[0]["county_fips"] == "01005"
    assert rows[0]["allocation_ratio"] == 0.8
    assert rows[0]["allocation_ratio_basis"] == "total_address_ratio_fallback"
    assert rows[0]["resolution_method"].startswith("highest_total")
    assert rows[0]["tie_break_applied"] is False


def test_agreed_current_snapshot_uses_current_county_identity_with_2020_base():
    rows = normalize_hud_zip_county_payload(
        _payload(
            [
                _result(
                    zip_code="01234",
                    county_fips="01001",
                    res_ratio=1.0,
                    tot_ratio=1.0,
                )
            ],
            year=AGREED_HUD_YEAR,
            quarter=AGREED_HUD_QUARTER,
        ),
        _county_lookup(),
        year=AGREED_HUD_YEAR,
        quarter=AGREED_HUD_QUARTER,
        retrieval_date="2026-08-13",
    )

    assert rows[0]["crosswalk_version"] == "HUD-USPS-2026Q1"
    assert rows[0]["census_geography_vintage"] == "2020"
    assert rows[0]["county_name_source"].startswith("U.S. Census Bureau 2025")
    assert rows[0]["county_name_source_url"].endswith(
        "/2025_Gaz_counties_national.zip"
    )


def test_county_source_switches_at_hud_2023q1_boundary():
    assert county_gazetteer_source(2022, 4).census_geography_vintage == "2010"
    assert county_gazetteer_source(2023, 1).census_geography_vintage == "2020"
    with pytest.raises(CrosswalkValidationError, match="2000 Census lookup"):
        county_gazetteer_source(2011, 4)


def test_normalizer_rejects_county_missing_from_official_name_lookup():
    payload = _payload(
        [
            _result(
                zip_code="01234",
                county_fips="01999",
                res_ratio=1.0,
                tot_ratio=1.0,
            )
        ]
    )

    with pytest.raises(CrosswalkValidationError, match="official county-name lookup"):
        normalize_hud_zip_county_payload(
            payload,
            _county_lookup(),
            year=2026,
            quarter=2,
            retrieval_date="2026-08-13",
        )


def test_normalizer_uses_documented_geoid_over_short_county_field():
    result = _result(
        zip_code="00801",
        county_fips="78030",
        res_ratio=1.0,
        tot_ratio=1.0,
    )
    result["county"] = "60"

    rows = normalize_hud_zip_county_payload(
        _payload([result]),
        {"78030": CountyIdentity("78030", "St. Thomas Island", "VI")},
        year=2026,
        quarter=2,
        retrieval_date="2026-08-13",
    )

    assert rows[0]["county_fips"] == "78030"


def test_state_equivalent_geoid_is_explicitly_quarantined_without_county_guess():
    result = _result(
        zip_code="96799",
        county_fips="60",
        res_ratio=1.0,
        tot_ratio=1.0,
    )
    result["state"] = "AS"
    result["city"] = "PAGO PAGO"
    quarantined: list[dict[str, object]] = []

    rows = normalize_hud_zip_county_payload(
        _payload([result]),
        {},
        year=2026,
        quarter=2,
        retrieval_date="2026-08-13",
        quarantined_rows=quarantined,
    )

    assert rows == []
    assert quarantined[0]["zip_code"] == "96799"
    assert quarantined[0]["source_geoid"] == "60"
    assert quarantined[0]["state_code"] == "AS"
    assert "no five-digit county allocation" in str(
        quarantined[0]["quarantine_reason"]
    )


def test_normalizer_refuses_a_partial_query_payload_as_full_reference():
    payload = _payload(
        [
            _result(
                zip_code="01234",
                county_fips="01001",
                res_ratio=1.0,
                tot_ratio=1.0,
            )
        ]
    )
    payload["data"][0]["input"] = "AL"

    with pytest.raises(CrosswalkValidationError, match="query=All"):
        normalize_hud_zip_county_payload(
            payload,
            _county_lookup(),
            year=2026,
            quarter=2,
            retrieval_date="2026-08-13",
        )


def test_parser_reads_official_gazetteer_fields_from_zip():
    table = "USPS\tGEOID\tANSICODE\tNAME\nAL\t01001\t00161526\tAlpha County\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("2020_Gaz_counties_national.txt", table)

    lookup = parse_county_gazetteer(buffer.getvalue())

    assert lookup == {
        "01001": CountyIdentity(
            county_fips="01001", county_name="Alpha County", state_code="AL"
        )
    }


def test_parser_reads_2020_national_county_codes_including_island_areas():
    table = (
        "STATE|STATEFP|COUNTYFP|COUNTYNS|COUNTYNAME|CLASSFP|FUNCSTAT\n"
        "VI|78|010|02378248|St. Croix Island|H4|N\n"
        "VI|78|020|02378249|St. John Island|H4|N\n"
        "VI|78|030|02378250|St. Thomas Island|H4|N\n"
    ).encode()

    lookup = parse_county_gazetteer(
        table, expected_census_geography_vintage="2020"
    )

    assert lookup["78030"] == CountyIdentity(
        county_fips="78030", county_name="St. Thomas Island", state_code="VI"
    )


def test_current_county_identities_win_and_island_supplement_fills_gaps():
    current = {
        "09110": CountyIdentity(
            county_fips="09110",
            county_name="Capitol Planning Region",
            state_code="CT",
            source_name="current gazetteer",
        )
    }
    supplement = {
        "09003": CountyIdentity(
            county_fips="09003", county_name="Hartford County", state_code="CT"
        ),
        "78030": CountyIdentity(
            county_fips="78030", county_name="St. Thomas Island", state_code="VI"
        ),
    }

    merged = merge_county_identity_lookups(current, supplement)

    assert merged["09110"].county_name == "Capitol Planning Region"
    assert merged["78030"].county_name == "St. Thomas Island"


def test_parser_reads_2010_windows_1252_county_names():
    table = (
        "USPS\tGEOID\tANSICODE\tNAME\n"
        "NM\t35013\t00929109\tDoña Ana County\n"
    ).encode("cp1252")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Gaz_counties_national.txt", table)

    lookup = parse_county_gazetteer(buffer.getvalue())

    assert lookup["35013"].county_name == "Doña Ana County"


def test_parser_rejects_county_gazetteer_vintage_mismatch():
    table_2010 = (
        "USPS\tGEOID\tANSICODE\tNAME\tPOP10\tHU10\n"
        "AL\t01001\t00161526\tAlpha County\t1\t1\n"
    ).encode()

    with pytest.raises(CrosswalkValidationError, match="expected 2020"):
        parse_county_gazetteer(
            table_2010, expected_census_geography_vintage="2020"
        )


def test_missing_hud_token_makes_no_request(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be touched without a token")

    monkeypatch.setattr("urllib.request.urlopen", forbidden)

    result = fetch_hud_snapshot("", year=2026, quarter=2)

    assert result.content is None
    assert "HUD_USER_ACCESS_TOKEN is missing" in result.warnings[0]


def test_hud_token_is_header_only_and_never_enters_url(monkeypatch):
    captured = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        @staticmethod
        def read() -> bytes:
            return b'{"data": []}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    result = fetch_hud_snapshot("test-secret", year=2026, quarter=2)

    assert result.status_code == 200
    assert captured["authorization"] == "Bearer test-secret"
    assert "test-secret" not in captured["url"]
    assert "type=2" in captured["url"]
    assert "query=All" in captured["url"]


def test_csv_writer_uses_stable_schema_and_preserves_leading_zero_zip(tmp_path):
    rows = normalize_hud_zip_county_payload(
        _payload(
            [
                _result(
                    zip_code="01234",
                    county_fips="01001",
                    res_ratio=1.0,
                    tot_ratio=1.0,
                )
            ]
        ),
        _county_lookup(),
        year=2026,
        quarter=2,
        retrieval_date="2026-08-13",
    )
    output = tmp_path / "crosswalk.csv"

    write_crosswalk_csv(output, rows)

    with output.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        written = list(reader)
    assert tuple(reader.fieldnames or ()) == OUTPUT_COLUMNS
    assert written[0]["zip_code"] == "01234"
    assert written[0]["is_operational_default"] == "true"
    assert written[0]["ambiguity_flag"] == "false"


def test_checked_in_manifest_points_to_hash_verified_active_hud_artifact():
    legacy_manifest = json.loads(
        (
            ROOT
            / "data/reference/hud_usps_zip_county_crosswalk.manifest.json"
        ).read_text(encoding="utf-8")
    )
    active_manifest = json.loads(
        (
            ROOT
            / "data/reference/hud_usps_zip_geography_crosswalk.manifest.json"
        ).read_text(encoding="utf-8")
    )

    assert legacy_manifest["status"] == "superseded_by_active_composed_manifest"
    assert active_manifest["status"] == "acquired_validated_active"
    assert active_manifest["crosswalk_version"] == "HUD-USPS-2026Q1"
    assert active_manifest["artifact"]["row_count"] == 54554
    assert active_manifest["artifact"]["unique_zip_count"] == 39476
    assert active_manifest["artifact"]["quarantined_non_county_zip_count"] == 8
    assert active_manifest["artifact"]["derived_omb_non_cbsa_zip_count"] == 3
    assert legacy_manifest["active_artifact"]["sha256"] == active_manifest[
        "artifact"
    ]["sha256"]

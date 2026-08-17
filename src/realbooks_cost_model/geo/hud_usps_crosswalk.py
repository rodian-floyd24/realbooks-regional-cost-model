"""Acquire and normalize a governed HUD-USPS ZIP-to-county snapshot.

The HUD-USPS source is a quarterly, one-to-many crosswalk.  This module keeps
every ZIP/county membership and adds an explicit operational rank; it never
collapses the source into a falsely one-to-one table.  Network access is kept
out of request-time pricing and is only used by the opt-in acquisition script.

HUD's API requires a registered bearer token.  Tokens are accepted by the
fetch function but are never written to artifacts, logs, URLs, or manifests.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from realbooks_cost_model.geo.nationwide_geography import (
    OUTPUT_COLUMNS as RUNTIME_OUTPUT_COLUMNS,
    parse_cbsa_delineation,
)


HUD_USPS_API_URL = "https://www.huduser.gov/hudapi/public/usps"
HUD_USPS_DOCUMENTATION_URL = (
    "https://www.huduser.gov/portal/datasets/usps_crosswalk.html"
)
HUD_USPS_API_DOCUMENTATION_URL = (
    "https://www.huduser.gov/portal/dataset/uspszip-api.html"
)
CENSUS_2020_COUNTY_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2025_Gazetteer/2025_Gaz_counties_national.zip"
)
CENSUS_2020_COUNTY_CODES_URL = (
    "https://www2.census.gov/geo/docs/reference/codes2020/"
    "national_county2020.txt"
)
CENSUS_2010_COUNTY_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "Gaz_counties_national.zip"
)
CENSUS_2010_GAZETTEER_DOCUMENTATION_URL = (
    "https://www.census.gov/geographies/reference-files/2010/"
    "geo/gazetter-file.html"
)
CENSUS_2020_GAZETTEER_DOCUMENTATION_URL = (
    "https://www.census.gov/geographies/reference-files/time-series/geo/"
    "gazetteer-files.2025.html"
)
CENSUS_2020_COUNTY_CODES_DOCUMENTATION_URL = (
    "https://www2.census.gov/geo/docs/reference/codes2020/"
)
# HUD's official update schedule listed 2026 Q1 as the current release when
# this reference lane was refreshed on 2026-08-16.
AGREED_HUD_YEAR = 2026
AGREED_HUD_QUARTER = 1
HUD_TOKEN_ENV_VAR = "HUD_USER_ACCESS_TOKEN"
USER_AGENT = (
    "realbooks-regional-cost-model/0.1 "
    "(research prototype; quarterly geography reference acquisition)"
)
SOURCE_NAME = "HUD-USPS ZIP Code Crosswalk"

OUTPUT_COLUMNS = (
    "zip_code",
    "county_fips",
    "county_name",
    "state_code",
    "res_ratio",
    "bus_ratio",
    "oth_ratio",
    "tot_ratio",
    "allocation_ratio",
    "allocation_ratio_basis",
    "resolution_rank",
    "is_operational_default",
    "resolution_method",
    "ambiguity_flag",
    "county_count",
    "tie_break_applied",
    "crosswalk_version",
    "source_name",
    "source_url",
    "source_year",
    "source_quarter",
    "retrieval_date",
    "census_geography_vintage",
    "county_name_source",
    "county_name_source_url",
    "usps_preferred_city",
    "usps_preferred_state",
)

CBSA_OUTPUT_COLUMNS = (
    "zip_code",
    "cbsa_code",
    "cbsa_name",
    "cbsa_type",
    "res_ratio",
    "bus_ratio",
    "oth_ratio",
    "tot_ratio",
    "allocation_ratio",
    "allocation_ratio_basis",
    "resolution_rank",
    "is_operational_default",
    "resolution_method",
    "ambiguity_flag",
    "cbsa_count",
    "tie_break_applied",
    "crosswalk_version",
    "source_name",
    "source_url",
    "source_year",
    "source_quarter",
    "retrieval_date",
)

COUNTY_QUARANTINE_COLUMNS = (
    "zip_code",
    "source_geoid",
    "state_code",
    "usps_preferred_city",
    "res_ratio",
    "bus_ratio",
    "oth_ratio",
    "tot_ratio",
    "crosswalk_version",
    "source_name",
    "source_url",
    "retrieval_date",
    "quarantine_reason",
)

NON_COUNTY_STATE_EQUIVALENT_GEOIDS = {
    "60": "AS",
    "64": "FM",
    "66": "GU",
    "68": "MH",
    "69": "MP",
    "70": "PW",
    "78": "VI",
}

OMB_NON_CBSA_ISLAND_AREA_STATE_CODES = {"AS", "GU", "MP", "VI"}


class CrosswalkValidationError(ValueError):
    """Raised before publication when source data violate the governed schema."""


@dataclass(frozen=True)
class FetchResult:
    """Non-raising result for an external public-data request."""

    content: bytes | None
    warnings: tuple[str, ...] = ()
    status_code: int | None = None


@dataclass(frozen=True)
class CountyIdentity:
    """Official county identity used to enrich HUD's five-digit GEOID."""

    county_fips: str
    county_name: str
    state_code: str
    source_name: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class CBSAIdentity:
    """Official OMB statistical-area identity for a HUD CBSA code."""

    cbsa_code: str
    cbsa_name: str
    cbsa_type: str


@dataclass(frozen=True)
class CountyGazetteerSource:
    """Official county lookup matched to a HUD crosswalk geography vintage."""

    name: str
    url: str
    documentation_url: str
    census_geography_vintage: str


CENSUS_2010_COUNTY_GAZETTEER = CountyGazetteerSource(
    name="U.S. Census Bureau 2010 National Counties Gazetteer",
    url=CENSUS_2010_COUNTY_GAZETTEER_URL,
    documentation_url=CENSUS_2010_GAZETTEER_DOCUMENTATION_URL,
    census_geography_vintage="2010",
)
CENSUS_2020_COUNTY_GAZETTEER = CountyGazetteerSource(
    name="U.S. Census Bureau 2025 National Counties Gazetteer",
    url=CENSUS_2020_COUNTY_GAZETTEER_URL,
    documentation_url=CENSUS_2020_GAZETTEER_DOCUMENTATION_URL,
    census_geography_vintage="2020",
)


def crosswalk_version(year: int, quarter: int) -> str:
    """Return the canonical version label for one pinned HUD quarter."""
    _validate_year_quarter(year, quarter)
    return f"HUD-USPS-{year}Q{quarter}"


def county_gazetteer_source(year: int, quarter: int) -> CountyGazetteerSource:
    """Return the Census county source matching HUD's documented vintage.

    HUD documents that 2012 Q1 through 2022 Q4 use 2010 Census geography and
    2023 Q1 onward use 2020 Census geography.  Earlier HUD releases use 2000
    geography and are deliberately unsupported until a governed 2000 county
    identity source is added.
    """
    _validate_year_quarter(year, quarter)
    if year < 2012:
        raise CrosswalkValidationError(
            "automatic county identity enrichment supports HUD 2012 Q1 onward; "
            "2010-2011 releases require a governed 2000 Census lookup"
        )
    if year <= 2022:
        return CENSUS_2010_COUNTY_GAZETTEER
    return CENSUS_2020_COUNTY_GAZETTEER


def hud_snapshot_url(
    year: int, quarter: int, *, crosswalk_type: str = "county"
) -> str:
    """Return the credential-free request URL (the token belongs in a header)."""
    _validate_year_quarter(year, quarter)
    type_code = {"county": 2, "cbsa": 3}.get(crosswalk_type)
    if type_code is None:
        raise CrosswalkValidationError("crosswalk_type must be county or cbsa")
    query = urllib.parse.urlencode(
        {"type": type_code, "query": "All", "year": year, "quarter": quarter}
    )
    return f"{HUD_USPS_API_URL}?{query}"


def fetch_hud_snapshot(
    token: str,
    *,
    year: int,
    quarter: int,
    crosswalk_type: str = "county",
    timeout_seconds: float = 120.0,
) -> FetchResult:
    """Fetch one complete HUD ZIP-to-county quarter in a single API request.

    The caller must obtain a token through HUD's documented registration flow.
    HTTP and network failures are returned as warnings so collection failures do
    not break the estimator or its offline test suite.
    """
    if not token.strip():
        return FetchResult(
            content=None,
            warnings=(
                f"{HUD_TOKEN_ENV_VAR} is missing; HUD requires a registered "
                "bearer token and no request was made.",
            ),
        )
    return _fetch_bytes(
        hud_snapshot_url(year, quarter, crosswalk_type=crosswalk_type),
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token.strip()}",
        },
        timeout_seconds=timeout_seconds,
        source_label="HUD-USPS API",
    )


def fetch_county_gazetteer(
    *,
    year: int = AGREED_HUD_YEAR,
    quarter: int = AGREED_HUD_QUARTER,
    timeout_seconds: float = 60.0,
) -> FetchResult:
    """Fetch the official county-name lookup matched to the HUD snapshot."""
    source = county_gazetteer_source(year, quarter)
    return _fetch_bytes(
        source.url,
        headers={"Accept": "application/zip"},
        timeout_seconds=timeout_seconds,
        source_label=f"Census {source.census_geography_vintage} county Gazetteer",
    )


def fetch_2020_county_code_supplement(
    *, timeout_seconds: float = 60.0
) -> FetchResult:
    """Fetch 2020 county codes that include the Census Island Areas.

    Annual national Gazetteers cover the 50 states, DC, and Puerto Rico. HUD's
    nationwide USPS source also contains U.S. Virgin Islands ZIPs, so the
    official 2020 county-code file is required as a validated supplement.
    """
    return _fetch_bytes(
        CENSUS_2020_COUNTY_CODES_URL,
        headers={"Accept": "text/plain"},
        timeout_seconds=timeout_seconds,
        source_label="Census 2020 national county codes",
    )


def _fetch_bytes(
    url: str,
    *,
    headers: Mapping[str, str],
    timeout_seconds: float,
    source_label: str,
) -> FetchResult:
    request_headers = {"User-Agent": USER_AGENT, **dict(headers)}
    request = urllib.request.Request(url, headers=request_headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
            content = response.read()
            status = getattr(response, "status", 200)
        return FetchResult(content=content, status_code=int(status))
    except urllib.error.HTTPError as exc:
        guidance = ""
        if exc.code == 401:
            guidance = " (authentication failed; refresh the HUD bearer token)"
        elif exc.code == 403:
            guidance = " (the HUD account is not registered for this dataset API)"
        return FetchResult(
            content=None,
            warnings=(f"{source_label}: HTTP {exc.code}{guidance}",),
            status_code=exc.code,
        )
    except urllib.error.URLError as exc:
        return FetchResult(
            content=None,
            warnings=(f"{source_label}: network error ({exc.reason})",),
        )
    except (TimeoutError, OSError) as exc:
        return FetchResult(
            content=None,
            warnings=(f"{source_label}: timeout/connection error ({exc})",),
        )


def parse_county_gazetteer(
    content: bytes,
    *,
    expected_census_geography_vintage: str | None = None,
    source_name: str | None = None,
    source_url: str | None = None,
) -> dict[str, CountyIdentity]:
    """Parse an official Census national county identity reference.

    HUD 2023 Q1 onward uses 2020 Census geography. The acquisition flow merges
    the current annual tab-delimited Gazetteer (including Connecticut's newer
    county equivalents) with the pipe-delimited 2020 national county-code file
    (including Island Areas). Older snapshots retain the same parser for their
    historical Gazetteer.
    """
    raw = _read_gazetteer_text(content)
    first_line = raw.splitlines()[0] if raw.splitlines() else ""
    delimiter = "|" if "|" in first_line else "\t"
    reader = csv.DictReader(io.StringIO(raw), delimiter=delimiter)
    fieldnames = {str(name).strip() for name in (reader.fieldnames or ())}
    if expected_census_geography_vintage == "2010" and not {
        "POP10",
        "HU10",
    } <= fieldnames:
        raise CrosswalkValidationError(
            "county Gazetteer does not match the expected 2010 geography source"
        )
    if expected_census_geography_vintage == "2020" and {
        "POP10",
        "HU10",
    } & fieldnames:
        raise CrosswalkValidationError(
            "county Gazetteer does not match the expected 2020 geography source"
        )
    if expected_census_geography_vintage not in {None, "2010", "2020"}:
        raise CrosswalkValidationError(
            "expected Census geography vintage must be 2010 or 2020"
        )
    lookup: dict[str, CountyIdentity] = {}
    for source_row in reader:
        row = {str(key).strip(): value.strip() for key, value in source_row.items()}
        state_fips = row.get("STATEFP", "")
        county_part = row.get("COUNTYFP", "")
        county_fips = row.get("GEOID", "") or f"{state_fips}{county_part}"
        county_name = row.get("NAME", "") or row.get("COUNTYNAME", "")
        state_code = row.get("USPS", "") or row.get("STATE", "")
        if state_fips or county_part:
            if not (
                len(state_fips) == 2
                and state_fips.isdigit()
                and len(county_part) == 3
                and county_part.isdigit()
            ):
                raise CrosswalkValidationError(
                    "Census county-code file contains invalid STATEFP/COUNTYFP"
                )
        if not (len(county_fips) == 5 and county_fips.isdigit()):
            raise CrosswalkValidationError(
                "Census county Gazetteer contains an invalid or missing GEOID"
            )
        if not county_name:
            raise CrosswalkValidationError(
                f"Census county Gazetteer is missing NAME for {county_fips}"
            )
        if not (len(state_code) == 2 and state_code.isalpha()):
            raise CrosswalkValidationError(
                f"Census county Gazetteer has invalid USPS code for {county_fips}"
            )
        if county_fips in lookup:
            raise CrosswalkValidationError(
                f"Census county Gazetteer repeats GEOID {county_fips}"
            )
        lookup[county_fips] = CountyIdentity(
            county_fips=county_fips,
            county_name=county_name,
            state_code=state_code.upper(),
            source_name=source_name,
            source_url=source_url,
        )
    if not lookup:
        raise CrosswalkValidationError("Census county Gazetteer contains no rows")
    return lookup


def merge_county_identity_lookups(
    current: Mapping[str, CountyIdentity],
    supplement: Mapping[str, CountyIdentity],
) -> dict[str, CountyIdentity]:
    """Fill Island Area gaps without overriding current county identities.

    The current annual Gazetteer wins for duplicate FIPS codes, which preserves
    post-2022 Connecticut planning regions. The 2020 national code list fills
    only entities omitted from annual Gazetteers. Conflicting state codes are a
    hard validation error.
    """
    merged = dict(current)
    for county_fips, identity in supplement.items():
        existing = merged.get(county_fips)
        if existing is None:
            merged[county_fips] = identity
            continue
        if existing.state_code != identity.state_code:
            raise CrosswalkValidationError(
                f"county FIPS {county_fips} has conflicting official state codes"
            )
    return merged


def _read_gazetteer_text(content: bytes) -> str:
    if content.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                candidates = sorted(
                    name
                    for name in archive.namelist()
                    if name.lower().endswith((".txt", ".tsv"))
                )
                if len(candidates) != 1:
                    raise CrosswalkValidationError(
                        "Census county Gazetteer ZIP must contain exactly one text table"
                    )
                content = archive.read(candidates[0])
        except zipfile.BadZipFile as exc:
            raise CrosswalkValidationError(
                "Census county Gazetteer is not a valid ZIP archive"
            ) from exc
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        # The Census 2010 national file is Windows-1252 encoded (for example,
        # Doña Ana County) while the 2020 file is UTF-8.  CP1252 is a strict,
        # deterministic fallback for the older official release.
        try:
            return content.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise CrosswalkValidationError(
                "Census county Gazetteer is neither UTF-8 nor Windows-1252 text"
            ) from exc


def parse_hud_payload(content: bytes) -> Any:
    """Decode a HUD response without making assumptions about row values."""
    try:
        return json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CrosswalkValidationError("HUD-USPS response is not valid UTF-8 JSON") from exc


def normalize_hud_zip_county_payload(
    payload: Any,
    county_lookup: Mapping[str, CountyIdentity],
    *,
    year: int,
    quarter: int,
    retrieval_date: str,
    quarantined_rows: list[dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    """Normalize an official HUD type-2 payload and retain every membership.

    Operational ranking is deterministic.  A ZIP uses ``RES_RATIO`` when at
    least one membership has a positive residential share, otherwise it falls
    back to ``TOT_RATIO``.  Descending ratio is followed by ascending county
    FIPS as the stable tie-break.  Source ratios are never renormalized.
    """
    _validate_year_quarter(year, quarter)
    try:
        date.fromisoformat(retrieval_date)
    except ValueError as exc:
        raise CrosswalkValidationError(
            "retrieval_date must be an ISO YYYY-MM-DD date"
        ) from exc
    version = crosswalk_version(year, quarter)
    source_url = hud_snapshot_url(year, quarter)
    county_source = county_gazetteer_source(year, quarter)
    raw_rows = _extract_result_rows(payload)
    if not raw_rows:
        raise CrosswalkValidationError("HUD-USPS response contains no result rows")

    normalized: list[dict[str, object]] = []
    seen_keys: set[tuple[str, str]] = set()
    for raw_row in raw_rows:
        row = _casefold_mapping(raw_row)
        source_year = _first_present(row, "_envelope_year", "year")
        source_quarter = _first_present(row, "_envelope_quarter", "quarter")
        source_query = _first_present(
            row, "_envelope_input", "input", "query"
        )
        source_crosswalk_type = str(
            _first_present(
                row, "_envelope_crosswalk_type", "crosswalk_type", default=""
            )
        ).strip().lower().replace("_", "-")
        if source_year is None or source_quarter is None:
            raise CrosswalkValidationError(
                "HUD response must carry year and quarter source metadata"
            )
        if int(str(source_year)) != year:
            raise CrosswalkValidationError(
                f"HUD response year {source_year!r} does not match requested {year}"
            )
        if _quarter_number(source_quarter) != quarter:
            raise CrosswalkValidationError(
                f"HUD response quarter {source_quarter!r} does not match requested Q{quarter}"
            )
        if str(source_query).strip().lower() != "all":
            raise CrosswalkValidationError(
                "full reference publication requires the documented query=All payload"
            )
        if source_crosswalk_type != "zip-county":
            raise CrosswalkValidationError(
                "HUD response crosswalk_type must be zip-county"
            )

        zip_code = _code(
            _first_present(row, "zip", "zip_code", "zipcode"),
            width=5,
            label="ZIP",
        )
        # HUD documents GEOID as the output geography for API requests.
        # query=All responses can also contain a shorter ``county`` field; it
        # must not override the GEOID.
        source_geoid = str(
            _first_present(row, "geoid", "county_fips", "county", default="")
        ).strip()
        ratio_fields = {
            "res_ratio": ("res_ratio",),
            "bus_ratio": ("bus_ratio",),
            "oth_ratio": ("oth_ratio",),
            "tot_ratio": ("tot_ratio", "total_ratio"),
        }
        ratios = {
            output_name: _ratio(
                _first_present(row, *source_names), output_name
            )
            for output_name, source_names in ratio_fields.items()
        }
        preferred_state = str(
            _first_present(row, "usps_zip_pref_state", "state", default="")
        ).strip().upper()
        state_equivalent = NON_COUNTY_STATE_EQUIVALENT_GEOIDS.get(source_geoid)
        if state_equivalent is not None:
            if preferred_state != state_equivalent:
                raise CrosswalkValidationError(
                    "HUD non-county GEOID disagrees with USPS preferred state"
                )
            if quarantined_rows is None:
                raise CrosswalkValidationError(
                    f"HUD ZIP {zip_code} has non-county GEOID {source_geoid}; "
                    "an explicit quarantine sink is required because no county can "
                    "be inferred"
                )
            quarantined_rows.append(
                {
                    "zip_code": zip_code,
                    "source_geoid": source_geoid,
                    "state_code": preferred_state,
                    "usps_preferred_city": str(
                        _first_present(
                            row, "usps_zip_pref_city", "city", default=""
                        )
                    ).strip(),
                    **ratios,
                    "crosswalk_version": version,
                    "source_name": SOURCE_NAME,
                    "source_url": source_url,
                    "retrieval_date": retrieval_date,
                    "quarantine_reason": (
                        "HUD type-2 returned a two-digit state/associated-state GEOID; "
                        "no five-digit county allocation was published"
                    ),
                }
            )
            continue
        county_fips = _code(source_geoid, width=5, label="county FIPS")
        key = (zip_code, county_fips)
        if key in seen_keys:
            raise CrosswalkValidationError(
                f"HUD-USPS response repeats ZIP/county membership {zip_code}/{county_fips}"
            )
        seen_keys.add(key)

        identity = county_lookup.get(county_fips)
        if identity is None:
            raise CrosswalkValidationError(
                f"county FIPS {county_fips} is absent from the official county-name lookup"
            )
        normalized.append(
            {
                "zip_code": zip_code,
                "county_fips": county_fips,
                "county_name": identity.county_name,
                "state_code": identity.state_code,
                **ratios,
                "crosswalk_version": version,
                "source_name": SOURCE_NAME,
                "source_url": source_url,
                "source_year": year,
                "source_quarter": f"Q{quarter}",
                "retrieval_date": retrieval_date,
                "census_geography_vintage": (
                    county_source.census_geography_vintage
                ),
                "county_name_source": identity.source_name or county_source.name,
                "county_name_source_url": identity.source_url or county_source.url,
                "usps_preferred_city": str(
                    _first_present(
                        row, "usps_zip_pref_city", "city", default=""
                    )
                ).strip(),
                "usps_preferred_state": preferred_state,
            }
        )

    grouped: dict[str, list[dict[str, object]]] = {}
    for row in normalized:
        grouped.setdefault(str(row["zip_code"]), []).append(row)

    output: list[dict[str, object]] = []
    for zip_code in sorted(grouped):
        memberships = grouped[zip_code]
        use_residential = any(float(row["res_ratio"]) > 0.0 for row in memberships)
        ratio_field = "res_ratio" if use_residential else "tot_ratio"
        ratio_basis = (
            "residential_address_ratio"
            if use_residential
            else "total_address_ratio_fallback"
        )
        method = (
            "highest_residential_address_ratio_then_county_fips"
            if use_residential
            else "highest_total_address_ratio_then_county_fips"
        )
        if not any(float(row[ratio_field]) > 0.0 for row in memberships):
            raise CrosswalkValidationError(
                f"ZIP {zip_code} has neither a positive residential nor total ratio"
            )

        ranked = sorted(
            memberships,
            key=lambda row: (-float(row[ratio_field]), str(row["county_fips"])),
        )
        top_ratio = float(ranked[0][ratio_field])
        tie_break_applied = sum(
            1 for row in ranked if float(row[ratio_field]) == top_ratio
        ) > 1
        county_count = len(ranked)
        for rank, row in enumerate(ranked, start=1):
            record = dict(row)
            record.update(
                {
                    "allocation_ratio": float(row[ratio_field]),
                    "allocation_ratio_basis": ratio_basis,
                    "resolution_rank": rank,
                    "is_operational_default": rank == 1,
                    "resolution_method": method,
                    "ambiguity_flag": county_count > 1,
                    "county_count": county_count,
                    "tie_break_applied": tie_break_applied,
                }
            )
            output.append(record)

    return output


def parse_cbsa_identities(content: bytes) -> dict[str, CBSAIdentity]:
    """Parse OMB's July 2023 county/CBSA workbook into unique CBSA identities."""
    frame = parse_cbsa_delineation(content)
    identities: dict[str, CBSAIdentity] = {}
    for row in frame[["cbsa_code", "cbsa_name", "cbsa_type"]].drop_duplicates().itertuples(
        index=False
    ):
        identity = CBSAIdentity(
            cbsa_code=str(row.cbsa_code),
            cbsa_name=str(row.cbsa_name),
            cbsa_type=str(row.cbsa_type),
        )
        existing = identities.get(identity.cbsa_code)
        if existing is not None and existing != identity:
            raise CrosswalkValidationError(
                f"OMB workbook carries conflicting identity for CBSA {identity.cbsa_code}"
            )
        identities[identity.cbsa_code] = identity
    # HUD conventionally uses 99999 for ZIP addresses outside a CBSA.  It is
    # not an OMB statistical area and is kept explicitly as a non-CBSA bucket.
    identities["99999"] = CBSAIdentity("99999", "Not in a CBSA", "Non-CBSA")
    return identities


def normalize_hud_zip_cbsa_payload(
    payload: Any,
    cbsa_lookup: Mapping[str, CBSAIdentity],
    *,
    year: int,
    quarter: int,
    retrieval_date: str,
) -> list[dict[str, object]]:
    """Normalize an official HUD type-3 ZIP-to-CBSA payload."""
    _validate_year_quarter(year, quarter)
    try:
        date.fromisoformat(retrieval_date)
    except ValueError as exc:
        raise CrosswalkValidationError(
            "retrieval_date must be an ISO YYYY-MM-DD date"
        ) from exc
    raw_rows = _extract_result_rows(payload)
    if not raw_rows:
        raise CrosswalkValidationError("HUD-USPS response contains no result rows")

    version = crosswalk_version(year, quarter)
    source_url = hud_snapshot_url(year, quarter, crosswalk_type="cbsa")
    normalized: list[dict[str, object]] = []
    seen_keys: set[tuple[str, str]] = set()
    for raw_row in raw_rows:
        row = _casefold_mapping(raw_row)
        _validate_envelope(
            row,
            year=year,
            quarter=quarter,
            expected_crosswalk_type="zip-cbsa",
        )
        zip_code = _code(
            _first_present(row, "zip", "zip_code", "zipcode"),
            width=5,
            label="ZIP",
        )
        cbsa_code = _code(
            _first_present(row, "geoid", "cbsa_code", "cbsa"),
            width=5,
            label="CBSA code",
        )
        key = (zip_code, cbsa_code)
        if key in seen_keys:
            raise CrosswalkValidationError(
                f"HUD-USPS response repeats ZIP/CBSA membership {zip_code}/{cbsa_code}"
            )
        seen_keys.add(key)
        identity = cbsa_lookup.get(cbsa_code)
        if identity is None:
            raise CrosswalkValidationError(
                f"CBSA {cbsa_code} is absent from the official OMB identity lookup"
            )
        ratios = {
            output_name: _ratio(
                _first_present(row, *source_names), output_name
            )
            for output_name, source_names in {
                "res_ratio": ("res_ratio",),
                "bus_ratio": ("bus_ratio",),
                "oth_ratio": ("oth_ratio",),
                "tot_ratio": ("tot_ratio", "total_ratio"),
            }.items()
        }
        normalized.append(
            {
                "zip_code": zip_code,
                "cbsa_code": cbsa_code,
                "cbsa_name": identity.cbsa_name,
                "cbsa_type": identity.cbsa_type,
                **ratios,
                "crosswalk_version": version,
                "source_name": SOURCE_NAME,
                "source_url": source_url,
                "source_year": year,
                "source_quarter": f"Q{quarter}",
                "retrieval_date": retrieval_date,
            }
        )

    grouped: dict[str, list[dict[str, object]]] = {}
    for row in normalized:
        grouped.setdefault(str(row["zip_code"]), []).append(row)
    output: list[dict[str, object]] = []
    for zip_code in sorted(grouped):
        memberships = grouped[zip_code]
        use_residential = any(float(row["res_ratio"]) > 0.0 for row in memberships)
        ratio_field = "res_ratio" if use_residential else "tot_ratio"
        if not any(float(row[ratio_field]) > 0.0 for row in memberships):
            raise CrosswalkValidationError(
                f"ZIP {zip_code} has neither a positive residential nor total ratio"
            )
        ranked = sorted(
            memberships,
            key=lambda row: (-float(row[ratio_field]), str(row["cbsa_code"])),
        )
        top_ratio = float(ranked[0][ratio_field])
        tie_break_applied = sum(
            float(row[ratio_field]) == top_ratio for row in ranked
        ) > 1
        for rank, row in enumerate(ranked, start=1):
            record = dict(row)
            record.update(
                {
                    "allocation_ratio": float(row[ratio_field]),
                    "allocation_ratio_basis": (
                        "residential_address_ratio"
                        if use_residential
                        else "total_address_ratio_fallback"
                    ),
                    "resolution_rank": rank,
                    "is_operational_default": rank == 1,
                    "resolution_method": (
                        "highest_residential_address_ratio_then_cbsa_code"
                        if use_residential
                        else "highest_total_address_ratio_then_cbsa_code"
                    ),
                    "ambiguity_flag": len(ranked) > 1,
                    "cbsa_count": len(ranked),
                    "tie_break_applied": tie_break_applied,
                }
            )
            output.append(record)
    return output


def complete_omb_non_cbsa_island_area_rows(
    county_rows: Sequence[Mapping[str, object]],
    cbsa_rows: Sequence[Mapping[str, object]],
) -> tuple[list[dict[str, object]], tuple[str, ...]]:
    """Complete county-resolved Island Area ZIPs omitted from HUD type 3.

    OMB does not define CBSAs in the Island Areas. HUD type 3 nevertheless
    omits some Northern Mariana Islands ZIPs instead of publishing its usual
    99999 non-CBSA bucket. This adds an explicitly derived runtime row only for
    known Island Area states; every other coverage difference remains fatal.
    """
    output = [dict(row) for row in cbsa_rows]
    county_zips = {str(row["zip_code"]) for row in county_rows}
    cbsa_zips = {str(row["zip_code"]) for row in cbsa_rows}
    cbsa_only = sorted(cbsa_zips - county_zips)
    if cbsa_only:
        raise CrosswalkValidationError(
            f"HUD CBSA rows contain ZIPs absent from county rows: {cbsa_only[:5]}"
        )

    completed: list[str] = []
    for zip_code in sorted(county_zips - cbsa_zips):
        memberships = [
            row for row in county_rows if str(row["zip_code"]) == zip_code
        ]
        state_codes = {str(row["state_code"]) for row in memberships}
        if len(state_codes) != 1 or not state_codes <= OMB_NON_CBSA_ISLAND_AREA_STATE_CODES:
            raise CrosswalkValidationError(
                "HUD county/CBSA ZIP coverage differs outside a governed "
                f"non-CBSA Island Area (ZIP {zip_code}, states={sorted(state_codes)})"
            )
        template = sorted(
            memberships,
            key=lambda row: (
                not bool(row.get("is_operational_default")),
                str(row.get("county_fips", "")),
            ),
        )[0]
        output.append(
            {
                "zip_code": zip_code,
                "cbsa_code": "99999",
                "cbsa_name": "Not in a CBSA",
                "cbsa_type": "Non-CBSA",
                "res_ratio": 1.0,
                "bus_ratio": 1.0,
                "oth_ratio": 1.0,
                "tot_ratio": 1.0,
                "allocation_ratio": 1.0,
                "allocation_ratio_basis": "omb_non_cbsa_island_area",
                "resolution_rank": 1,
                "is_operational_default": True,
                "resolution_method": "official_omb_non_cbsa_island_area",
                "ambiguity_flag": False,
                "cbsa_count": 1,
                "tie_break_applied": False,
                "crosswalk_version": template["crosswalk_version"],
                "source_name": "OMB CBSA delineation (derived non-CBSA)",
                "source_url": (
                    "https://www.census.gov/geographies/reference-files/"
                    "time-series/demo/metro-micro/delineation-files.html"
                ),
                "source_year": template["source_year"],
                "source_quarter": template["source_quarter"],
                "retrieval_date": template["retrieval_date"],
            }
        )
        completed.append(zip_code)
    return output, tuple(completed)


def compose_hud_zip_geography(
    county_rows: Sequence[Mapping[str, object]],
    cbsa_rows: Sequence[Mapping[str, object]],
    *,
    florida_zone_rows: Sequence[Mapping[str, str]],
    source_file: str,
    zcta_reference: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Compose exact HUD county/CBSA defaults into the request-time schema.

    Every ZIP/county membership is retained.  CBSA identity comes from HUD's
    independent type-3 crosswalk, not from an inferred county join.
    """
    counties = pd.DataFrame(county_rows)
    cbsas = pd.DataFrame(cbsa_rows)
    if counties.empty or cbsas.empty:
        raise CrosswalkValidationError("county and CBSA HUD rows are both required")
    county_zips = set(counties["zip_code"].astype(str))
    cbsa_zips = set(cbsas["zip_code"].astype(str))
    if county_zips != cbsa_zips:
        county_only = sorted(county_zips - cbsa_zips)[:5]
        cbsa_only = sorted(cbsa_zips - county_zips)[:5]
        raise CrosswalkValidationError(
            "HUD county/CBSA ZIP coverage differs; refusing a partial composition "
            f"(county_only={county_only}, cbsa_only={cbsa_only})"
        )
    defaults = cbsas.loc[cbsas["is_operational_default"].map(_boolean_value)].copy()
    if defaults["zip_code"].duplicated().any() or len(defaults) != len(cbsa_zips):
        raise CrosswalkValidationError("HUD CBSA rows need exactly one default per ZIP")
    defaults = defaults[
        ["zip_code", "cbsa_code", "cbsa_name", "cbsa_type"]
    ]
    output = counties.merge(defaults, on="zip_code", how="left", validate="many_to_one")

    zones = pd.DataFrame(florida_zone_rows, dtype="string")
    required_zones = {"county_fips", "pricing_zone_id", "pricing_zone"}
    if required_zones.difference(zones.columns):
        raise CrosswalkValidationError("Florida zone rows are missing required fields")
    zones["county_fips"] = zones["county_fips"].str.zfill(5)
    output = output.merge(
        zones[["county_fips", "pricing_zone_id", "pricing_zone"]],
        on="county_fips",
        how="left",
        validate="many_to_one",
    )
    if zcta_reference is not None and not zcta_reference.empty:
        coordinate_rows = (
            zcta_reference[["zip_code", "latitude", "longitude"]]
            .drop_duplicates("zip_code")
            .copy()
        )
        coordinate_rows["zip_code"] = coordinate_rows["zip_code"].astype(str).str.zfill(5)
        output = output.merge(
            coordinate_rows, on="zip_code", how="left", validate="many_to_one"
        )
        output["coordinate_precision"] = output["latitude"].notna().map(
            {True: "zip_centroid", False: ""}
        )
    else:
        output["latitude"] = pd.NA
        output["longitude"] = pd.NA
        output["coordinate_precision"] = ""

    output["state"] = output["state_code"]
    output["county"] = output["county_name"].str.removesuffix(" County")
    output["city_or_place"] = output["usps_preferred_city"]
    output["is_multi_county_zip"] = output["ambiguity_flag"]
    primary_county = (
        output.loc[output["is_operational_default"].map(_boolean_value)]
        .set_index("zip_code")["county"]
    )
    output["primary_county"] = output["zip_code"].map(primary_county)
    output["zone_id"] = output["pricing_zone_id"]
    output["zone_name"] = output["pricing_zone"]
    output["geography_kind"] = "hud_usps_exact_zip"
    output["geo_validation_status"] = "administratively_validated_hud_usps"
    output["source_vintage"] = output["crosswalk_version"]
    output["source_file"] = source_file
    output["retrieval_date"] = output["retrieval_date"]
    output["validation_notes"] = (
        "Exact HUD-USPS quarterly ZIP address crosswalk. County and CBSA "
        "operational defaults use residential-address ratio, then total-address "
        "ratio only when residential ratios are all zero."
    )
    for column in RUNTIME_OUTPUT_COLUMNS:
        if column not in output.columns:
            output[column] = ""
    return output[list(RUNTIME_OUTPUT_COLUMNS)].sort_values(
        ["zip_code", "resolution_rank"], kind="stable"
    ).reset_index(drop=True)


def write_cbsa_crosswalk_csv(
    path: Path, rows: Sequence[Mapping[str, object]]
) -> None:
    """Write normalized HUD ZIP-to-CBSA rows with stable ordering."""
    _write_rows(path, rows, CBSA_OUTPUT_COLUMNS)


def write_county_quarantine_csv(
    path: Path, rows: Sequence[Mapping[str, object]]
) -> None:
    """Write HUD state-equivalent anomalies without inventing a county."""
    _write_rows(path, rows, COUNTY_QUARANTINE_COLUMNS, allow_empty=True)


def write_crosswalk_csv(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    """Atomically write validated normalized rows with stable column ordering."""
    _write_rows(path, rows, OUTPUT_COLUMNS)


def _write_rows(
    path: Path,
    rows: Sequence[Mapping[str, object]],
    columns: Sequence[str],
    *,
    allow_empty: bool = False,
) -> None:
    if not rows and not allow_empty:
        raise CrosswalkValidationError("refusing to publish an empty crosswalk")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        for source_row in rows:
            row = {column: source_row[column] for column in columns}
            for column in (
                "is_operational_default",
                "ambiguity_flag",
                "tie_break_applied",
            ):
                if column in row:
                    row[column] = str(bool(row[column])).lower()
            writer.writerow(row)
    temporary.replace(path)


def artifact_sha256(content_or_path: bytes | Path) -> str:
    """Return a SHA-256 digest for raw bytes or a filesystem artifact."""
    content = (
        content_or_path.read_bytes()
        if isinstance(content_or_path, Path)
        else content_or_path
    )
    return hashlib.sha256(content).hexdigest()


def build_acquired_manifest(
    *,
    rows: Sequence[Mapping[str, object]],
    year: int,
    quarter: int,
    retrieval_date: str,
    output_path: Path,
    output_sha256: str,
    raw_hud_path: Path,
    raw_hud_sha256: str,
    hud_input_path: Path | None,
    county_source_path: Path | None,
    county_source_sha256: str,
) -> dict[str, object]:
    """Build the machine-auditable manifest for a successfully published file."""
    zip_codes = {str(row["zip_code"]) for row in rows}
    ambiguous_zips = {
        str(row["zip_code"]) for row in rows if bool(row["ambiguity_flag"])
    }
    fallback_zips = {
        str(row["zip_code"])
        for row in rows
        if row["allocation_ratio_basis"] == "total_address_ratio_fallback"
    }
    tie_zips = {
        str(row["zip_code"]) for row in rows if bool(row["tie_break_applied"])
    }
    county_source = county_gazetteer_source(year, quarter)
    return {
        "schema_version": "hud-usps-zip-county-acquisition-manifest.v1",
        "dataset_id": "hud_usps_zip_county_crosswalk",
        "status": "acquired_validated",
        "crosswalk_version": crosswalk_version(year, quarter),
        "source_year": year,
        "source_quarter": f"Q{quarter}",
        "retrieval_date": retrieval_date,
        "hud_source": {
            "name": SOURCE_NAME,
            "request_url": hud_snapshot_url(year, quarter),
            "documentation_url": HUD_USPS_DOCUMENTATION_URL,
            "api_documentation_url": HUD_USPS_API_DOCUMENTATION_URL,
            "query_parameters": {
                "type": 2,
                "query": "All",
                "year": year,
                "quarter": quarter,
            },
            "authentication": "Bearer token supplied from environment; not persisted",
            "acquisition_method": (
                "local_official_api_response_file"
                if hud_input_path is not None
                else "authenticated_hud_api_request"
            ),
            "local_input_path": str(hud_input_path) if hud_input_path else None,
            "source_identity_validation": (
                "documented envelope/schema and pinned vintage validated; local "
                "file provenance remains operator-supplied"
                if hud_input_path is not None
                else "response obtained directly from authenticated HUD API URL"
            ),
            "raw_path": str(raw_hud_path),
            "raw_sha256": raw_hud_sha256,
        },
        "county_identity_source": {
            "name": county_source.name,
            "url": county_source.url,
            "documentation_url": county_source.documentation_url,
            "census_geography_vintage": county_source.census_geography_vintage,
            "local_input_path": str(county_source_path) if county_source_path else None,
            "sha256": county_source_sha256,
        },
        "artifact": {
            "path": str(output_path),
            "sha256": output_sha256,
            "columns": list(OUTPUT_COLUMNS),
            "row_count": len(rows),
            "unique_zip_count": len(zip_codes),
            "ambiguous_zip_count": len(ambiguous_zips),
            "total_ratio_fallback_zip_count": len(fallback_zips),
            "deterministic_tie_break_zip_count": len(tie_zips),
        },
        "selection_policy": {
            "primary": "highest RES_RATIO",
            "fallback": "highest TOT_RATIO when every RES_RATIO for a ZIP is zero",
            "tie_break": "ascending five-digit county FIPS",
            "source_ratios_renormalized": False,
            "all_zip_county_memberships_retained": True,
        },
        "production_pricing_integration": False,
    }


def write_manifest(path: Path, manifest: Mapping[str, object]) -> None:
    """Atomically write a deterministic JSON manifest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(
        json.dumps(dict(manifest), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _extract_result_rows(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, Mapping):
        raise CrosswalkValidationError("HUD-USPS payload root must be an object")
    data = payload.get("data", payload)
    if isinstance(data, Mapping):
        envelopes: Iterable[Any] = (data,)
    elif isinstance(data, list):
        envelopes = data
    else:
        raise CrosswalkValidationError("HUD-USPS payload data must be an object or list")

    output: list[dict[str, Any]] = []
    for item in envelopes:
        if not isinstance(item, Mapping):
            raise CrosswalkValidationError("HUD-USPS data entries must be objects")
        results = item.get("results")
        if results is None:
            output.append(dict(item))
            continue
        if not isinstance(results, list):
            raise CrosswalkValidationError("HUD-USPS results must be a list")
        envelope = _casefold_mapping(item)
        for result in results:
            if not isinstance(result, Mapping):
                raise CrosswalkValidationError("HUD-USPS result entries must be objects")
            row = dict(result)
            row["_envelope_year"] = _first_present(envelope, "year")
            row["_envelope_quarter"] = _first_present(envelope, "quarter")
            row["_envelope_input"] = _first_present(
                envelope, "input", "query", default=""
            )
            row["_envelope_crosswalk_type"] = _first_present(
                envelope, "crosswalk_type", default=""
            )
            output.append(row)
    return output


def _casefold_mapping(row: Mapping[str, Any]) -> dict[str, Any]:
    return {str(key).strip().lower(): value for key, value in row.items()}


def _first_present(
    row: Mapping[str, Any], *names: str, default: Any = None
) -> Any:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip() != "":
            return value
    return default


def _validate_envelope(
    row: Mapping[str, Any],
    *,
    year: int,
    quarter: int,
    expected_crosswalk_type: str,
) -> None:
    source_year = _first_present(row, "_envelope_year", "year")
    source_quarter = _first_present(row, "_envelope_quarter", "quarter")
    source_query = _first_present(row, "_envelope_input", "input", "query")
    source_crosswalk_type = str(
        _first_present(
            row, "_envelope_crosswalk_type", "crosswalk_type", default=""
        )
    ).strip().lower().replace("_", "-")
    if source_year is None or source_quarter is None:
        raise CrosswalkValidationError(
            "HUD response must carry year and quarter source metadata"
        )
    if int(str(source_year)) != year:
        raise CrosswalkValidationError(
            f"HUD response year {source_year!r} does not match requested {year}"
        )
    if _quarter_number(source_quarter) != quarter:
        raise CrosswalkValidationError(
            f"HUD response quarter {source_quarter!r} does not match requested Q{quarter}"
        )
    if str(source_query).strip().lower() != "all":
        raise CrosswalkValidationError(
            "full reference publication requires the documented query=All payload"
        )
    if source_crosswalk_type != expected_crosswalk_type:
        raise CrosswalkValidationError(
            f"HUD response crosswalk_type must be {expected_crosswalk_type}"
        )


def _boolean_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _code(value: Any, *, width: int, label: str) -> str:
    if value is None:
        raise CrosswalkValidationError(f"HUD-USPS row is missing {label}")
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    text = text.zfill(width)
    if len(text) != width or not text.isdigit():
        raise CrosswalkValidationError(f"invalid {label}: {value!r}")
    return text


def _ratio(value: Any, label: str) -> float:
    if value is None:
        raise CrosswalkValidationError(f"HUD-USPS row is missing {label}")
    try:
        ratio = float(value)
    except (TypeError, ValueError) as exc:
        raise CrosswalkValidationError(f"invalid {label}: {value!r}") from exc
    if not 0.0 <= ratio <= 1.0:
        raise CrosswalkValidationError(f"{label} must be between 0 and 1: {ratio}")
    return ratio


def _quarter_number(value: Any) -> int:
    text = str(value).strip().upper()
    if text.startswith("Q"):
        text = text[1:]
    try:
        quarter = int(text)
    except ValueError as exc:
        raise CrosswalkValidationError(f"invalid source quarter: {value!r}") from exc
    if quarter not in {1, 2, 3, 4}:
        raise CrosswalkValidationError(f"invalid source quarter: {value!r}")
    return quarter


def _validate_year_quarter(year: int, quarter: int) -> None:
    if year < 2010:
        raise CrosswalkValidationError("HUD-USPS crosswalks are unavailable before 2010")
    if quarter not in {1, 2, 3, 4}:
        raise CrosswalkValidationError("quarter must be one of 1, 2, 3, or 4")

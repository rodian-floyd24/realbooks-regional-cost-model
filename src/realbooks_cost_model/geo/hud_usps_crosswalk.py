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


HUD_USPS_API_URL = "https://www.huduser.gov/hudapi/public/usps"
HUD_USPS_DOCUMENTATION_URL = (
    "https://www.huduser.gov/portal/datasets/usps_crosswalk.html"
)
HUD_USPS_API_DOCUMENTATION_URL = (
    "https://www.huduser.gov/portal/dataset/uspszip-api.html"
)
CENSUS_2020_COUNTY_GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2020_Gazetteer/2020_Gaz_counties_national.zip"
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
    "https://www.census.gov/geographies/reference-files/2020/"
    "geo/gazetter-file.html"
)
AGREED_HUD_YEAR = 2022
AGREED_HUD_QUARTER = 4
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
    name="U.S. Census Bureau 2020 National Counties Gazetteer",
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


def hud_snapshot_url(year: int, quarter: int) -> str:
    """Return the credential-free request URL (the token belongs in a header)."""
    _validate_year_quarter(year, quarter)
    query = urllib.parse.urlencode(
        {"type": 2, "query": "All", "year": year, "quarter": quarter}
    )
    return f"{HUD_USPS_API_URL}?{query}"


def fetch_hud_snapshot(
    token: str,
    *,
    year: int,
    quarter: int,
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
        hud_snapshot_url(year, quarter),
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
) -> dict[str, CountyIdentity]:
    """Parse the zipped or plain-text Census national counties Gazetteer.

    The Gazetteer supplies all three governed identity fields: ``GEOID``,
    ``NAME``, and the two-letter ``USPS`` state code.
    """
    raw = _read_gazetteer_text(content)
    reader = csv.DictReader(io.StringIO(raw), delimiter="\t")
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
        county_fips = row.get("GEOID", "")
        county_name = row.get("NAME", "")
        state_code = row.get("USPS", "")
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
        )
    if not lookup:
        raise CrosswalkValidationError("Census county Gazetteer contains no rows")
    return lookup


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
        county_fips = _code(
            _first_present(row, "county", "county_fips", "geoid"),
            width=5,
            label="county FIPS",
        )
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
        ratio_fields = {
            "res_ratio": ("res_ratio",),
            "bus_ratio": ("bus_ratio",),
            "oth_ratio": ("oth_ratio",),
            # HUD's API documentation says ``tot_ratio`` while the downloadable
            # file documentation labels the same field ``TOTAL_RATIO``.
            "tot_ratio": ("tot_ratio", "total_ratio"),
        }
        ratios = {
            output_name: _ratio(
                _first_present(row, *source_names), output_name
            )
            for output_name, source_names in ratio_fields.items()
        }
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
                "county_name_source": county_source.name,
                "county_name_source_url": county_source.url,
                "usps_preferred_city": str(
                    _first_present(
                        row, "usps_zip_pref_city", "city", default=""
                    )
                ).strip(),
                "usps_preferred_state": str(
                    _first_present(
                        row, "usps_zip_pref_state", "state", default=""
                    )
                ).strip().upper(),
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


def write_crosswalk_csv(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    """Atomically write validated normalized rows with stable column ordering."""
    if not rows:
        raise CrosswalkValidationError("refusing to publish an empty crosswalk")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, extrasaction="raise")
        writer.writeheader()
        for source_row in rows:
            row = {column: source_row[column] for column in OUTPUT_COLUMNS}
            for column in (
                "is_operational_default",
                "ambiguity_flag",
                "tie_break_applied",
            ):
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

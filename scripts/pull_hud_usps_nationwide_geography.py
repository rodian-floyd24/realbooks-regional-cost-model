#!/usr/bin/env python3
"""Acquire current HUD ZIP→county and ZIP→CBSA files and activate them.

HUD requires a registered bearer token.  The token is read only from
``HUD_USER_ACCESS_TOKEN`` and is never persisted.  Previously downloaded
official API JSON responses can be supplied for a credential-free replay.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import pandas as pd


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.hud_usps_crosswalk import (
    AGREED_HUD_QUARTER,
    AGREED_HUD_YEAR,
    HUD_TOKEN_ENV_VAR,
    CrosswalkValidationError,
    artifact_sha256,
    complete_omb_non_cbsa_island_area_rows,
    compose_hud_zip_geography,
    county_gazetteer_source,
    fetch_2020_county_code_supplement,
    fetch_county_gazetteer,
    fetch_hud_snapshot,
    merge_county_identity_lookups,
    normalize_hud_zip_cbsa_payload,
    normalize_hud_zip_county_payload,
    parse_cbsa_identities,
    parse_county_gazetteer,
    parse_hud_payload,
    write_cbsa_crosswalk_csv,
    write_county_quarantine_csv,
    write_crosswalk_csv,
)
from realbooks_cost_model.geo.nationwide_geography import (
    OMB_2023_CBSA_DELINEATION_URL,
    VERSION as ZCTA_FALLBACK_VERSION,
    sha256,
    write_crosswalk as write_runtime_crosswalk,
    write_manifest,
)


COUNTY_OUTPUT = REPO_ROOT / "data/reference/hud_usps_zip_county_crosswalk.csv"
COUNTY_QUARANTINE_OUTPUT = (
    REPO_ROOT / "data/reference/hud_usps_zip_county_quarantine.csv"
)
CBSA_OUTPUT = REPO_ROOT / "data/reference/hud_usps_zip_cbsa_crosswalk.csv"
RUNTIME_OUTPUT = REPO_ROOT / "data/reference/hud_usps_zip_geography_crosswalk.csv.gz"
MANIFEST_OUTPUT = REPO_ROOT / "data/reference/hud_usps_zip_geography_crosswalk.manifest.json"
FLORIDA_ZONES = REPO_ROOT / "data/reference/florida_county_pricing_zones.v2.csv"
ZCTA_FALLBACK = (
    REPO_ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.csv.gz"
)
RAW_DIRECTORY = REPO_ROOT / "data/raw/hud_usps"
USER_AGENT = (
    "realbooks-regional-cost-model/0.1 "
    "(research prototype; quarterly geography reference acquisition)"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Acquire and activate matched HUD-USPS ZIP/county and ZIP/CBSA "
            "crosswalks after full validation."
        )
    )
    parser.add_argument("--year", type=int, default=AGREED_HUD_YEAR)
    parser.add_argument("--quarter", type=int, choices=(1, 2, 3, 4), default=AGREED_HUD_QUARTER)
    parser.add_argument("--hud-county-json", type=Path)
    parser.add_argument("--hud-cbsa-json", type=Path)
    parser.add_argument("--county-gazetteer", type=Path)
    parser.add_argument("--county-code-supplement", type=Path)
    parser.add_argument("--cbsa-delineation", type=Path)
    parser.add_argument("--florida-zones", type=Path, default=FLORIDA_ZONES)
    parser.add_argument("--zcta-reference", type=Path, default=ZCTA_FALLBACK)
    parser.add_argument("--county-output", type=Path, default=COUNTY_OUTPUT)
    parser.add_argument(
        "--county-quarantine-output", type=Path, default=COUNTY_QUARANTINE_OUTPUT
    )
    parser.add_argument("--cbsa-output", type=Path, default=CBSA_OUTPUT)
    parser.add_argument("--runtime-output", type=Path, default=RUNTIME_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_OUTPUT)
    parser.add_argument("--retrieval-date")
    parser.add_argument("--force", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    retrieval_date = args.retrieval_date or datetime.now(timezone.utc).date().isoformat()
    county_json = _hud_content(args, crosswalk_type="county")
    cbsa_json = _hud_content(args, crosswalk_type="cbsa")
    if county_json is None or cbsa_json is None:
        print(
            "warning: HUD activation remains blocked. Supply HUD_USER_ACCESS_TOKEN "
            "or both --hud-county-json and --hud-cbsa-json.",
            file=sys.stderr,
        )
        return 2
    county_gazetteer = _county_gazetteer(args)
    county_code_supplement = _county_code_supplement(args)
    cbsa_delineation = _local_or_download(
        args.cbsa_delineation,
        url=OMB_2023_CBSA_DELINEATION_URL,
        label="OMB July 2023 CBSA delineation",
    )
    if (
        county_gazetteer is None
        or county_code_supplement is None
        or cbsa_delineation is None
    ):
        return 2

    try:
        county_source = county_gazetteer_source(args.year, args.quarter)
        current_county_lookup = parse_county_gazetteer(
            county_gazetteer,
            expected_census_geography_vintage=(
                "2020" if args.year >= 2023 else "2010"
            ),
            source_name=county_source.name,
            source_url=county_source.url,
        )
        supplemental_county_lookup = parse_county_gazetteer(
            county_code_supplement,
            expected_census_geography_vintage="2020",
            source_name="U.S. Census Bureau 2020 National County Codes",
            source_url=(
                "https://www2.census.gov/geo/docs/reference/codes2020/"
                "national_county2020.txt"
            ),
        )
        county_lookup = merge_county_identity_lookups(
            current_county_lookup, supplemental_county_lookup
        )
        cbsa_lookup = parse_cbsa_identities(cbsa_delineation)
        county_quarantine: list[dict[str, object]] = []
        county_rows = normalize_hud_zip_county_payload(
            parse_hud_payload(county_json),
            county_lookup,
            year=args.year,
            quarter=args.quarter,
            retrieval_date=retrieval_date,
            quarantined_rows=county_quarantine,
        )
        cbsa_rows = normalize_hud_zip_cbsa_payload(
            parse_hud_payload(cbsa_json),
            cbsa_lookup,
            year=args.year,
            quarter=args.quarter,
            retrieval_date=retrieval_date,
        )
        quarantined_zip_codes = {
            str(row["zip_code"]) for row in county_quarantine
        }
        runtime_cbsa_rows = [
            row
            for row in cbsa_rows
            if str(row["zip_code"]) not in quarantined_zip_codes
        ]
        runtime_cbsa_rows, derived_non_cbsa_zip_codes = (
            complete_omb_non_cbsa_island_area_rows(
                county_rows, runtime_cbsa_rows
            )
        )
        with args.florida_zones.open(newline="", encoding="utf-8-sig") as handle:
            zone_rows = list(csv.DictReader(handle))
        zone_fips = {
            str(row.get("county_fips", "")).strip().zfill(5)
            for row in zone_rows
            if str(row.get("state_code", "")).strip().upper() == "FL"
        }
        if len(zone_rows) != 67 or len(zone_fips) != 67:
            raise CrosswalkValidationError(
                "Florida zone input must contain exactly 67 unique Florida counties"
            )
        zcta_reference = (
            pd.read_csv(args.zcta_reference, dtype="string", low_memory=False)
            if args.zcta_reference.is_file()
            else None
        )
        runtime = compose_hud_zip_geography(
            county_rows,
            runtime_cbsa_rows,
            florida_zone_rows=zone_rows,
            source_file=_display_path(args.runtime_output),
            zcta_reference=zcta_reference,
        )
        hud_florida_fips = set(
            runtime.loc[runtime["state_code"].eq("FL"), "county_fips"].astype(str)
        )
        if hud_florida_fips != zone_fips:
            raise CrosswalkValidationError(
                "HUD Florida county coverage does not exactly match the 67-county zone table"
            )
    except (OSError, ValueError, CrosswalkValidationError) as exc:
        print(f"warning: validation failed; nothing was activated: {exc}", file=sys.stderr)
        return 2

    targets = (
        args.county_output,
        args.county_quarantine_output,
        args.cbsa_output,
        args.runtime_output,
    )
    if any(path.exists() for path in targets) and not args.force:
        print(
            "warning: one or more HUD outputs already exist; pass --force after review",
            file=sys.stderr,
        )
        return 2

    _atomic_write_bytes(
        RAW_DIRECTORY / f"hud_usps_zip_county_{args.year}Q{args.quarter}.json",
        county_json,
    )
    _atomic_write_bytes(
        RAW_DIRECTORY / f"hud_usps_zip_cbsa_{args.year}Q{args.quarter}.json",
        cbsa_json,
    )
    _atomic_write_bytes(
        RAW_DIRECTORY / f"county_identity_{args.year}Q{args.quarter}.zip",
        county_gazetteer,
    )
    _atomic_write_bytes(
        RAW_DIRECTORY / "national_county_codes_2020.txt",
        county_code_supplement,
    )
    _atomic_write_bytes(
        RAW_DIRECTORY / "omb_cbsa_delineation_july_2023.xlsx",
        cbsa_delineation,
    )
    write_crosswalk_csv(args.county_output, county_rows)
    write_county_quarantine_csv(
        args.county_quarantine_output, county_quarantine
    )
    write_cbsa_crosswalk_csv(args.cbsa_output, cbsa_rows)
    write_runtime_crosswalk(args.runtime_output, runtime)

    default_rows = runtime.loc[runtime["is_operational_default"].astype(bool)]
    manifest = {
        "schema_version": "hud-usps-nationwide-geography-manifest.v1",
        "dataset_id": "hud_usps_zip_geography_crosswalk",
        "status": "acquired_validated_active",
        "source_year": args.year,
        "source_quarter": f"Q{args.quarter}",
        "crosswalk_version": f"HUD-USPS-{args.year}Q{args.quarter}",
        "retrieval_date": retrieval_date,
        "authentication": "Bearer token used in request header only; not persisted",
        "artifact": {
            "path": _display_path(args.runtime_output),
            "sha256": sha256(args.runtime_output),
            "row_count": int(len(runtime)),
            "unique_zip_count": int(runtime["zip_code"].nunique()),
            "ambiguous_zip_count": int(default_rows["ambiguity_flag"].astype(bool).sum()),
            "state_code_count": int(runtime["state_code"].nunique()),
            "florida_county_count": int(
                runtime.loc[runtime["state_code"].eq("FL"), "county_fips"].nunique()
            ),
            "florida_zone_count": int(
                runtime.loc[runtime["state_code"].eq("FL"), "pricing_zone_id"].nunique()
            ),
            "quarantined_non_county_zip_count": len(county_quarantine),
            "derived_omb_non_cbsa_zip_count": len(derived_non_cbsa_zip_codes),
        },
        "normalized_sources": {
            "zip_county": {
                "path": _display_path(args.county_output),
                "sha256": artifact_sha256(args.county_output),
                "row_count": len(county_rows),
            },
            "zip_cbsa": {
                "path": _display_path(args.cbsa_output),
                "sha256": artifact_sha256(args.cbsa_output),
                "row_count": len(cbsa_rows),
            },
            "zip_county_quarantine": {
                "path": _display_path(args.county_quarantine_output),
                "sha256": artifact_sha256(args.county_quarantine_output),
                "row_count": len(county_quarantine),
                "zip_codes": sorted(
                    str(row["zip_code"]) for row in county_quarantine
                ),
            },
        },
        "raw_source_sha256": {
            "hud_zip_county_json": artifact_sha256(county_json),
            "hud_zip_cbsa_json": artifact_sha256(cbsa_json),
            "census_county_identity": artifact_sha256(county_gazetteer),
            "census_2020_county_code_supplement": artifact_sha256(
                county_code_supplement
            ),
            "omb_cbsa_delineation": artifact_sha256(cbsa_delineation),
        },
        "selection_policy": {
            "primary": "highest RES_RATIO",
            "fallback": "highest TOT_RATIO only when every RES_RATIO is zero",
            "tie_break": "ascending county FIPS or CBSA code",
            "all_county_memberships_retained": True,
            "county_and_cbsa_runtime_rows_must_have_identical_zip_coverage": True,
            "non_county_geoids_are_quarantined_not_fabricated": True,
            "island_area_cbsa_omissions_use_explicit_omb_non_cbsa_rows": True,
        },
        "derived_omb_non_cbsa_zip_codes": list(derived_non_cbsa_zip_codes),
        "coordinate_enrichment": (
            f"Census ZCTA centroids from {ZCTA_FALLBACK_VERSION}; nullable and approximate"
            if zcta_reference is not None
            else "not supplied"
        ),
        "florida_zone_policy": (
            "County mapping applied and stakeholder approved; local multipliers "
            "remain 1.00 pending scope-aligned outcome validation."
        ),
    }
    write_manifest(args.manifest, manifest)
    print(
        f"activated {len(runtime)} HUD ZIP/county memberships for "
        f"{runtime['zip_code'].nunique()} ZIPs at {_display_path(args.runtime_output)}"
    )
    print(f"manifest: {_display_path(args.manifest)}")
    return 0


def _hud_content(args: argparse.Namespace, *, crosswalk_type: str) -> bytes | None:
    path = args.hud_county_json if crosswalk_type == "county" else args.hud_cbsa_json
    if path is not None:
        try:
            return path.read_bytes()
        except OSError as exc:
            print(f"warning: unable to read {path}: {exc}", file=sys.stderr)
            return None
    result = fetch_hud_snapshot(
        os.environ.get(HUD_TOKEN_ENV_VAR, ""),
        year=args.year,
        quarter=args.quarter,
        crosswalk_type=crosswalk_type,
    )
    if result.content is None:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return result.content


def _county_gazetteer(args: argparse.Namespace) -> bytes | None:
    if args.county_gazetteer is not None:
        try:
            return args.county_gazetteer.read_bytes()
        except OSError as exc:
            print(f"warning: unable to read {args.county_gazetteer}: {exc}", file=sys.stderr)
            return None
    result = fetch_county_gazetteer(year=args.year, quarter=args.quarter)
    if result.content is None:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return result.content


def _county_code_supplement(args: argparse.Namespace) -> bytes | None:
    if args.county_code_supplement is not None:
        try:
            return args.county_code_supplement.read_bytes()
        except OSError as exc:
            print(
                f"warning: unable to read {args.county_code_supplement}: {exc}",
                file=sys.stderr,
            )
            return None
    result = fetch_2020_county_code_supplement()
    if result.content is None:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return result.content


def _local_or_download(path: Path | None, *, url: str, label: str) -> bytes | None:
    if path is not None:
        try:
            return path.read_bytes()
        except OSError as exc:
            print(f"warning: unable to read {path}: {exc}", file=sys.stderr)
            return None
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"}, method="GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            return response.read()
    except urllib.error.HTTPError as exc:
        print(f"warning: {label} returned HTTP {exc.code}", file=sys.stderr)
    except urllib.error.URLError as exc:
        print(f"warning: {label} network error ({exc.reason})", file=sys.stderr)
    except (TimeoutError, OSError) as exc:
        print(f"warning: {label} connection error ({exc})", file=sys.stderr)
    return None


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT))
    except ValueError:
        return str(resolved)


if __name__ == "__main__":
    raise SystemExit(main())
    merge_county_identity_lookups,

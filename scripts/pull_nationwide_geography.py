#!/usr/bin/env python3
"""Acquire official Census/OMB files and publish a nationwide geo fallback.

The output is explicitly a Census ZCTA approximation.  It does not replace a
validated HUD-USPS ZIP address-ratio crosswalk and is never labeled as HUD.
"""

from __future__ import annotations

import argparse
import csv
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.nationwide_geography import (
    CBSA_DOCUMENTATION_URL,
    CENSUS_2020_COUNTY_GAZETTEER_URL,
    CENSUS_2025_CBSA_GAZETTEER_URL,
    CENSUS_2025_COUNTY_GAZETTEER_URL,
    CENSUS_2025_ZCTA_GAZETTEER_URL,
    CENSUS_ZCTA_COUNTY_RELATIONSHIP_URL,
    OMB_2023_CBSA_DELINEATION_URL,
    SOURCE_DOCUMENTATION_URL,
    NationwideGeographyValidationError,
    build_manifest,
    build_nationwide_zcta_crosswalk,
    sha256,
    write_crosswalk,
    write_manifest,
)


DEFAULT_OUTPUT = (
    REPO_ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.csv.gz"
)
DEFAULT_MANIFEST = (
    REPO_ROOT
    / "data/reference/nationwide_zcta_county_cbsa_crosswalk.v2020-2025.manifest.json"
)
DEFAULT_FLORIDA_ZONES = (
    REPO_ROOT / "data/reference/florida_county_pricing_zones.v2.csv"
)
RAW_DIRECTORY = REPO_ROOT / "data/raw/geography"
USER_AGENT = (
    "realbooks-regional-cost-model/0.1 "
    "(research prototype; public administrative geography acquisition)"
)

SOURCE_SPECS = {
    "zcta_county_relationship": (
        CENSUS_ZCTA_COUNTY_RELATIONSHIP_URL,
        "tab20_zcta520_county20_natl.txt",
    ),
    "county_gazetteer_2020": (
        CENSUS_2020_COUNTY_GAZETTEER_URL,
        "2020_Gaz_counties_national.zip",
    ),
    "county_gazetteer_2025": (
        CENSUS_2025_COUNTY_GAZETTEER_URL,
        "2025_Gaz_counties_national.zip",
    ),
    "zcta_gazetteer_2025": (
        CENSUS_2025_ZCTA_GAZETTEER_URL,
        "2025_Gaz_zcta_national.zip",
    ),
    "cbsa_gazetteer_2025": (
        CENSUS_2025_CBSA_GAZETTEER_URL,
        "2025_Gaz_cbsa_national.zip",
    ),
    "omb_cbsa_delineation_2023": (
        OMB_2023_CBSA_DELINEATION_URL,
        "list1_2023.xlsx",
    ),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Publish a validated nationwide Census ZCTA/county/CBSA fallback. "
            "This is not an exact USPS ZIP crosswalk."
        )
    )
    for key in SOURCE_SPECS:
        parser.add_argument(
            f"--{key.replace('_', '-')}",
            type=Path,
            help=f"Local official {key} file; otherwise download from the pinned URL.",
        )
    parser.add_argument("--florida-zones", type=Path, default=DEFAULT_FLORIDA_ZONES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--retrieval-date",
        help="UTC YYYY-MM-DD provenance date; defaults to the current UTC date.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing artifact when validated content differs.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    retrieval_date = args.retrieval_date or datetime.now(timezone.utc).date().isoformat()
    contents: dict[str, bytes] = {}
    for key, (url, filename) in SOURCE_SPECS.items():
        local_path = getattr(args, key)
        content = _local_or_download(local_path, url=url, label=key)
        if content is None:
            return 2
        contents[key] = content
        _atomic_write_bytes(RAW_DIRECTORY / filename, content)

    try:
        with args.florida_zones.open(newline="", encoding="utf-8-sig") as handle:
            florida_zone_rows = list(csv.DictReader(handle))
        frame = build_nationwide_zcta_crosswalk(
            zcta_county_content=contents["zcta_county_relationship"],
            county_2020_content=contents["county_gazetteer_2020"],
            county_2025_content=contents["county_gazetteer_2025"],
            zcta_2025_content=contents["zcta_gazetteer_2025"],
            cbsa_2025_content=contents["cbsa_gazetteer_2025"],
            cbsa_delineation_content=contents["omb_cbsa_delineation_2023"],
            florida_zone_rows=florida_zone_rows,
            retrieval_date=retrieval_date,
            source_file=_display_path(args.output),
        )
    except (OSError, ValueError, NationwideGeographyValidationError) as exc:
        print(f"warning: validation failed; nothing was published: {exc}", file=sys.stderr)
        return 2

    candidate = args.output.with_suffix(f"{args.output.suffix}.candidate")
    write_crosswalk(candidate, frame)
    if args.output.exists() and sha256(args.output) != sha256(candidate) and not args.force:
        candidate.unlink()
        print(
            f"warning: {args.output} differs; pass --force to replace it",
            file=sys.stderr,
        )
        return 2
    candidate.replace(args.output)

    source_hashes = {key: sha256(value) for key, value in contents.items()}
    manifest = build_manifest(
        frame,
        retrieval_date=retrieval_date,
        artifact_path=_display_path(args.output),
        artifact_sha256=sha256(args.output),
        source_hashes=source_hashes,
    )
    manifest["documentation"] = {
        "zcta_relationship": SOURCE_DOCUMENTATION_URL,
        "cbsa_delineation": CBSA_DOCUMENTATION_URL,
    }
    write_manifest(args.manifest, manifest)
    defaults = frame.loc[frame["is_operational_default"]]
    print(
        f"published {len(frame)} ZCTA/county memberships for "
        f"{frame['zip_code'].nunique()} ZCTAs to {_display_path(args.output)}"
    )
    print(
        f"operational defaults cover {defaults['state_code'].nunique()} "
        "state/territory codes; Florida zones cover "
        f"{frame.loc[frame['state_code'].eq('FL'), 'county_fips'].nunique()} counties"
    )
    print(f"manifest: {_display_path(args.manifest)}")
    return 0


def _local_or_download(path: Path | None, *, url: str, label: str) -> bytes | None:
    if path is not None:
        try:
            return path.read_bytes()
        except OSError as exc:
            print(f"warning: unable to read {path}: {exc}", file=sys.stderr)
            return None
    request = urllib.request.Request(
        url,
        headers={"Accept": "*/*", "User-Agent": USER_AGENT},
        method="GET",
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

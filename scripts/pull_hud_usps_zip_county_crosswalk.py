#!/usr/bin/env python3
"""Acquire a pinned HUD-USPS ZIP-to-county snapshot for offline resolution.

The full HUD API request is opt-in because HUD requires a registered token:

    HUD_USER_ACCESS_TOKEN=... python scripts/pull_hud_usps_zip_county_crosswalk.py \
        --year 2022 --quarter 4

An already downloaded official response can be processed without credentials:

    python scripts/pull_hud_usps_zip_county_crosswalk.py \
        --year 2022 --quarter 4 --hud-json /path/to/official-response.json

The script performs no pricing changes.  It validates and atomically publishes
the separate one-to-many reference plus a provenance/integrity manifest.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.hud_usps_crosswalk import (
    AGREED_HUD_QUARTER,
    AGREED_HUD_YEAR,
    HUD_TOKEN_ENV_VAR,
    artifact_sha256,
    build_acquired_manifest,
    county_gazetteer_source,
    fetch_county_gazetteer,
    fetch_hud_snapshot,
    normalize_hud_zip_county_payload,
    parse_county_gazetteer,
    parse_hud_payload,
    write_crosswalk_csv,
    write_manifest,
)


DEFAULT_OUTPUT = REPO_ROOT / "data/reference/hud_usps_zip_county_crosswalk.csv"
DEFAULT_MANIFEST = (
    REPO_ROOT / "data/reference/hud_usps_zip_county_crosswalk.manifest.json"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Acquire and normalize one pinned quarterly HUD-USPS ZIP-to-county "
            "crosswalk. HUD API credentials remain environment-only."
        )
    )
    parser.add_argument(
        "--year",
        type=int,
        default=AGREED_HUD_YEAR,
        help=f"HUD snapshot year (default: agreed {AGREED_HUD_YEAR} Q{AGREED_HUD_QUARTER}).",
    )
    parser.add_argument(
        "--quarter",
        type=int,
        choices=(1, 2, 3, 4),
        default=AGREED_HUD_QUARTER,
        help=f"HUD snapshot quarter (default: agreed {AGREED_HUD_YEAR} Q{AGREED_HUD_QUARTER}).",
    )
    parser.add_argument(
        "--hud-json",
        type=Path,
        help="Previously downloaded official HUD API JSON; skips the HUD request.",
    )
    parser.add_argument(
        "--county-gazetteer",
        type=Path,
        help="Local official Census county Gazetteer ZIP/TXT; skips its download.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--raw-output",
        type=Path,
        help="Raw HUD JSON destination; defaults under data/raw/hud_usps/.",
    )
    parser.add_argument(
        "--retrieval-date",
        help="UTC YYYY-MM-DD provenance date; defaults to the current UTC date.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing normalized output after full validation.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    retrieval_date = args.retrieval_date or datetime.now(timezone.utc).date().isoformat()
    raw_output = args.raw_output or (
        REPO_ROOT
        / "data/raw/hud_usps"
        / f"hud_usps_zip_county_{args.year}Q{args.quarter}.json"
    )

    if args.output.exists() and not args.force:
        print(
            f"warning: {args.output} already exists; pass --force to replace it",
            file=sys.stderr,
        )
        return 2

    hud_content = _load_hud_content(args)
    if hud_content is None:
        return 2
    county_content = _load_county_content(args)
    if county_content is None:
        return 2

    try:
        expected_county_source = county_gazetteer_source(
            args.year, args.quarter
        )
        county_lookup = parse_county_gazetteer(
            county_content,
            expected_census_geography_vintage=(
                expected_county_source.census_geography_vintage
            ),
        )
        payload = parse_hud_payload(hud_content)
        rows = normalize_hud_zip_county_payload(
            payload,
            county_lookup,
            year=args.year,
            quarter=args.quarter,
            retrieval_date=retrieval_date,
        )
    except (ValueError, OSError) as exc:
        print(f"warning: validation failed; no reference was published: {exc}", file=sys.stderr)
        return 2

    _atomic_write_bytes(raw_output, hud_content)
    write_crosswalk_csv(args.output, rows)
    manifest = build_acquired_manifest(
        rows=rows,
        year=args.year,
        quarter=args.quarter,
        retrieval_date=retrieval_date,
        output_path=_display_path(args.output),
        output_sha256=artifact_sha256(args.output),
        raw_hud_path=_display_path(raw_output),
        raw_hud_sha256=artifact_sha256(hud_content),
        hud_input_path=(
            _display_path(args.hud_json) if args.hud_json is not None else None
        ),
        county_source_path=(
            _display_path(args.county_gazetteer)
            if args.county_gazetteer is not None
            else None
        ),
        county_source_sha256=artifact_sha256(county_content),
    )
    write_manifest(args.manifest, manifest)
    unique_zips = len({str(row["zip_code"]) for row in rows})
    print(
        f"published {len(rows)} ZIP/county memberships for {unique_zips} ZIPs "
        f"to {_display_path(args.output)}"
    )
    print(f"manifest: {_display_path(args.manifest)}")
    return 0


def _load_hud_content(args: argparse.Namespace) -> bytes | None:
    if args.hud_json is not None:
        try:
            return args.hud_json.read_bytes()
        except OSError as exc:
            print(f"warning: unable to read {args.hud_json}: {exc}", file=sys.stderr)
            return None

    token = os.environ.get(HUD_TOKEN_ENV_VAR, "")
    result = fetch_hud_snapshot(token, year=args.year, quarter=args.quarter)
    if result.content is None:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
        print(
            "warning: register through HUD's documented API page; the adapter "
            "will not bypass authentication or create an account automatically",
            file=sys.stderr,
        )
    return result.content


def _load_county_content(args: argparse.Namespace) -> bytes | None:
    if args.county_gazetteer is not None:
        try:
            return args.county_gazetteer.read_bytes()
        except OSError as exc:
            print(
                f"warning: unable to read {args.county_gazetteer}: {exc}",
                file=sys.stderr,
            )
            return None

    result = fetch_county_gazetteer(year=args.year, quarter=args.quarter)
    if result.content is None:
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return result.content


def _atomic_write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _display_path(path: Path) -> Path:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT)
    except ValueError:
        return resolved


if __name__ == "__main__":
    raise SystemExit(main())

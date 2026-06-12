#!/usr/bin/env python3
"""CLI: enrich a Florida address/ZIP/point against the live provider stack.

This is the end-to-end exercise of the coded live API connections outside
the test suite (real network; responses cached to the gitignored cache).

Examples:
    python scripts/enrich_location.py --address "1660 Ringling Blvd, Sarasota, FL 34236"
    python scripts/enrich_location.py --lat 27.3364 --lon -82.5307
    python scripts/enrich_location.py --zip 34236 --json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.enrichment import enrich_location  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--address", help="Free-form one-line address")
    parser.add_argument("--zip", dest="zip_code", help="5-digit ZIP code")
    parser.add_argument("--lat", type=float, help="Latitude (WGS84)")
    parser.add_argument("--lon", type=float, help="Longitude (WGS84)")
    parser.add_argument("--json", action="store_true", help="Print the full result as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not (args.address or args.zip_code or (args.lat is not None and args.lon is not None)):
        print("error: provide --address, --zip, or --lat/--lon", file=sys.stderr)
        return 2

    result = enrich_location(
        address=args.address, zip_code=args.zip_code, lat=args.lat, lon=args.lon
    )

    if args.json:
        print(json.dumps(result.model_dump(), indent=2, default=str))
        return 0

    location = result.canonical_location
    print(f"enrichment_level: {result.enrichment_level}")
    print(f"providers_used:   {', '.join(result.providers_used) or 'none'}")
    print("canonical_location:")
    for field in ("normalized_address", "latitude", "longitude", "zip_code", "city",
                  "county", "state", "census_tract", "census_block_group", "cbsa",
                  "zcta", "match_quality"):
        value = getattr(location, field)
        if value not in (None, ""):
            print(f"  {field}: {value}")
    for label, block in (
        ("property_context", result.property_context),
        ("hazard_context", result.hazard_context),
        ("supplier_context", result.supplier_context),
    ):
        if block is not None:
            print(f"{label}:")
            for key, value in block.model_dump().items():
                if value not in (None, "", []) and key != "warnings":
                    print(f"  {key}: {value}")
    if result.market_context:
        print(f"market_context: {result.market_context}")
    if result.warnings:
        print("warnings:")
        for warning in result.warnings:
            print(f"  - {warning}")
    print(
        "\nNOTE: all enrichment output is location/property context — candidate "
        "features, not validated pricing zones and not cost observations."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

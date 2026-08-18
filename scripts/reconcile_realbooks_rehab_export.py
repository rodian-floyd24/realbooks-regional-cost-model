"""Validate a private canonical RealBooks rehab export and write dispositions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

DEFAULT_CROSSWALK = (
    REPOSITORY_ROOT
    / "data/crosswalks/realbooks_scope_to_rehab_property_crosswalk.v1.csv"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Authorized private separated JSON or flattened CSV export.",
    )
    parser.add_argument(
        "--crosswalk",
        type=Path,
        default=DEFAULT_CROSSWALK,
        help="Reviewed scope-to-production-UID crosswalk.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Private/local reconciliation JSON output.",
    )
    parser.add_argument(
        "--expected-input-sha256",
        help="Optional SHA-256 of the transport file itself.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.input.is_file():
        parser.error(
            "authorized private RealBooks rehab export is required but missing: "
            f"{args.input}"
        )
    if not args.crosswalk.is_file():
        parser.error(f"reviewed RealBooks production-UID crosswalk is missing: {args.crosswalk}")

    from realbooks_cost_model.integration.realbooks_rehab import (
        RealBooksRehabAdapter,
        load_rehab_export,
        load_scope_property_crosswalk,
    )

    transport_sha256 = sha256_file(args.input)
    if (
        args.expected_input_sha256 is not None
        and transport_sha256 != args.expected_input_sha256.lower()
    ):
        parser.error(
            "private export transport SHA-256 mismatch: "
            f"expected {args.expected_input_sha256.lower()}, got {transport_sha256}"
        )

    export = load_rehab_export(args.input)
    crosswalk = load_scope_property_crosswalk(args.crosswalk)
    result = RealBooksRehabAdapter(crosswalk).ingest(export)
    payload = {
        "input_transport_path": str(args.input),
        "input_transport_sha256": transport_sha256,
        "source_snapshot_sha256": export.source_file_sha256,
        "result": result.model_dump(mode="json"),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result.counts.model_dump(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

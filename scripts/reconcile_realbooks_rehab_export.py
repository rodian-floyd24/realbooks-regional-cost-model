"""Validate a private canonical RealBooks rehab export and write dispositions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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
DEFAULT_CATALOG = (
    REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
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
        help="Authorized private canonical separated-JSON export.",
    )
    parser.add_argument(
        "--crosswalk",
        type=Path,
        default=DEFAULT_CROSSWALK,
        help="Reviewed scope-to-production-UID crosswalk.",
    )
    parser.add_argument(
        "--reviewed-item-sidecar",
        type=Path,
        help=(
            "Optional governed reviewed-item sidecar. It is validated and overlaid "
            "in memory; the immutable source export is never rewritten."
        ),
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG,
        help="Active governed scope catalog used to validate a reviewed sidecar.",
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
    from realbooks_cost_model.integration.realbooks_rehab_export import (
        PrivateOutputError,
        validate_private_output_path,
    )
    from realbooks_cost_model.integration.realbooks_reviewed_sidecar import (
        ReviewedSidecarError,
        load_reviewed_item_sidecar,
        overlay_reviewed_item_sidecar,
    )

    try:
        output = validate_private_output_path(
            output=args.output,
            repository_root=REPOSITORY_ROOT,
        )
    except PrivateOutputError as exc:
        parser.error(str(exc))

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
    if args.reviewed_item_sidecar is not None:
        if not args.reviewed_item_sidecar.is_file():
            parser.error(
                "governed reviewed RealBooks item sidecar is missing: "
                f"{args.reviewed_item_sidecar}"
            )
        try:
            sidecar_rows = load_reviewed_item_sidecar(args.reviewed_item_sidecar)
            export = overlay_reviewed_item_sidecar(
                export=export,
                sidecar_rows=sidecar_rows,
                crosswalk=crosswalk,
                catalog_path=args.catalog,
            )
        except ReviewedSidecarError as exc:
            parser.error(str(exc))
    result = RealBooksRehabAdapter(crosswalk).ingest(export)
    payload = {
        "schema_version": "realbooks-rehab-reconciliation.v1",
        "cohort_name": export.cohort_name,
        "snapshot_as_of": export.snapshot_as_of.isoformat(),
        "input_transport_sha256": transport_sha256,
        "source_snapshot_sha256": export.source_snapshot_sha256,
        "result": result.model_dump(mode="json"),
    }
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(result.counts.model_dump(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

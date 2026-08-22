"""Compile a filled RealBooks item review queue into governed private artifacts."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.integration.realbooks_rehab import load_rehab_export  # noqa: E402
from realbooks_cost_model.integration.realbooks_reviewed_sidecar import (  # noqa: E402
    ReviewedSidecarError,
    compile_reviewed_mapping_artifacts,
    validate_review_output_path,
    write_reviewed_mapping_artifacts,
)
from realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates import (  # noqa: E402
    sha256_file,
)


SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Authorized canonical private RealBooks separated-JSON export.",
    )
    parser.add_argument(
        "--review-queue",
        type=Path,
        required=True,
        help="Existing item-scope review queue with any completed decisions filled in.",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv",
        help="Active governed Faster Freedom scope catalog.",
    )
    parser.add_argument(
        "--item-sidecar-output",
        type=Path,
        required=True,
        help="New private/processed reviewed item sidecar CSV.",
    )
    parser.add_argument(
        "--crosswalk-output",
        type=Path,
        required=True,
        help="New private/processed reviewed scope-to-production-UID CSV.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        required=True,
        help="New private/processed aggregate-only JSON summary.",
    )
    parser.add_argument(
        "--expected-input-sha256",
        help="Optional expected SHA-256 of the canonical export transport.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    repository_root: Path = REPOSITORY_ROOT,
) -> int:
    """Run the no-overwrite, fail-closed reviewed-sidecar build."""

    parser = build_parser()
    args = parser.parse_args(argv)
    root = repository_root.resolve()
    try:
        sidecar_output = validate_review_output_path(
            args.item_sidecar_output,
            repository_root=root,
            required_suffix=".csv",
        )
        crosswalk_output = validate_review_output_path(
            args.crosswalk_output,
            repository_root=root,
            required_suffix=".csv",
        )
        summary_output = validate_review_output_path(
            args.summary_output,
            repository_root=root,
            required_suffix=".json",
        )
        output_paths = {sidecar_output, crosswalk_output, summary_output}
        if len(output_paths) != 3:
            raise ReviewedSidecarError("reviewed mapping output paths must be distinct")
        source = args.input.resolve()
        review_queue = args.review_queue.resolve()
        if source in output_paths or review_queue in output_paths:
            raise ReviewedSidecarError("reviewed mapping outputs cannot overwrite inputs")
        if not source.is_file():
            raise ReviewedSidecarError("authorized canonical private export is missing")
        if not review_queue.is_file():
            raise ReviewedSidecarError("filled private review queue is missing")
        transport_sha256 = sha256_file(source)
        expected_hash = args.expected_input_sha256
        if expected_hash is not None:
            if not SHA256_RE.fullmatch(expected_hash):
                raise ReviewedSidecarError(
                    "--expected-input-sha256 must be exactly 64 hexadecimal characters"
                )
            if transport_sha256 != expected_hash.casefold():
                raise ReviewedSidecarError("canonical private export SHA-256 mismatch")
        export = load_rehab_export(source)
        artifacts = compile_reviewed_mapping_artifacts(
            export=export,
            review_queue_path=review_queue,
            catalog_path=args.catalog.resolve(),
        )
        write_reviewed_mapping_artifacts(
            artifacts,
            sidecar_output=sidecar_output,
            crosswalk_output=crosswalk_output,
            summary_output=summary_output,
        )
    except ReviewedSidecarError as exc:
        parser.error(str(exc))
    except (OSError, ValueError):
        parser.error(
            "private export, review queue, or tracked catalog failed validation; "
            "no row data was printed"
        )

    counts = artifacts.summary["review_decision_counts"]
    print(
        "Compiled reviewed RealBooks mapping artifacts: "
        f"items={artifacts.summary['source_item_count']}, "
        f"approved={counts['approve']}, rejected={counts['reject']}, "
        f"unmatched={counts['unmatched']}, pending={counts['pending_review']}; "
        "typical_cost=system_allowance, quantities_preserved=true."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

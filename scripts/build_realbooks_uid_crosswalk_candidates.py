"""Build private RealBooks UID candidates and an item-scope review queue.

The command writes row-level output only beneath ``data/private`` or
``data/processed``.  Standard output contains aggregate counts only.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.integration.realbooks_rehab import (  # noqa: E402
    load_rehab_export,
)
from realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates import (  # noqa: E402
    CandidateBuildError,
    build_candidate_artifacts,
    sha256_file,
    write_candidate_artifacts,
)


SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _private_output_path(
    value: Path,
    *,
    repository_root: Path,
    required_suffix: str,
) -> Path:
    """Resolve and constrain one output to ignored private/processed storage."""

    candidate = value if value.is_absolute() else repository_root / value
    resolved = candidate.resolve(strict=False)
    allowed_roots = (
        (repository_root / "data/private").resolve(strict=False),
        (repository_root / "data/processed").resolve(strict=False),
    )
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise CandidateBuildError(
            "row-level and review outputs must stay under data/private or "
            "data/processed"
        )
    if resolved.suffix.lower() != required_suffix:
        raise CandidateBuildError(f"output must use the {required_suffix} suffix")
    return resolved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Authorized canonical private RealBooks separated-JSON export.",
    )
    parser.add_argument(
        "--crosswalk-output",
        type=Path,
        required=True,
        help="Explicit private/processed CSV path for scope-to-UID candidates.",
    )
    parser.add_argument(
        "--item-review-output",
        type=Path,
        required=True,
        help="Explicit private/processed CSV path for the item review queue.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        required=True,
        help="Explicit private/processed JSON path for aggregate review counts.",
    )
    parser.add_argument(
        "--expected-input-sha256",
        help="Optional expected SHA-256 of the canonical transport file.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    repository_root: Path = REPOSITORY_ROOT,
    catalog_path: Path | None = None,
) -> int:
    """Run the fail-closed private candidate build."""

    parser = build_parser()
    args = parser.parse_args(argv)
    repository_root = repository_root.resolve()
    catalog = (
        catalog_path.resolve()
        if catalog_path is not None
        else repository_root / "data/reference/faster_freedom_scope_catalog.csv"
    )
    try:
        crosswalk_output = _private_output_path(
            args.crosswalk_output,
            repository_root=repository_root,
            required_suffix=".csv",
        )
        item_review_output = _private_output_path(
            args.item_review_output,
            repository_root=repository_root,
            required_suffix=".csv",
        )
        summary_output = _private_output_path(
            args.summary_output,
            repository_root=repository_root,
            required_suffix=".json",
        )
        output_paths = {crosswalk_output, item_review_output, summary_output}
        if len(output_paths) != 3:
            raise CandidateBuildError("candidate output paths must be distinct")
        source = args.input.resolve()
        if source in output_paths:
            raise CandidateBuildError(
                "candidate outputs must not overwrite the authorized private input"
            )
        if not source.is_file():
            raise CandidateBuildError(
                "authorized canonical private RealBooks export is required but missing"
            )
        transport_sha256 = sha256_file(source)
        expected_hash = args.expected_input_sha256
        if expected_hash is not None:
            if not SHA256_RE.fullmatch(expected_hash):
                raise CandidateBuildError(
                    "--expected-input-sha256 must be exactly 64 hexadecimal characters"
                )
            if transport_sha256 != expected_hash.lower():
                raise CandidateBuildError("canonical private export SHA-256 mismatch")
        export = load_rehab_export(source)
        artifacts = build_candidate_artifacts(
            export=export,
            catalog_path=catalog,
            source_transport_sha256=transport_sha256,
        )
        write_candidate_artifacts(
            artifacts,
            crosswalk_output=crosswalk_output,
            item_review_output=item_review_output,
            summary_output=summary_output,
        )
    except CandidateBuildError as exc:
        parser.error(str(exc))
    except (OSError, ValueError):
        parser.error(
            "canonical private export or tracked catalog failed validation; "
            "no row data was printed"
        )

    scope_count = artifacts.summary["crosswalk_review"]["active_catalog_scope_count"]
    item_count = artifacts.summary["item_review"]["total_items"]
    queue_rows = artifacts.summary["item_review"]["queue_row_count"]
    print(
        "Generated review-only private candidate artifacts: "
        f"scopes={scope_count}, items={item_count}, queue_rows={queue_rows}; "
        "approved=0."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

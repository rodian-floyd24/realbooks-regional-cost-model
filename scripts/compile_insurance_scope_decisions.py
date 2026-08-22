#!/usr/bin/env python3
"""Compile a reviewed Insurance scope decision file into candidate artifacts.

The compiler never overwrites the deterministic full v1 mapping.  It creates a
separate versioned candidate mapping and six decision partitions.  A semantic
review that still requires governed human sign-off is accepted only as a
non-pooling candidate compilation.

Example:
    python scripts/compile_insurance_scope_decisions.py \
        --decisions outputs/<task>/insurance_mapping_candidate_review_2026_08_19.xlsx
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat
import sys
import tempfile

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.pricing.insurance_scope_decision_compiler import (  # noqa: E402
    InsuranceScopeDecisionCompilerError,
    artifact_bytes,
    compile_reviewed_decisions,
    load_reviewed_decisions,
    sha256_path,
)


DEFAULT_QUEUE = PROJECT_ROOT / "data/private/insurance_costbook" / (
    "insurance_2026_q2_job_scope_review_queue.v1.csv"
)
DEFAULT_BASE_MAPPING = PROJECT_ROOT / "data/processed/insurance_costbook" / (
    "insurance_2026_q2_job_scope_mapping.v1.csv"
)
DEFAULT_CATALOG = PROJECT_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data/processed/insurance_costbook" / (
    "insurance_scope_decision_compilation.v1"
)


def build_parser() -> argparse.ArgumentParser:
    """Return the fail-closed compiler CLI contract."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--decisions",
        type=Path,
        required=True,
        help="Reviewed .xlsx workbook or exported Review Decisions .csv.",
    )
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--base-mapping", type=Path, default=DEFAULT_BASE_MAPPING)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing outputs match a fresh deterministic compilation.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace stale files inside the candidate output directory only.",
    )
    return parser


def _resolved(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


def _read_csv(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(
            path, dtype=str, keep_default_na=False, na_filter=False
        )
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise InsuranceScopeDecisionCompilerError(
            f"could not read compiler input {path}: {exc}"
        ) from exc


def _assert_distinct_output(
    output_dir: Path, *, inputs: tuple[Path, ...]
) -> None:
    resolved_output = output_dir.resolve()
    if any(resolved_output == path.resolve() for path in inputs):
        raise InsuranceScopeDecisionCompilerError(
            "compiler output directory cannot be an input artifact"
        )
    if resolved_output == PROJECT_ROOT.resolve():
        raise InsuranceScopeDecisionCompilerError(
            "compiler output directory cannot be the repository root"
        )


def _write_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            temporary_path.chmod(0o600)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _assert_owner_only(path: Path) -> None:
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise InsuranceScopeDecisionCompilerError(
            f"compiled row-level artifact must have owner-only mode 0600: {path}"
        )


def _publish(
    output_dir: Path,
    payloads: dict[str, bytes],
    *,
    check: bool,
    overwrite: bool,
) -> str:
    targets = {name: output_dir / name for name in payloads}
    if check:
        for name, target in targets.items():
            if not target.exists():
                raise FileNotFoundError(f"compiled artifact is missing: {target}")
            if target.read_bytes() != payloads[name]:
                raise InsuranceScopeDecisionCompilerError(
                    f"compiled artifact is stale: {target}"
                )
            _assert_owner_only(target)
        return "checked"

    stale_existing = [
        target
        for name, target in targets.items()
        if target.exists() and target.read_bytes() != payloads[name]
    ]
    if stale_existing and not overwrite:
        raise InsuranceScopeDecisionCompilerError(
            "candidate outputs already exist with different bytes; rerun with "
            "--overwrite after reviewing the changed inputs: "
            + ", ".join(str(path) for path in stale_existing)
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in sorted(payloads):
        target = targets[name]
        if not target.exists() or target.read_bytes() != payloads[name]:
            _write_atomic(target, payloads[name])
        elif os.name == "posix":
            target.chmod(0o600)
        _assert_owner_only(target)
    return "wrote"


def main(argv: list[str] | None = None) -> int:
    """Compile, validate, and publish deterministic candidate artifacts."""

    args = build_parser().parse_args(argv)
    if args.check and args.overwrite:
        raise InsuranceScopeDecisionCompilerError(
            "--check and --overwrite are mutually exclusive"
        )
    decisions_path = _resolved(args.decisions)
    queue_path = _resolved(args.queue)
    base_mapping_path = _resolved(args.base_mapping)
    catalog_path = _resolved(args.catalog)
    output_dir = _resolved(args.output_dir)
    _assert_distinct_output(
        output_dir,
        inputs=(decisions_path, queue_path, base_mapping_path, catalog_path),
    )

    reviewed = load_reviewed_decisions(decisions_path)
    queue = _read_csv(queue_path)
    base_mapping = _read_csv(base_mapping_path)
    catalog = _read_csv(catalog_path)
    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base_mapping,
        catalog,
        decision_file_sha256=sha256_path(decisions_path),
        queue_file_sha256=sha256_path(queue_path),
        base_mapping_sha256=sha256_path(base_mapping_path),
    )
    counts = artifacts.summary["counts"]
    if counts["invalid"]:
        raise InsuranceScopeDecisionCompilerError(
            "decision file was rejected; "
            f"{counts['invalid']} invalid or conflicting rows require correction"
        )
    if counts["unexplained_decision_loss"]:
        raise InsuranceScopeDecisionCompilerError(
            "decision compilation has unexplained row loss"
        )
    payloads = artifact_bytes(artifacts)
    action = _publish(
        output_dir,
        payloads,
        check=args.check,
        overwrite=args.overwrite,
    )

    print(f"{action}: {output_dir}")
    print(
        "decisions: "
        f"reviewed={counts['rows_reviewed']:,}, "
        f"exact={counts['exact_mappings_approved']:,}, "
        f"components={counts['component_relationships_approved']:,}, "
        f"assemblies={counts['assemblies_required']:,}, "
        f"rejected={counts['rejected']:,}, "
        f"deferred={counts['deferred']:,}, "
        f"invalid={counts['invalid']:,}"
    )
    print(
        "mapping: "
        f"rows={counts['candidate_mapping_rows']:,}, "
        "previously_approved_retained="
        f"{counts['previously_approved_mappings_retained']:,}, "
        f"unexplained_loss={counts['unexplained_decision_loss']:,}"
    )
    print(
        "governance: "
        "human_signoff_still_required="
        f"{counts['human_signoff_still_required']:,}, "
        f"production_eligible={str(artifacts.summary['production_eligible']).lower()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

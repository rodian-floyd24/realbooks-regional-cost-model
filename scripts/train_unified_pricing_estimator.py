#!/usr/bin/env python3
"""Train the one governed estimator from a canonical pricing-evidence table."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

import pandas as pd


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    DEFAULT_EVALUATION_FRACTION,
    artifact_json,
    build_release_training_controls,
    head_evaluation_summary_frame,
    render_head_evaluation_markdown,
    train_and_evaluate_unified_estimator,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)


def _verify(path: Path, expected: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"expected generated artifact is missing: {path}")
    actual = path.read_text(encoding="utf-8")
    if actual != expected:
        raise ValueError(f"generated artifact is stale or non-reproducible: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--model-output", type=Path, required=True)
    parser.add_argument("--evaluation-output", type=Path, required=True)
    parser.add_argument("--dispositions-output", type=Path, required=True)
    parser.add_argument(
        "--head-summary-output",
        type=Path,
        help="Optional aggregate one-row-per-head CSV evaluation summary.",
    )
    parser.add_argument(
        "--head-report-output",
        type=Path,
        help="Optional versioned Markdown head evaluation report.",
    )
    parser.add_argument(
        "--evaluation-fraction",
        type=float,
        default=DEFAULT_EVALUATION_FRACTION,
        help=(
            "Governed deterministic holdout fraction; values other than the "
            "machine policy are rejected."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly replace existing outputs after all inputs validate.",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="Rebuild in memory and verify that all existing outputs are byte-identical.",
    )
    args = parser.parse_args()

    try:
        build_release_training_controls(
            evaluation_fraction=args.evaluation_fraction
        )
    except ValueError as exc:
        parser.error(str(exc))

    if bool(args.head_summary_output) != bool(args.head_report_output):
        parser.error(
            "--head-summary-output and --head-report-output must be supplied together"
        )

    if not args.input.is_file():
        parser.error(
            "canonical pricing evidence table is missing; build it from the available "
            "authorized source adapters before training"
        )
    evidence_hash = sha256_file(args.input)
    frame = pd.read_csv(args.input, dtype="string")
    try:
        result = train_and_evaluate_unified_estimator(
            frame,
            evaluation_fraction=args.evaluation_fraction,
            evidence_frame_sha256=evidence_hash,
        )
    except ValueError as exc:
        parser.error(str(exc))

    model_artifact = {
        **result.model_artifact,
        "evidence_table": {
            "file_name": args.input.name,
            "sha256": evidence_hash,
            "row_count": int(len(frame)),
        },
    }
    evaluation_artifact = {
        **result.evaluation_artifact,
        "evidence_table": {
            "file_name": args.input.name,
            "sha256": evidence_hash,
            "row_count": int(len(frame)),
        },
    }
    rendered_model = artifact_json(model_artifact)
    rendered_evaluation = artifact_json(evaluation_artifact)
    rendered_dispositions = result.dispositions.to_csv(index=False, lineterminator="\n")
    outputs = {
        args.model_output: rendered_model,
        args.evaluation_output: rendered_evaluation,
        args.dispositions_output: rendered_dispositions,
    }
    if args.head_summary_output and args.head_report_output:
        outputs[args.head_summary_output] = head_evaluation_summary_frame(
            evaluation_artifact
        ).to_csv(index=False, lineterminator="\n", na_rep="")
        outputs[args.head_report_output] = render_head_evaluation_markdown(
            evaluation_artifact
        )
    if args.check:
        try:
            for path, content in outputs.items():
                _verify(path, content)
        except (FileNotFoundError, ValueError) as error:
            parser.error(str(error))
        print(f"Verified {len(outputs)} deterministic unified-estimator artifacts")
        return 0

    existing = [str(path) for path in outputs if path.exists()]
    if existing and not args.overwrite:
        parser.error(
            "refusing to overwrite existing artifacts without --overwrite: "
            + ", ".join(sorted(existing))
        )
    for path, content in outputs.items():
        _write(path, content)

    heads = len(model_artifact["heads"])
    admitted = evaluation_artifact["admitted_row_count"]
    excluded = evaluation_artifact["disposition_counts"].get("excluded", 0)
    print(
        f"Trained one governed estimator with {heads} target-aware heads from "
        f"{admitted} admitted rows; {excluded} rows retained as exclusions"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

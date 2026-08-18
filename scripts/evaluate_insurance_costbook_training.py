"""Evaluate the authorized costbook on a duplicate-family grouped split."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SRC = REPOSITORY_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.training.insurance_costbook import (  # noqa: E402
    evaluate_costbook_models,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_report(result: dict[str, Any], *, source_sha256: str) -> str:
    hierarchy = result["models"]["costbook_deterministic_hierarchy"]["metrics"]
    ridge = result["models"]["costbook_interpretable_ridge"]["metrics"]
    split = result["split"]
    return f"""# Insurance 2026 Q2 grouped training evaluation

**Training-table SHA-256:** `{source_sha256}`

**Target contract:** `{result['target_contract_version']}`

**Evaluation policy:** `{result['evaluation_policy_version']}`

**Candidate model:** `{result['model_version']}`

## Promotion decision

**Not promoted into the active property estimator.** This evaluates the
authorized costbook's source-unit target only. It does not establish contractor
bid/final-paid accuracy, geographic calibration, or comparability with the
frozen positive-billing estimator.

## Grouped split and leakage controls

- Family algorithm: `{split['algorithm']}`.
- Row counts: `{json.dumps(split['row_counts'], sort_keys=True)}`.
- Family counts: `{json.dumps(split['family_counts'], sort_keys=True)}`.
- Cross-partition family overlap: `{split['family_overlap_count']}`.
- Synthetic rows: `0`; geography features: none.
- Weighting: equal mass per source, then equal mass per item family.

## Validation metrics

| Candidate | n | MAE | Median AE | Weighted MAE | Underestimate rate | P90 AE | P95 AE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deterministic hierarchy | {hierarchy['n']} | {hierarchy['mae']:.4f} | {hierarchy['median_absolute_error']:.4f} | {hierarchy['weighted_mae']:.4f} | {hierarchy['underestimation_rate']:.2%} | {hierarchy['p90_absolute_error']:.4f} | {hierarchy['p95_absolute_error']:.4f} |
| Interpretable ridge | {ridge['n']} | {ridge['mae']:.4f} | {ridge['median_absolute_error']:.4f} | {ridge['weighted_mae']:.4f} | {ridge['underestimation_rate']:.2%} | {ridge['p90_absolute_error']:.4f} | {ridge['p95_absolute_error']:.4f} |

## Required comparison boundaries

- Existing catalog baseline: `{result['models']['existing_catalog_baseline']['status']}`.
- Costbook plus RealBooks allowance calibration: `{result['models']['costbook_plus_realbooks_allowance_calibration']['status']}`.
- Frozen positive-billing estimator: `{result['models']['frozen_positive_billing_estimator']['status']}` because its billing-event target is incompatible with source-unit cost.

These figures are internal grouped-split diagnostics, not an accuracy claim.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--manifest-output", type=Path, required=True)
    parser.add_argument("--report-output", type=Path, required=True)
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(
            "authorized costbook training table is missing; rebuild it from the "
            "hash-verified private workbook before requesting evaluation"
        )
    frame = pd.read_csv(args.input, dtype="string")
    result = evaluate_costbook_models(frame)
    input_hash = sha256_file(args.input)
    payload = {
        "schema_version": "insurance-costbook-evaluation-manifest.v1",
        "training_table_path": str(args.input),
        "training_table_sha256": input_hash,
        **result,
    }
    args.manifest_output.parent.mkdir(parents=True, exist_ok=True)
    args.report_output.parent.mkdir(parents=True, exist_ok=True)
    args.manifest_output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    args.report_output.write_text(
        render_report(result, source_sha256=input_hash), encoding="utf-8"
    )
    print(
        f"Wrote grouped evaluation for {sum(result['split']['row_counts'].values())} rows "
        f"to {args.manifest_output} and {args.report_output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build the public aggregate normalization-v2 null experiment artifacts."""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from realbooks_cost_model.evaluation.normalization_v2 import (
    ARM_COLUMNS,
    canonical_evaluation_bytes,
    evaluate_normalization_arms,
)
from realbooks_cost_model.external.normalization_v2 import (
    DEFAULT_NORMALIZATION_CONTRACT_PATH,
    validate_normalization_v2_contract,
)


SOURCE_MANIFEST = Path("data/manifests/unified_pricing_source_inputs.v1.json")
CANONICAL_CONTRACT = Path(
    "data/contracts/training/canonical_pricing_evidence.v1.json"
)
RELEASE_MANIFEST = Path("data/manifests/unified_pricing_release.v2.json")
SERVING_CONTRACT = Path(
    "data/contracts/serving/public_pricing_calculator_bundle.v2.json"
)
OUTPUT_JSON = Path("reports/temporal_normalization_experiment.v2.json")
OUTPUT_MARKDOWN = Path("reports/temporal_normalization_experiment.md")
BUILDER_VERSION = "temporal-normalization-v2-report-builder.v1"
EVALUATION_AS_OF = "2026-08-24T00:00:00Z"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _empty_experiment() -> pd.DataFrame:
    columns = [
        "record_id",
        "actual",
        "weight",
        *ARM_COLUMNS,
        "property_id",
        "family_id",
        "market_id",
        "effective_date",
        "group_split_role",
        "future_time_role",
    ]
    return pd.DataFrame(columns=columns)


def build_payload() -> dict[str, Any]:
    """Return the deterministic public aggregate result without private rows."""

    normalization_contract = validate_normalization_v2_contract()
    source_manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    canonical_contract = json.loads(CANONICAL_CONTRACT.read_text(encoding="utf-8"))
    release = json.loads(RELEASE_MANIFEST.read_text(encoding="utf-8"))
    if source_manifest.get("schema_version") != "unified-pricing-source-inputs.v1":
        raise ValueError("unsupported unified pricing source manifest")
    if canonical_contract.get("schema_version") != "canonical-pricing-evidence.v1":
        raise ValueError("unsupported canonical pricing evidence input contract")
    compatibility = normalization_contract.get("canonical_evidence_compatibility")
    if not isinstance(compatibility, dict) or compatibility.get(
        "input_contract"
    ) != canonical_contract["schema_version"]:
        raise ValueError("normalization v2 does not bind its canonical input contract")
    architecture = release.get("architecture")
    if not isinstance(architecture, dict):
        raise ValueError("release architecture is missing")

    sources = source_manifest["sources"]
    source_dispositions = {
        "insurance_2026_q2": {
            "source_record_count": int(sources["insurance_2026_q2"]["artifact"]["row_count"]),
            "time_disposition": "documented_factor_one_inside_2026_q2_only",
            "market_disposition": "unavailable_missing_market_identity_or_factor",
            "four_arm_eligible": False,
            "reason_codes": [
                "missing_source_market_identity",
                "compatible_market_factor_unavailable",
            ],
        },
        "faster_freedom": {
            "source_record_count": int(sources["faster_freedom"]["artifact"]["row_count"]),
            "time_disposition": "ineligible",
            "market_disposition": "identity_only_no_price_effect",
            "four_arm_eligible": False,
            "reason_codes": [
                "faster_freedom_source_price_effective_time_unverified",
                "faster_freedom_cpi_u_all_items_not_construction_compatible",
                "legacy_adjustment_not_reused_by_normalization_v2",
            ],
        },
        "k5": {
            "source_record_count": int(sources["k5"]["artifact"]["row_count"]),
            "time_disposition": "nominal_only",
            "market_disposition": "candidate_unavailable",
            "four_arm_eligible": False,
            "reason_codes": ["k5_no_vintage_safe_compatible_index"],
        },
        "realbooks": {
            "source_record_count": int(sources["realbooks"]["artifact"]["row_count"]),
            "time_disposition": "ineligible",
            "market_disposition": "not_applicable_until_time_eligible",
            "four_arm_eligible": False,
            "reason_codes": [
                "realbooks_allowance_effective_time_missing",
                "snapshot_time_rejected_as_price_effective_time",
            ],
        },
    }
    evaluation = evaluate_normalization_arms(
        _empty_experiment(),
        future_cutoff=date(2024, 1, 1),
        rolling_cutoffs=(
            pd.Timestamp("2023-01-01").date(),
            pd.Timestamp("2023-07-01").date(),
        ),
    )
    evaluation["conclusion"] = (
        "NOT_READY_NO_IDENTICAL_FOUR_ARM_ELIGIBLE_EVIDENCE"
    )
    source_records_considered = sum(
        disposition["source_record_count"]
        for disposition in source_dispositions.values()
    )
    evaluation["evidence_universe"] = {
        "source_records_considered": source_records_considered,
        "pre_evaluation_ineligible_records": source_records_considered,
        "pre_evaluation_ineligibility_rate": 1.0,
        "candidate_rows": 0,
        "identical_four_arm_eligible_rows": 0,
        "independent_properties": 0,
        "independent_families": 0,
        "independent_markets": 0,
        "private_rows_emitted": 0,
    }
    return {
        "schema_version": "temporal-normalization-experiment-report.v2",
        "builder_version": BUILDER_VERSION,
        "evaluation_as_of": EVALUATION_AS_OF,
        "formula": {
            "temporal_factor": "target_value / source_value",
            "time_normalized_value": "raw_nominal_value * temporal_factor",
            "market_factor": "target_factor / source_factor",
            "market_time_normalized_value": (
                "raw_nominal_value * temporal_factor * market_factor"
            ),
            "calculation_precision": "decimal_unrounded",
            "display_rounding": "USD 0.01 ROUND_HALF_UP at final display only",
        },
        "input_artifacts": {
            str(DEFAULT_NORMALIZATION_CONTRACT_PATH.relative_to(Path.cwd())): _sha256(
                DEFAULT_NORMALIZATION_CONTRACT_PATH
            ),
            str(CANONICAL_CONTRACT): _sha256(CANONICAL_CONTRACT),
            str(SOURCE_MANIFEST): _sha256(SOURCE_MANIFEST),
            str(RELEASE_MANIFEST): _sha256(RELEASE_MANIFEST),
            str(SERVING_CONTRACT): _sha256(SERVING_CONTRACT),
        },
        "source_dispositions": source_dispositions,
        "evaluation": evaluation,
        "serving_invariance": {
            "release_version": release["release_version"],
            "release_manifest_sha256": _sha256(RELEASE_MANIFEST),
            "head_serving_policy_version": architecture[
                "head_serving_policy_version"
            ],
            "default_serving_mode": architecture[
                "streamlit_default_serving_mode"
            ],
            "production_promotion_summary": architecture[
                "production_promotion_summary"
            ],
            "production_serving_changed": False,
        },
        "privacy": {
            "aggregate_only": True,
            "contains_private_rows": False,
            "contains_property_or_tenant_identifiers": False,
            "contains_local_paths": False,
        },
    }


def render_artifacts() -> tuple[bytes, bytes]:
    """Render deterministic JSON and Markdown bytes."""

    payload = build_payload()
    json_bytes = canonical_evaluation_bytes(payload)
    source_rows = []
    for source, disposition in payload["source_dispositions"].items():
        source_rows.append(
            "| "
            + " | ".join(
                (
                    source,
                    str(disposition["source_record_count"]),
                    disposition["time_disposition"],
                    disposition["market_disposition"],
                    "no",
                    ", ".join(disposition["reason_codes"]),
                )
            )
            + " |"
        )
    metric_rows = []
    for split_name, split in payload["evaluation"]["splits"].items():
        for arm_name, metrics in split["arms"].items():
            metric_rows.append(
                f"| {split_name} | {arm_name} | {metrics['n']} | — | — | — | — | — | — | — |"
            )
    markdown = f"""# Temporal and market normalization v2 experiment

Status: `NOT_READY_NO_IDENTICAL_FOUR_ARM_ELIGIBLE_EVIDENCE`.

Normalization v2 is an additive candidate record under
`pricing-normalization.v2`. It does not overwrite canonical nominal evidence,
alter the accepted release, or promote a time, market, model, or pricing-head
factor. The current governed serving release remains
`{payload['serving_invariance']['release_version']}` with no production heads
promoted.

The hash-bound unified-pricing operator runbook records that the normalization-v2
evaluation contract is implemented. It remains `NOT_READY` because there is no
identical four-arm eligible evidence, so no time or market factor is promoted
into the accepted serving layer.

## Formula and precision

- Temporal factor: `target index / source index`.
- Time-only value: unrounded nominal value multiplied by the temporal factor.
- Market factor: `target market factor / source market factor`.
- Time-plus-market value: unrounded nominal value multiplied by both factors.
- Calculations persist exact `Decimal` values; USD rounding to cents occurs only
  at final display with `ROUND_HALF_UP`.
- Market identity without separate evaluated market evidence is informational
  factor 1 and has no price effect.

## Current source dispositions

| Source | Source records | Time | Market | Four-arm eligible | Blocker(s) |
|---|---:|---|---|---|---|
{chr(10).join(source_rows)}

The 2026 Q2 Insurance no-adjustment result applies only from 2026-04-01
through 2026-06-30. Faster Freedom's legacy St. Louis CPI result remains
immutable lineage, but CPI-U All Items and the catalog/build period do not
establish a construction-compatible v2 price-effective adjustment. K5 remains
nominal. RealBooks `snapshot_as_of`, export, creation, and ingestion timestamps
are rejected as allowance-effective time.

QCEW may be evaluated only as a compatible labor trend/market candidate;
construction PPI or Inputs-to-Industry only as a compatible nonlabor/all-in
input candidate. OEWS pooled estimates are not represented as clean annual
escalation, and CPI-U All Items is not a construction-compatible default.

## Identical-universe evaluation

| Split | Arm | n | MAE | Weighted MAE | Bias | Underestimate | P90 AE | P95 AE | Interval coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(metric_rows)}

All {payload['evaluation']['evidence_universe']['source_records_considered']:,}
source records considered are currently pre-evaluation ineligible (100%), and
there are zero rows with all four compatible predictions, so all numerical
metrics are null rather than manufactured factor-1 results. The connected
property/family/project/vendor/account holdout, future-time holdout, and
recorded rolling future-time cutoffs use identical empty membership across
nominal, time-only, market-only, and time-plus-market arms.
No calibrated predictive interval exists, so interval coverage is not imputed.
Future interval coverage is eligible only from the controlled
`normalization-interval-builder.v1` artifact: the evaluator recomputes its
content hash and fitted residual quantile, verifies identity disjointness, and
requires every reported bound to equal the evaluated prediction plus or minus
that verified quantile.

## Decision

`not_promoted`. Required next evidence is a price-effective, publication-vintage
safe, component/basis-compatible temporal series and separately evaluated market
evidence with independent property, family, and market support. Any promotion
still requires the existing reviewer-approved, versioned, hash-bound workflow.

This report is aggregate-only and contains no private rows, property or tenant
identifiers, or local filesystem paths. Rebuild with:
`python scripts/build_temporal_normalization_v2_report.py`.
"""
    return json_bytes, markdown.encode("utf-8")


def _check(path: Path, expected: bytes) -> None:
    if not path.is_file() or path.read_bytes() != expected:
        raise SystemExit(f"{path} is stale; regenerate it")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    json_bytes, markdown_bytes = render_artifacts()
    if args.check:
        _check(OUTPUT_JSON, json_bytes)
        _check(OUTPUT_MARKDOWN, markdown_bytes)
        print(f"{OUTPUT_JSON} and {OUTPUT_MARKDOWN} are current")
        return 0
    OUTPUT_JSON.write_bytes(json_bytes)
    OUTPUT_MARKDOWN.write_bytes(markdown_bytes)
    print(f"Wrote {OUTPUT_JSON}")
    print(f"Wrote {OUTPUT_MARKDOWN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

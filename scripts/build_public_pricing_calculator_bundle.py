#!/usr/bin/env python3
"""Build the public-safe derived serving bundle for the Streamlit calculator.

The bundle intentionally contains the governed model lookup values and the
minimal controlled-choice index.  It excludes canonical row evidence,
disposition rows, production identifiers, addresses, and property/vendor
identity.  Publication was explicitly authorized by the user on 2026-08-19.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

import pandas as pd


REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
for entry in (str(REPO), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from app.unified_pricing_calculator import (  # noqa: E402
    ALLOWANCE_CALCULATION_VERSION,
    CALCULATOR_VERSION,
    CONTINGENCY_RATE,
    DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH,
    DEFAULT_PUBLIC_BUNDLE_PATH,
    DEFAULT_STATE_MULTIPLIERS_PATH,
    FORBIDDEN_PUBLIC_CHOICE_COLUMNS,
    PUBLIC_BUNDLE_MANIFEST_VERSION,
    PUBLIC_BUNDLE_VERSION,
    PUBLIC_CHOICE_COLUMNS,
    PROJECT_CALCULATION_VERSION,
    SERVABLE_PARTITIONS,
    STATE_MULTIPLIER_VERSION,
    load_calculator_assets,
    sha256_file,
)


GENERATOR_VERSION = "public-pricing-calculator-bundle-builder.v1"
PUBLICATION_AUTHORIZATION = "user_authorized_public_derived_model_and_values"
EFFECTIVE_AT = "2026-08-19"


def _stable_json_bytes(payload: Mapping[str, Any]) -> bytes:
    return (
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _public_choice_records(choices: pd.DataFrame) -> list[dict[str, Any]]:
    missing = PUBLIC_CHOICE_COLUMNS.difference(choices.columns)
    if missing:
        raise ValueError(f"governed choices are missing fields: {sorted(missing)}")
    forbidden = FORBIDDEN_PUBLIC_CHOICE_COLUMNS.intersection(choices.columns)
    if forbidden:
        raise ValueError(f"governed choices expose forbidden fields: {sorted(forbidden)}")
    public = choices.loc[:, sorted(PUBLIC_CHOICE_COLUMNS)].copy()
    public = public.astype("string").where(public.notna(), None)
    records = public.to_dict(orient="records")
    return sorted(
        records,
        key=lambda row: (
            str(row.get("compatibility_partition") or ""),
            str(row.get("controlled_scope_label") or ""),
            str(row.get("controlled_scope_key") or ""),
            str(row.get("normalized_unit") or ""),
        ),
    )


def build_payloads_from_assets(assets: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return deterministic public payloads from already validated assets."""

    source_release = json.loads(assets.paths.release.read_text(encoding="utf-8"))
    choices = _public_choice_records(assets.choices)
    bundle: dict[str, Any] = {
        "schema_version": PUBLIC_BUNDLE_VERSION,
        "bundle_version": "realbooks-public-pricing-calculator.2026-08-19.v1",
        "generator_version": GENERATOR_VERSION,
        "effective_at": EFFECTIVE_AT,
        "publication": {
            "authorization": PUBLICATION_AUTHORIZATION,
            "authorization_recorded_at": EFFECTIVE_AT,
            "public_distribution_authorized": True,
            "included": [
                "derived_model_lookup_values",
                "controlled_serving_choices",
                "aggregate_support_and_source_lineage",
                "artifact_versions_and_hashes",
            ],
            "excluded": [
                "canonical_row_evidence",
                "row_disposition_ledger",
                "production_identifiers",
                "addresses_and_property_identity",
                "vendor_identity",
                "credentials",
            ],
        },
        "calculator_contract": {
            "calculator_version": CALCULATOR_VERSION,
            "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "multi_scope_project_enabled": True,
            "contingency_rate": str(CONTINGENCY_RATE),
            "state_adjustment_version": STATE_MULTIPLIER_VERSION,
            "state_adjustment_applied_after_model_lookup": True,
            "state_adjustment_is_model_prediction_feature": False,
            "stale_result_blocking": True,
            "served_partitions": list(SERVABLE_PARTITIONS),
            "component_breakdown_partitions": [
                "labor_unit_cost",
                "material_unit_cost",
                "equipment_unit_cost",
            ],
            "component_breakdown_is_non_additive": True,
            "component_breakdown_reconciles_to_all_in_base": True,
        },
        "lineage": {
            "choice_count": len(choices),
            "model_sha256": assets.model_sha256,
            "canonical_evidence_sha256": assets.evidence_sha256,
            "dispositions_sha256": assets.dispositions_sha256,
            "release_manifest_sha256": assets.release_manifest_sha256,
            "state_multipliers_sha256": assets.state_multipliers_sha256,
            "source_release_schema_version": source_release.get("schema_version"),
            "model_version": assets.model_payload.get("model_version"),
            "model_schema_version": assets.model_payload.get("schema_version"),
        },
        "model": dict(assets.model_payload),
        "choices": choices,
    }
    bundle_bytes = _stable_json_bytes(bundle)
    state_record = source_release.get("state_adjustment", {})
    manifest: dict[str, Any] = {
        "schema_version": PUBLIC_BUNDLE_MANIFEST_VERSION,
        "generator_version": GENERATOR_VERSION,
        "effective_at": EFFECTIVE_AT,
        "publication": {
            "authorization": PUBLICATION_AUTHORIZATION,
            "public_distribution_authorized": True,
        },
        "bundle": {
            "path": "artifacts/public/unified_pricing_calculator_bundle.v1.json",
            "sha256": _sha256_bytes(bundle_bytes),
            "file_size": len(bundle_bytes),
            "schema_version": PUBLIC_BUNDLE_VERSION,
            "bundle_version": bundle["bundle_version"],
            "calculator_version": CALCULATOR_VERSION,
            "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "choice_count": len(choices),
            "model_version": assets.model_payload.get("model_version"),
            "source_model_sha256": assets.model_sha256,
            "source_release_manifest_sha256": assets.release_manifest_sha256,
            "contains_public_derived_values": True,
            "contains_private_row_records": False,
        },
        "state_adjustment": {
            "version": STATE_MULTIPLIER_VERSION,
            "path": "data/reference/florida_rebased_state_multipliers.v1.csv",
            "sha256": assets.state_multipliers_sha256,
            "row_count": 50,
            "baseline_state": "FL",
            "baseline_multiplier": "1.00000000",
            "validation_status": state_record.get("validation_status"),
            "cost_role": state_record.get("cost_role"),
            "applied_after_model_lookup": True,
            "model_prediction_feature": False,
        },
        "excluded_private_artifacts": [
            "canonical_row_evidence",
            "row_disposition_ledger",
            "production_identifiers",
            "addresses_and_property_identity",
            "vendor_identity",
            "credentials",
        ],
    }
    return bundle, manifest


def build_payloads() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return deterministic bundle and manifest payloads from governed inputs."""

    return build_payloads_from_assets(load_calculator_assets())


def _write_or_check(path: Path, payload: bytes, *, check: bool, overwrite: bool) -> None:
    if check:
        if not path.is_file() or path.read_bytes() != payload:
            raise SystemExit(f"generated public artifact is stale: {path}")
        return
    if path.exists() and not overwrite:
        raise SystemExit(f"refusing to overwrite existing public artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, default=DEFAULT_PUBLIC_BUNDLE_PATH)
    parser.add_argument(
        "--manifest", type=Path, default=DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.check and args.overwrite:
        parser.error("--check and --overwrite are mutually exclusive")
    bundle, manifest = build_payloads()
    bundle_bytes = _stable_json_bytes(bundle)
    manifest_bytes = _stable_json_bytes(manifest)
    _write_or_check(
        args.bundle, bundle_bytes, check=args.check, overwrite=args.overwrite
    )
    _write_or_check(
        args.manifest, manifest_bytes, check=args.check, overwrite=args.overwrite
    )
    print(
        json.dumps(
            {
                "bundle": str(args.bundle),
                "bundle_sha256": _sha256_bytes(bundle_bytes),
                "choice_count": len(bundle["choices"]),
                "manifest": str(args.manifest),
                "state_multipliers": str(DEFAULT_STATE_MULTIPLIERS_PATH),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
import re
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
    CALCULATOR_CSV_EXPORT_VERSION,
    CALCULATOR_OUTPUT_VERSION,
    CALCULATOR_VERSION,
    COMPONENT_BREAKDOWN_VERSION,
    CONTINGENCY_RATE,
    DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH,
    DEFAULT_PUBLIC_BUNDLE_PATH,
    DEFAULT_STATE_MULTIPLIERS_PATH,
    FORBIDDEN_PUBLIC_CHOICE_COLUMNS,
    PUBLIC_BUNDLE_MANIFEST_VERSION,
    PUBLIC_BUNDLE_VERSION,
    PUBLIC_CHOICE_COLUMNS,
    PROJECT_CALCULATION_VERSION,
    PROJECT_EXPORT_VERSION,
    GOVERNED_RECOMMENDATION,
    INTERNAL_RESEARCH,
    PRODUCT_HEAD_ROLES,
    STATE_MULTIPLIER_VERSION,
    load_calculator_assets,
    sha256_file,
)
from realbooks_cost_model.pricing.unified_serving import (  # noqa: E402
    HEAD_SERVING_POLICY_VERSION,
    PUBLIC_SOURCE_DISPLAY_NAMES,
    SERVING_RESPONSE_VERSION,
    production_promotion_summary,
    validate_head_serving_policies,
)


GENERATOR_VERSION = "public-pricing-calculator-bundle-builder.v2"
PUBLICATION_AUTHORIZATION = "user_authorized_public_derived_model_and_values"
EFFECTIVE_AT = "2026-08-19"
_PUBLIC_LINEAGE_FIELDS = frozenset(
    {
        "price_adjustment_versions",
        "scope_bridge_versions",
        "scope_catalog_versions",
        "source_artifact_sha256s",
        "source_versions",
        "upstream_source_artifact_sha256s",
    }
)
_PUBLIC_LINEAGE_HASH_FIELDS = frozenset(
    {"source_artifact_sha256s", "upstream_source_artifact_sha256s"}
)
_PUBLIC_SOURCE_ROLES = {
    "authoritative_costbook_training_truth": "Costbook benchmark",
    "static_catalog_prior": "Planning benchmark",
    "historical_billing_observation": "Historical transaction record",
    "system_allowance_calibration": "System allowance reference",
}
_PUBLIC_MODEL_TOP_FIELDS = frozenset(
    {
        "schema_version",
        "model_version",
        "canonical_evidence_contract_version",
        "evidence_frame_sha256",
        "excluded_prediction_features",
        "head_prediction_features",
        "prediction_features",
        "scope_identity_role",
        "source_identity_role",
        "split_policy_version",
        "weighting_policy_version",
    }
)
_PUBLIC_HEAD_STATUS_FIELDS = frozenset(
    {
        "calibration_rows",
        "family_count",
        "leakage_group_count",
        "prior_anchor_rows",
        "row_count",
        "source_count",
        "status",
        "supervised_rows",
    }
)
_PUBLIC_HEAD_FIELDS = frozenset(
    {
        "compatibility_partition",
        "fit_family_count",
        "fit_leakage_group_count",
        "fit_row_count",
        "fit_source_count",
        "known_units",
    }
)
_PUBLIC_CELL_KEY_FIELDS = frozenset(
    {
        "crew_code",
        "crew_trade",
        "finish_tier",
        "governed_category_key",
        "governed_namespace_key",
        "governed_scope_key",
        "material_class",
        "normalized_unit",
        "work_action",
    }
)
_FORBIDDEN_PUBLIC_KEYS = frozenset(
    {
        "account_id",
        "address_1",
        "address_2",
        "asset_id",
        "evidence_record_id",
        "evidence_table",
        "filename",
        "path",
        "private_artifact_name",
        "project_id",
        "property_id",
        "reviewer_email",
        "reviewer_phone",
        "source_excel_row",
        "source_locator",
        "source_record_id",
        "tenant_id",
        "vendor_id",
    }
)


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


def _opaque_public_key(kind: str, value: object) -> str:
    """Replace an internal scope/namespace key with a stable public alias."""

    text = "" if value is None else str(value).strip()
    if not text or text == "<missing>":
        return text
    digest = hashlib.sha256(f"{kind}|{text}".encode("utf-8")).hexdigest()
    return f"public_{kind}:{digest}"


def _public_category_key(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if not text or text == "<missing>":
        return text
    namespace, separator, category = text.partition("::")
    if not separator:
        raise ValueError("governed category key lacks a namespace firewall")
    return f"{_opaque_public_key('namespace', namespace)}::{category}"


def _source_display_name(value: object) -> str:
    source = "" if value is None else str(value).strip().casefold()
    display = PUBLIC_SOURCE_DISPLAY_NAMES.get(source)
    if display is None:
        raise ValueError(f"source {source!r} lacks an approved public display name")
    return display


def _public_source_mapping(value: object, *, field: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"model head has malformed {field}")
    return {
        _source_display_name(source): record
        for source, record in value.items()
    }


def _public_lineage_record(value: object) -> dict[str, list[str]]:
    if not isinstance(value, Mapping):
        raise ValueError("model source lineage record is malformed")
    private_fields = set(str(field) for field in value).intersection(
        _FORBIDDEN_PUBLIC_KEYS
    )
    if private_fields:
        raise ValueError("model source lineage contains a private field")
    public: dict[str, list[str]] = {}
    for field in _PUBLIC_LINEAGE_FIELDS:
        raw_values = value.get(field)
        if not isinstance(raw_values, list):
            continue
        values: list[str] = []
        for raw_value in raw_values:
            item = "" if raw_value is None else str(raw_value).strip()
            if field in _PUBLIC_LINEAGE_HASH_FIELDS:
                if not re.fullmatch(r"[0-9a-f]{64}", item):
                    raise ValueError(f"model source lineage has invalid {field} hash")
                values.append(item)
            elif item and len(item) <= 128 and all(
                char.isalnum() or char in "_.:-" for char in item
            ):
                values.append(item)
            elif item:
                raise ValueError(
                    f"model source lineage has non-public value in {field}"
                )
        public[field] = sorted(set(values))
    return public


def _public_model_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Construct the public model from an explicit field allowlist."""

    unknown_top = set(payload).difference(
        _PUBLIC_MODEL_TOP_FIELDS | {"evidence_table", "heads", "head_status"}
    )
    if unknown_top:
        raise ValueError("model payload has a non-allowlisted top-level field")
    heads = payload.get("heads")
    if not isinstance(heads, Mapping):
        raise ValueError("model payload lacks governed heads")
    head_status = payload.get("head_status")
    if not isinstance(head_status, Mapping):
        raise ValueError("model payload lacks head status")
    public: dict[str, Any] = {
        field: payload.get(field) for field in sorted(_PUBLIC_MODEL_TOP_FIELDS)
    }
    public_status: dict[str, Any] = {}
    for partition, raw_status in head_status.items():
        if not isinstance(raw_status, Mapping):
            raise ValueError("model payload has malformed head status")
        if set(raw_status).difference(
            _PUBLIC_HEAD_STATUS_FIELDS | {"reason", "source_mass"}
        ):
            raise ValueError("model head status has a non-allowlisted field")
        status = {
            field: raw_status.get(field)
            for field in sorted(_PUBLIC_HEAD_STATUS_FIELDS)
            if field in raw_status
        }
        if "source_mass" in raw_status:
            status["source_mass"] = _public_source_mapping(
                raw_status["source_mass"], field="head_status.source_mass"
            )
        public_status[str(partition)] = status
    public["head_status"] = public_status
    public_heads: dict[str, Any] = {}
    for partition, raw_head in heads.items():
        if not isinstance(raw_head, Mapping):
            raise ValueError("model payload contains a malformed head")
        if set(raw_head).difference(
            _PUBLIC_HEAD_FIELDS
            | {
                "lookup_levels",
                "source_artifact_sha256s",
                "source_lineage",
                "source_mass",
            }
        ):
            raise ValueError("model head has a non-allowlisted field")
        head = {
            field: raw_head.get(field)
            for field in sorted(_PUBLIC_HEAD_FIELDS)
            if field in raw_head
        }
        head["source_mass"] = _public_source_mapping(
            raw_head.get("source_mass"), field="source_mass"
        )
        raw_hashes = raw_head.get("source_artifact_sha256s")
        if not isinstance(raw_hashes, Mapping):
            raise ValueError("model head has malformed source artifact hashes")
        public_hashes: dict[str, list[str]] = {}
        for source, hashes in raw_hashes.items():
            if not isinstance(hashes, list) or any(
                not isinstance(item, str)
                or re.fullmatch(r"[0-9a-f]{64}", item) is None
                for item in hashes
            ):
                raise ValueError("model head has invalid source artifact hash")
            public_hashes[_source_display_name(source)] = sorted(
                set(hashes)
            )
        head["source_artifact_sha256s"] = public_hashes
        raw_source_lineage = raw_head.get("source_lineage")
        if not isinstance(raw_source_lineage, Mapping):
            raise ValueError("model head has malformed source_lineage")
        head["source_lineage"] = {
            _source_display_name(source): _public_lineage_record(record)
            for source, record in raw_source_lineage.items()
        }
        lookup_levels = raw_head.get("lookup_levels")
        if not isinstance(lookup_levels, list):
            raise ValueError("model head lacks lookup levels")
        public_levels: list[dict[str, Any]] = []
        for level in lookup_levels:
            cells = level.get("cells") if isinstance(level, Mapping) else None
            if not isinstance(cells, list):
                raise ValueError("model lookup level has malformed cells")
            columns = level.get("columns")
            if not isinstance(columns, list) or any(
                column not in _PUBLIC_CELL_KEY_FIELDS for column in columns
            ):
                raise ValueError("model lookup level has non-allowlisted columns")
            public_cells: list[dict[str, Any]] = []
            for cell in cells:
                if not isinstance(cell, Mapping) or not isinstance(
                    cell.get("key"), Mapping
                ):
                    raise ValueError("model lookup cell is malformed")
                if set(cell["key"]).difference(_PUBLIC_CELL_KEY_FIELDS):
                    raise ValueError("model lookup key has a non-allowlisted field")
                key = dict(cell["key"])
                if "governed_scope_key" in key:
                    key["governed_scope_key"] = _opaque_public_key(
                        "scope", key["governed_scope_key"]
                    )
                if "governed_namespace_key" in key:
                    key["governed_namespace_key"] = _opaque_public_key(
                        "namespace", key["governed_namespace_key"]
                    )
                if "governed_category_key" in key:
                    key["governed_category_key"] = _public_category_key(
                        key["governed_category_key"]
                    )
                sources = cell.get("source_systems")
                if not isinstance(sources, list):
                    raise ValueError("model lookup cell lacks source lineage")
                public_cells.append(
                    {
                        "family_count": cell.get("family_count"),
                        "key": key,
                        "row_count": cell.get("row_count"),
                        "source_count": cell.get("source_count"),
                        "source_systems": [
                            _source_display_name(source) for source in sources
                        ],
                        "weighted_median": cell.get("weighted_median"),
                    }
                )
            public_levels.append(
                {
                    "cells": public_cells,
                    "columns": list(columns),
                    "name": level.get("name"),
                }
            )
        head["lookup_levels"] = public_levels
        public_heads[str(partition)] = head
    public["heads"] = public_heads
    return public


def _public_choice_records(choices: pd.DataFrame) -> list[dict[str, Any]]:
    missing = PUBLIC_CHOICE_COLUMNS.difference(choices.columns)
    if missing:
        raise ValueError(f"governed choices are missing fields: {sorted(missing)}")
    forbidden = FORBIDDEN_PUBLIC_CHOICE_COLUMNS.intersection(choices.columns)
    if forbidden:
        raise ValueError(f"governed choices expose forbidden fields: {sorted(forbidden)}")
    public = choices.loc[:, sorted(PUBLIC_CHOICE_COLUMNS)].copy()
    governed_scope_keys = [
        canonical if pd.notna(canonical) and str(canonical).strip() else source
        for canonical, source in zip(
            choices["canonical_scope_key"],
            choices["source_scope_key"],
            strict=True,
        )
    ]
    public["canonical_scope_key"] = [
        _opaque_public_key("scope", value) for value in governed_scope_keys
    ]
    public["source_scope_key"] = None
    public["scope_namespace"] = [
        _opaque_public_key(
            "namespace",
            namespace
            if pd.notna(namespace) and str(namespace).strip()
            else source,
        )
        for namespace, source in zip(
            choices["scope_namespace"],
            choices["source_system"],
            strict=True,
        )
    ]
    public["source_system"] = choices["source_system"].map(_source_display_name)
    public["source_role"] = [
        _PUBLIC_SOURCE_ROLES.get(str(value).strip())
        for value in choices["source_role"]
    ]
    if public["source_role"].isna().any():
        raise ValueError("governed choice has a non-allowlisted public source role")
    public["scope_id"] = [
        _opaque_public_key("scope", value) for value in choices["scope_id"]
    ]
    public["scope_catalog_version"] = [
        _opaque_public_key("catalog", value)
        for value in choices["scope_catalog_version"]
    ]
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


def _public_policy_records(
    policies: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Copy only the documented public serving-policy fields."""

    validate_head_serving_policies(policies)
    public: dict[str, dict[str, Any]] = {}
    for partition, policy in sorted(policies.items()):
        promotion = policy.get("production_promotion")
        public_promotion = None
        if promotion is not None:
            if not isinstance(promotion, Mapping):  # guarded above; defensive here
                raise ValueError("production promotion is malformed")
            public_promotion = {
                field: promotion.get(field)
                for field in (
                    "decision",
                    "decision_id",
                    "reviewer_id",
                    "reviewed_at",
                    "compatibility_partition",
                    "evaluation_version",
                    "release_version",
                    "artifact_hashes",
                )
            }
        public[str(partition)] = {
            "schema_version": policy.get("schema_version"),
            "compatibility_partition": policy.get("compatibility_partition"),
            "head_role": policy.get("head_role"),
            "classification": policy.get("classification"),
            "evaluation_decision": policy.get("evaluation_decision"),
            "decision_reason_codes": list(policy.get("decision_reason_codes", [])),
            "production_blockers": list(policy.get("production_blockers", [])),
            "evaluation_version": policy.get("evaluation_version"),
            "release_version": policy.get("release_version"),
            "artifact_hash_bindings": {
                name: {
                    "requirement": binding.get("requirement"),
                    "sha256": binding.get("sha256"),
                }
                for name, binding in sorted(
                    policy.get("artifact_hash_bindings", {}).items()
                )
            },
            "production_promotion": public_promotion,
        }
    return public


def _validate_public_tree(
    value: object,
    *,
    key: str = "root",
    hash_context: bool = False,
) -> None:
    """Reject private identifiers, paths, and malformed hashes recursively."""

    normalized_key = key.casefold()
    if normalized_key in _FORBIDDEN_PUBLIC_KEYS or normalized_key.endswith("_path"):
        raise ValueError(f"public bundle contains forbidden field {key!r}")
    next_hash_context = (
        hash_context
        or "sha256" in normalized_key
        or normalized_key.endswith("_hashes")
    )
    if isinstance(value, Mapping):
        for child_key, child in value.items():
            _validate_public_tree(
                child,
                key=str(child_key),
                hash_context=next_hash_context,
            )
        return
    if isinstance(value, list):
        for child in value:
            _validate_public_tree(
                child,
                key=key,
                hash_context=next_hash_context,
            )
        return
    if value is None or isinstance(value, (bool, int, float)):
        return
    text = str(value).strip()
    if next_hash_context and text and not re.fullmatch(r"[0-9a-f]{64}", text):
        raise ValueError(f"public bundle contains malformed hash in {key!r}")
    path_like = (
        "\\" in text
        or text.startswith(("/", "./", "../", "~/"))
        or bool(re.search(r"(?:^|/)(?:private|users|var|tmp|home)/", text, re.I))
    )
    if "@" in text or path_like:
        raise ValueError(f"public bundle contains path/contact-like value in {key!r}")
    if re.search(r"\.(?:csv|json|xlsx?|parquet|pdf)$", text, flags=re.IGNORECASE):
        raise ValueError(f"public bundle contains artifact-like value in {key!r}")


def build_payloads_from_assets(assets: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return deterministic public payloads from already validated assets."""

    source_release = json.loads(assets.paths.release.read_text(encoding="utf-8"))
    choices = _public_choice_records(assets.choices)
    bundle: dict[str, Any] = {
        "schema_version": PUBLIC_BUNDLE_VERSION,
        "bundle_version": "realbooks-public-pricing-calculator.2026-08-19.v2",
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
                "privacy_safe_head_serving_policy",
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
            "serving_response_version": SERVING_RESPONSE_VERSION,
            "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
            "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
            "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
            "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
            "project_export_version": PROJECT_EXPORT_VERSION,
            "multi_scope_project_enabled": True,
            "contingency_rate": str(CONTINGENCY_RATE),
            "state_adjustment_version": STATE_MULTIPLIER_VERSION,
            "state_adjustment_applied_after_model_lookup": True,
            "state_adjustment_is_model_prediction_feature": False,
            "stale_result_blocking": True,
            "default_serving_mode": GOVERNED_RECOMMENDATION,
            "available_serving_modes": [
                GOVERNED_RECOMMENDATION,
                INTERNAL_RESEARCH,
            ],
            "product_head_roles": sorted(PRODUCT_HEAD_ROLES),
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
            "evaluation_sha256": source_release.get("artifacts", {})
            .get("evaluation", {})
            .get("sha256"),
            "canonical_evidence_sha256": assets.evidence_sha256,
            "dispositions_sha256": assets.dispositions_sha256,
            "release_manifest_sha256": assets.release_manifest_sha256,
            "state_multipliers_sha256": assets.state_multipliers_sha256,
            "source_release_schema_version": source_release.get("schema_version"),
            "source_release_version": source_release.get("release_version"),
            "model_version": assets.model_payload.get("model_version"),
            "model_schema_version": assets.model_payload.get("schema_version"),
            "evaluation_version": next(
                (
                    policy.get("evaluation_version")
                    for policy in assets.head_policies.values()
                    if policy.get("evaluation_version")
                ),
                None,
            ),
        },
        "model": _public_model_payload(assets.model_payload),
        "head_serving_policies": _public_policy_records(assets.head_policies),
        "production_promotion_summary": production_promotion_summary(
            assets.head_policies
        ),
        "choices": choices,
    }
    _validate_public_tree(bundle)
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
            "public_artifact_id": "unified_pricing_calculator_bundle_v2",
            "sha256": _sha256_bytes(bundle_bytes),
            "file_size": len(bundle_bytes),
            "schema_version": PUBLIC_BUNDLE_VERSION,
            "bundle_version": bundle["bundle_version"],
            "calculator_version": CALCULATOR_VERSION,
            "serving_response_version": SERVING_RESPONSE_VERSION,
            "head_serving_policy_version": HEAD_SERVING_POLICY_VERSION,
            "allowance_calculation_version": ALLOWANCE_CALCULATION_VERSION,
            "project_calculation_version": PROJECT_CALCULATION_VERSION,
            "component_breakdown_version": COMPONENT_BREAKDOWN_VERSION,
            "calculator_output_version": CALCULATOR_OUTPUT_VERSION,
            "calculator_csv_export_version": CALCULATOR_CSV_EXPORT_VERSION,
            "project_export_version": PROJECT_EXPORT_VERSION,
            "choice_count": len(choices),
            "model_version": assets.model_payload.get("model_version"),
            "source_model_sha256": assets.model_sha256,
            "source_release_manifest_sha256": assets.release_manifest_sha256,
            "contains_public_derived_values": True,
            "contains_private_row_records": False,
        },
        "state_adjustment": {
            "version": STATE_MULTIPLIER_VERSION,
            "public_artifact_id": "florida_rebased_state_multipliers_v1",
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
    _validate_public_tree(manifest)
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

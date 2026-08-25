#!/usr/bin/env python3
"""Build the public-safe derived serving bundle for the Streamlit calculator.

The bundle intentionally contains the governed model lookup values and the
minimal controlled-choice index.  It excludes canonical row evidence,
disposition rows, production identifiers, addresses, and property/vendor
identity.  Publication remains blocked unless a separate, versioned,
hash-bound authorization record affirmatively covers the exact release inputs.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
import hashlib
import io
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
    DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH,
    DEFAULT_STATE_MULTIPLIERS_PATH,
    FORBIDDEN_PUBLIC_CHOICE_COLUMNS,
    PUBLIC_CHOICE_DESCRIPTION_POLICY,
    PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION,
    PUBLIC_CHOICE_IDENTIFIER_POLICY,
    PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT,
    PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
    PUBLIC_BUNDLE_MANIFEST_VERSION,
    PUBLIC_BUNDLE_EFFECTIVE_AT,
    PUBLIC_BUNDLE_GENERATOR_VERSION,
    PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION,
    PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY,
    PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT,
    PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH,
    PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH,
    PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
    PUBLIC_LOOKUP_PUBLISHED_LEVELS,
    PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
    PUBLIC_BUNDLE_RELEASE_VERSION,
    PUBLIC_BUNDLE_VERSION,
    PUBLIC_CHOICE_COLUMNS,
    PROJECT_CALCULATION_VERSION,
    PROJECT_EXPORT_VERSION,
    GOVERNED_RECOMMENDATION,
    INTERNAL_RESEARCH,
    PUBLICATION_AUTHORIZATION_SEMANTIC,
    PUBLICATION_AUTHORIZATION_VERSION,
    PRODUCT_HEAD_ROLES,
    STATE_MULTIPLIER_VERSION,
    build_governed_choices,
    load_calculator_assets,
    revalidate_calculator_assets_for_publication,
    request_from_choice,
    sha256_file,
)
from realbooks_cost_model.pricing.unified_serving import (  # noqa: E402
    HEAD_SERVING_POLICY_VERSION,
    PUBLIC_SOURCE_DISPLAY_NAMES,
    SERVING_RESPONSE_VERSION,
    UnifiedPricingServingAdapter,
    production_promotion_summary,
    validate_head_serving_policies,
)
from realbooks_cost_model.training.unified_pricing import (  # noqa: E402
    train_and_evaluate_unified_estimator,
)


GENERATOR_VERSION = PUBLIC_BUNDLE_GENERATOR_VERSION
EFFECTIVE_AT = PUBLIC_BUNDLE_EFFECTIVE_AT
_AUTHORIZATION_FIELDS = frozenset(
    {
        "schema_version",
        "authorization_id",
        "decision",
        "reviewer_id",
        "reviewed_at",
        "bundle_schema_version",
        "bundle_version",
        "source_release_version",
        "source_release_manifest_sha256",
        "artifact_hashes",
    }
)
_AUTHORIZATION_ARTIFACT_KEYS = frozenset(
    {
        "model",
        "evaluation",
        "canonical_evidence",
        "dispositions",
        "release_manifest",
        "governed_release",
        "geography_release",
        "geography_contract",
        "geography_crosswalk",
        "state_adjustment",
    }
)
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
        "fit_support_policy",
        "head_prediction_features",
        "prediction_features",
        "scope_identity_role",
        "source_identity_role",
        "split_policy_version",
        "training_governance_controls",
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


def _cell_meets_public_disclosure_threshold(cell: Mapping[str, Any]) -> bool:
    """Return whether one aggregate cell has k-anonymous independent support."""

    row_count = cell.get("row_count")
    family_count = cell.get("family_count")
    if (
        isinstance(row_count, bool)
        or not isinstance(row_count, int)
        or row_count < 0
        or isinstance(family_count, bool)
        or not isinstance(family_count, int)
        or family_count < 0
    ):
        raise ValueError("model lookup cell has invalid disclosure counts")
    return (
        row_count >= PUBLIC_LOOKUP_MINIMUM_ROW_COUNT
        and family_count >= PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT
    )


_PUBLIC_BUCKET_OFFSETS = tuple(
    Decimal(value)
    for value in ("0.5", "0.25", "0.75", "0.125", "0.375", "0.625", "0.875")
)


def _public_bucket_width(partition: str) -> Decimal:
    """Return the governed coarsening width for one compatibility partition."""

    if partition == "crew_manhours_per_unit":
        return PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
    return PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH


def _coarsened_public_value(
    value: object,
    *,
    partition: str,
    private_target_values: frozenset[Decimal],
) -> float | None:
    """Coarsen an aggregate without reproducing any admitted private target.

    A deterministic sequence of interior dyadic points is tried inside the
    aggregate's governed bucket.  If every candidate occurs anywhere in the
    admitted private target population, the cell is omitted rather than
    publishing a contributor value.
    """

    if isinstance(value, bool):
        raise ValueError("model lookup cell has an invalid aggregate value")
    try:
        aggregate = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("model lookup cell has an invalid aggregate value") from exc
    if not aggregate.is_finite() or aggregate < 0:
        raise ValueError("model lookup cell has an invalid aggregate value")
    width = _public_bucket_width(partition)
    bucket_start = (
        aggregate / width
    ).to_integral_value(rounding=ROUND_FLOOR) * width
    for offset in _PUBLIC_BUCKET_OFFSETS:
        candidate = bucket_start + (width * offset)
        if candidate not in private_target_values:
            return float(candidate)
    return None


def _reconstructed_private_model(
    assets: Any,
) -> tuple[dict[str, object], frozenset[Decimal], pd.DataFrame]:
    """Rebuild model, dispositions, targets, and choices from retained evidence."""

    source_bytes = assets.private_source_bytes
    if (
        not isinstance(source_bytes, tuple)
        or len(source_bytes) != 7
        or not isinstance(source_bytes[1], bytes)
    ):
        raise ValueError(
            "public bundle construction requires retained canonical evidence bytes"
        )
    try:
        evidence = pd.read_csv(io.BytesIO(source_bytes[1]), dtype="string")
    except (OSError, ValueError) as exc:
        raise ValueError("retained canonical evidence is unreadable") from exc
    result = train_and_evaluate_unified_estimator(
        evidence,
        evidence_frame_sha256=assets.evidence_sha256,
    )
    candidate_core = {
        str(field): value
        for field, value in assets.model_payload.items()
        if field != "evidence_table"
    }
    if _stable_json_bytes(candidate_core) != _stable_json_bytes(
        result.model_artifact
    ):
        raise ValueError(
            "private model does not match deterministic reconstruction from "
            "retained admitted evidence"
        )
    reconstructed_dispositions = result.dispositions.to_csv(
        index=False,
        lineterminator="\n",
    ).encode("utf-8")
    if source_bytes[2] != reconstructed_dispositions:
        raise ValueError(
            "retained disposition ledger does not match deterministic governance "
            "reconstruction from canonical evidence"
        )
    try:
        retained_evaluation = json.loads(source_bytes[3].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("retained evaluation artifact is unreadable") from exc
    if not isinstance(retained_evaluation, Mapping):
        raise ValueError("retained evaluation artifact is malformed")
    retained_evaluation_core = {
        str(field): value
        for field, value in retained_evaluation.items()
        if field != "evidence_table"
    }
    if _stable_json_bytes(retained_evaluation_core) != _stable_json_bytes(
        result.evaluation_artifact
    ):
        raise ValueError(
            "retained evaluation artifact does not match deterministic "
            "reconstruction from canonical evidence"
        )
    evidence_lineage = assets.model_payload.get("evidence_table")
    if not isinstance(evidence_lineage, Mapping) or (
        evidence_lineage.get("sha256") != assets.evidence_sha256
        or evidence_lineage.get("row_count") != len(evidence)
    ):
        raise ValueError(
            "private model evidence lineage does not match retained evidence"
        )
    targets: set[Decimal] = set()
    for raw_value in result.admitted["target_value"]:
        try:
            target = Decimal(str(raw_value))
        except (InvalidOperation, ValueError) as exc:  # governed upstream
            raise ValueError("admitted private target is not numeric") from exc
        if not target.is_finite():
            raise ValueError("admitted private target is not finite")
        targets.add(target)
    admitted_ids = frozenset(
        result.admitted["evidence_record_id"].astype("string").tolist()
    )
    choices = build_governed_choices(
        evidence,
        result.model_artifact,
        admitted_evidence_ids=admitted_ids,
        head_policies=assets.head_policies,
        include_support_lineage=True,
    )
    return result.model_artifact, frozenset(targets), choices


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


def _validated_publication_authorization(
    assets: Any,
    source_release: Mapping[str, Any],
    record_bytes: bytes | None,
    expected_sha256: str | None,
) -> dict[str, str]:
    """Validate exact authorization-record bytes for the exact v2 inputs."""

    if not isinstance(record_bytes, bytes) or not expected_sha256:
        raise ValueError(
            "v2 public-bundle publication is blocked without an independently "
            "supplied authorization record's exact bytes and expected SHA-256"
        )
    expected_digest = str(expected_sha256).strip().casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("publication authorization trust anchor is not a SHA-256")
    actual_digest = _sha256_bytes(record_bytes)
    if actual_digest != expected_digest:
        raise ValueError(
            "publication authorization record does not match its independent "
            "trust anchor"
        )
    try:
        record = json.loads(record_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("publication authorization record is unreadable") from exc
    if not isinstance(record, Mapping):
        raise ValueError("publication authorization record must be a JSON object")
    if set(record) != _AUTHORIZATION_FIELDS:
        raise ValueError("publication authorization record fields are invalid")
    if record.get("schema_version") != PUBLICATION_AUTHORIZATION_VERSION:
        raise ValueError("publication authorization schema is unsupported")
    if record.get("decision") != "public_distribution_authorized":
        raise ValueError("publication authorization decision is not affirmative")
    for field in ("authorization_id", "reviewer_id"):
        value = str(record.get(field) or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}", value):
            raise ValueError(f"publication authorization has invalid {field}")
    reviewed_at = str(record.get("reviewed_at") or "").strip()
    try:
        timestamp = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("publication authorization timestamp is invalid") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("publication authorization timestamp must be timezone-aware")
    if record.get("bundle_schema_version") != PUBLIC_BUNDLE_VERSION:
        raise ValueError("publication authorization targets a different bundle schema")
    if record.get("bundle_version") != PUBLIC_BUNDLE_RELEASE_VERSION:
        raise ValueError("publication authorization targets a different bundle version")
    if record.get("source_release_version") != source_release.get("release_version"):
        raise ValueError("publication authorization targets a stale release version")
    if (
        record.get("source_release_manifest_sha256")
        != assets.release_manifest_sha256
    ):
        raise ValueError("publication authorization targets a stale release manifest")
    release_artifacts = source_release.get("artifacts")
    if not isinstance(release_artifacts, Mapping):
        raise ValueError("source release lacks artifact hashes")
    expected_artifacts = {
        "model": assets.model_sha256,
        "evaluation": assets.evaluation_sha256,
        "canonical_evidence": assets.evidence_sha256,
        "dispositions": assets.dispositions_sha256,
        "release_manifest": assets.release_manifest_sha256,
        "governed_release": assets.governed_release_sha256,
        "geography_release": assets.release_manifest_sha256,
        "geography_contract": assets.geography_identity_binding.contract_sha256,
        "geography_crosswalk": assets.geography_identity_binding.crosswalk_sha256,
        "state_adjustment": assets.state_multipliers_sha256,
    }
    artifact_hashes = record.get("artifact_hashes")
    if not isinstance(artifact_hashes, Mapping) or set(artifact_hashes) != (
        _AUTHORIZATION_ARTIFACT_KEYS
    ):
        raise ValueError("publication authorization artifact bindings are incomplete")
    if any(
        not re.fullmatch(r"[0-9a-f]{64}", str(digest or ""))
        for digest in artifact_hashes.values()
    ):
        raise ValueError("publication authorization contains an invalid artifact hash")
    if dict(artifact_hashes) != expected_artifacts:
        raise ValueError("publication authorization artifact bindings are stale")
    return {
        "authorization": PUBLICATION_AUTHORIZATION_SEMANTIC,
        "authorization_schema_version": PUBLICATION_AUTHORIZATION_VERSION,
        "authorization_id": str(record["authorization_id"]),
        "authorization_record_sha256": actual_digest,
        "authorization_recorded_at": reviewed_at,
    }


def _source_display_name(value: object) -> str:
    source = "" if value is None else str(value).strip().casefold()
    display = PUBLIC_SOURCE_DISPLAY_NAMES.get(source)
    if display is None:
        raise ValueError(f"source {source!r} lacks an approved public display name")
    return display


def _sanitized_public_identifier(kind: str, payload: Mapping[str, Any]) -> str:
    """Hash only fields already approved for public serialization."""

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    digest = hashlib.sha256(
        f"public-{kind}.v1|{serialized}".encode("utf-8")
    ).hexdigest()
    return f"public_{kind}:{digest}"


def _public_namespace_key(source_systems: list[object]) -> str:
    """Identify a public namespace solely by disclosed source display names."""

    displays = sorted({_source_display_name(source) for source in source_systems})
    if not displays:
        raise ValueError("public namespace lacks disclosed source lineage")
    return _sanitized_public_identifier("namespace", {"sources": displays})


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


def _public_model_payload(
    payload: Mapping[str, Any],
    *,
    private_target_values: frozenset[Decimal],
) -> dict[str, Any]:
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
            field: (
                0
                if field
                in {
                    "calibration_rows",
                    "family_count",
                    "leakage_group_count",
                    "prior_anchor_rows",
                    "row_count",
                    "source_count",
                    "supervised_rows",
                }
                else raw_status.get(field)
            )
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
            field: (
                0
                if field
                in {
                    "fit_family_count",
                    "fit_leakage_group_count",
                    "fit_row_count",
                    "fit_source_count",
                }
                else raw_head.get(field)
            )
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
            for cell in cells:
                if not isinstance(cell, Mapping) or not isinstance(
                    cell.get("key"), Mapping
                ):
                    raise ValueError("model lookup cell is malformed")
                if set(cell["key"]).difference(_PUBLIC_CELL_KEY_FIELDS):
                    raise ValueError("model lookup key has a non-allowlisted field")
            if level.get("name") not in PUBLIC_LOOKUP_PUBLISHED_LEVELS:
                continue
            expected_columns = [
                "governed_namespace_key",
                "work_action",
                "normalized_unit",
            ]
            if columns != expected_columns:
                raise ValueError("published lookup level has an unexpected grain")
            candidate_cells: list[dict[str, Any]] = []
            for cell in cells:
                if not _cell_meets_public_disclosure_threshold(cell):
                    continue
                public_value = _coarsened_public_value(
                    cell.get("weighted_median"),
                    partition=str(partition),
                    private_target_values=private_target_values,
                )
                if public_value is None:
                    continue
                sources = cell.get("source_systems")
                if not isinstance(sources, list):
                    raise ValueError("model lookup cell lacks source lineage")
                key = dict(cell["key"])
                key["governed_namespace_key"] = _public_namespace_key(sources)
                candidate_cells.append(
                    {
                        "family_count": cell.get("family_count"),
                        "key": key,
                        "row_count": cell.get("row_count"),
                        "source_count": cell.get("source_count"),
                        "source_systems": [
                            _source_display_name(source) for source in sources
                        ],
                        "weighted_median": public_value,
                    }
                )
            cells_by_public_key: dict[str, list[dict[str, Any]]] = {}
            for cell in candidate_cells:
                serialized_key = json.dumps(
                    cell["key"],
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                )
                cells_by_public_key.setdefault(serialized_key, []).append(cell)
            public_cells = sorted(
                [
                    group[0]
                    for group in cells_by_public_key.values()
                    if len(group) == 1
                ],
                key=lambda cell: json.dumps(
                    cell["key"], sort_keys=True, separators=(",", ":")
                ),
            )
            public_levels.append(
                {
                    "cells": public_cells,
                    "columns": list(columns),
                    "name": level.get("name"),
                }
            )
        if [level["name"] for level in public_levels] != list(
            PUBLIC_LOOKUP_PUBLISHED_LEVELS
        ):
            raise ValueError("model head lacks the governed non-overlapping level")
        head["known_units"] = sorted(
            {
                str(cell["key"]["normalized_unit"])
                for level in public_levels
                for cell in level["cells"]
            }
        )
        head["lookup_levels"] = public_levels
        public_heads[str(partition)] = head
    public["heads"] = public_heads
    return public


_PUBLIC_CHOICE_PROJECTION_FIELDS = tuple(
    sorted(
        PUBLIC_CHOICE_COLUMNS
        - {"controlled_scope_key", "controlled_scope_label"}
    )
)
_PUBLIC_CHOICE_CATALOG_ALIAS = (
    "public_catalog:"
    + hashlib.sha256(b"public-pricing-choice-catalog.v1").hexdigest()
)


def _public_scalar(value: object) -> Any:
    if value is None:
        return None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    return value.item() if hasattr(value, "item") else value


def _public_choice_label(record: Mapping[str, Any]) -> str:
    """Render a label only from the already-sanitized public projection."""

    def human(value: object) -> str:
        return str(value or "").replace("_", " ").strip().title()

    category = human(record.get("category_normalized")) or "Priced Scope"
    qualifiers = [
        human(record.get("work_action")),
        human(record.get("normalized_unit")),
    ]
    for field in ("finish_tier", "material_class"):
        value = human(record.get(field))
        if value and value.casefold() not in {"unknown", "unspecified"}:
            qualifiers.append(value)
    target = human(record.get("compatibility_partition"))
    source = str(record.get("source_system") or "Public benchmark")
    public_scope = str(record.get("canonical_scope_key") or "")
    reference = public_scope.rsplit(":", maxsplit=1)[-1][:8]
    return (
        f"{category} — {' · '.join(value for value in qualifiers if value)}"
        f" · {target} [{source}] · Ref {reference}"
    )


def _public_choice_records(
    choices: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Suppress unsafe projections and serialize only k-supported choices."""

    missing = PUBLIC_CHOICE_COLUMNS.difference(choices.columns)
    if missing:
        raise ValueError(f"governed choices are missing fields: {sorted(missing)}")
    support_fields = {"evidence_record_id", "evidence_family_id"}
    missing_support = support_fields.difference(choices.columns)
    if missing_support:
        raise ValueError(
            "governed choices lack disclosure support lineage: "
            f"{sorted(missing_support)}"
        )
    forbidden = (
        FORBIDDEN_PUBLIC_CHOICE_COLUMNS - support_fields
    ).intersection(choices.columns)
    if forbidden:
        raise ValueError(f"governed choices expose forbidden fields: {sorted(forbidden)}")
    public = choices.loc[:, sorted(PUBLIC_CHOICE_COLUMNS)].copy()
    public["source_system"] = choices["source_system"].map(_source_display_name)
    public["source_role"] = [
        _PUBLIC_SOURCE_ROLES.get(str(value).strip())
        for value in choices["source_role"]
    ]
    if public["source_role"].isna().any():
        raise ValueError("governed choice has a non-allowlisted public source role")
    public["scope_namespace"] = [
        _public_namespace_key([source]) for source in choices["source_system"]
    ]
    public["source_scope_key"] = None
    public["scope_catalog_version"] = _PUBLIC_CHOICE_CATALOG_ALIAS
    public["description_normalized"] = None
    scope_identity_fields = (
        "category_normalized",
        "compatibility_partition",
        "currency",
        "finish_tier",
        "material_class",
        "normalized_unit",
        "scope_namespace",
        "source_role",
        "source_system",
        "target_kind",
        "work_action",
    )
    public_scope_keys = []
    for _, row in public.iterrows():
        identity = {
            field: _public_scalar(row.get(field))
            for field in scope_identity_fields
        }
        public_scope_keys.append(_sanitized_public_identifier("scope", identity))
    public["canonical_scope_key"] = public_scope_keys
    public["scope_id"] = public_scope_keys

    grouped: dict[str, dict[str, Any]] = {}
    for index, public_row in public.iterrows():
        projection = {
            field: _public_scalar(public_row.get(field))
            for field in _PUBLIC_CHOICE_PROJECTION_FIELDS
        }
        serialized = json.dumps(
            projection,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        support = grouped.setdefault(
            serialized,
            {"projection": projection, "rows": set(), "families": set()},
        )
        evidence_id = str(choices.at[index, "evidence_record_id"] or "").strip()
        family_id = str(choices.at[index, "evidence_family_id"] or "").strip()
        if not evidence_id or not family_id:
            raise ValueError("governed choice has incomplete disclosure lineage")
        support["rows"].add(evidence_id)
        support["families"].add(family_id)

    records: list[dict[str, Any]] = []
    for serialized, support in grouped.items():
        if (
            len(support["rows"]) < PUBLIC_CHOICE_MINIMUM_ROW_COUNT
            or len(support["families"]) < PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT
        ):
            continue
        record = dict(support["projection"])
        record["controlled_scope_key"] = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()
        record["controlled_scope_label"] = _public_choice_label(record)
        records.append(record)
    if not records:
        raise ValueError(
            "public bundle has no choice meeting the exact-projection "
            "disclosure threshold"
        )
    return sorted(
        records,
        key=lambda row: (
            str(row.get("compatibility_partition") or ""),
            str(row.get("controlled_scope_label") or ""),
            str(row.get("controlled_scope_key") or ""),
            str(row.get("normalized_unit") or ""),
        ),
    )


def _choices_with_disclosed_fallback(
    choices: list[dict[str, Any]],
    *,
    public_model: Mapping[str, Any],
    public_policies: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Omit choices that cannot reach a disclosure-safe lookup cell."""

    adapter = UnifiedPricingServingAdapter(
        public_model,
        head_policies=public_policies,
        serving_mode=INTERNAL_RESEARCH,
    )
    disclosed: list[dict[str, Any]] = []
    for choice in choices:
        response = adapter.estimate(
            request_from_choice(pd.Series(choice), quantity=1.0),
            serving_mode=INTERNAL_RESEARCH,
        )
        if response.status == "estimated":
            disclosed.append(choice)
    if not disclosed:
        raise ValueError(
            "public bundle has no choice with a disclosure-safe lookup fallback"
        )
    return disclosed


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


def build_payloads_from_assets(
    assets: Any,
    *,
    publication_authorization_bytes: bytes | None = None,
    expected_authorization_sha256: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return public payloads after binding exact authorization-record bytes."""

    assets = revalidate_calculator_assets_for_publication(assets)
    source_release = assets.release_payload
    if not isinstance(source_release, Mapping):
        raise ValueError(
            "public bundle construction requires the retained validated "
            "release payload"
        )
    authorization = _validated_publication_authorization(
        assets,
        source_release,
        publication_authorization_bytes,
        expected_authorization_sha256,
    )
    # Validate the candidate's public allowlist before reconstruction so that
    # malformed/private fields get a specific diagnostic.  Its numeric output
    # is discarded; only the evidence-reconstructed model can be published.
    _public_model_payload(
        assets.model_payload,
        private_target_values=frozenset(),
    )
    reconstructed_model, private_target_values, reconstructed_choices = (
        _reconstructed_private_model(assets)
    )
    choices = _public_choice_records(reconstructed_choices)
    public_model = _public_model_payload(
        reconstructed_model,
        private_target_values=private_target_values,
    )
    public_policies = _public_policy_records(assets.head_policies)
    disclosed_cell_count = sum(
        len(level["cells"])
        for head in public_model["heads"].values()
        for level in head["lookup_levels"]
    )
    if disclosed_cell_count < 1:
        raise ValueError(
            "public bundle has no lookup cell meeting the disclosure threshold"
        )
    choices = _choices_with_disclosed_fallback(
        choices,
        public_model=public_model,
        public_policies=public_policies,
    )
    bundle: dict[str, Any] = {
        "schema_version": PUBLIC_BUNDLE_VERSION,
        "bundle_version": PUBLIC_BUNDLE_RELEASE_VERSION,
        "generator_version": GENERATOR_VERSION,
        "effective_at": EFFECTIVE_AT,
        "disclosure_policy": {
            "schema_version": "public-pricing-lookup-disclosure-policy.v1",
            "policy_version": PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION,
            "minimum_row_count": PUBLIC_LOOKUP_MINIMUM_ROW_COUNT,
            "minimum_family_count": PUBLIC_LOOKUP_MINIMUM_FAMILY_COUNT,
            "singleton_cells_allowed": False,
            "suppression_method": "omit_cell_before_bundle_serialization",
            "published_lookup_levels": list(PUBLIC_LOOKUP_PUBLISHED_LEVELS),
            "complementary_suppression_policy": (
                PUBLIC_LOOKUP_COMPLEMENTARY_SUPPRESSION_POLICY
            ),
            "aggregate_head_support_counts": "redacted_to_zero",
            "choice_policy_version": PUBLIC_CHOICE_DISCLOSURE_POLICY_VERSION,
            "choice_minimum_row_count": PUBLIC_CHOICE_MINIMUM_ROW_COUNT,
            "choice_minimum_family_count": PUBLIC_CHOICE_MINIMUM_FAMILY_COUNT,
            "singleton_choice_projections_allowed": False,
            "choice_suppression_method": (
                "omit_projection_before_bundle_serialization"
            ),
            "choice_description_policy": PUBLIC_CHOICE_DESCRIPTION_POLICY,
            "choice_identifier_policy": PUBLIC_CHOICE_IDENTIFIER_POLICY,
            "choice_projection_fields": list(_PUBLIC_CHOICE_PROJECTION_FIELDS),
            "choices_without_disclosed_fallback": "omit",
            "value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
            "monetary_bucket_width": str(PUBLIC_LOOKUP_MONETARY_BUCKET_WIDTH),
            "labor_productivity_bucket_width": str(
                PUBLIC_LOOKUP_PRODUCTIVITY_BUCKET_WIDTH
            ),
            "candidate_offsets": [str(value) for value in _PUBLIC_BUCKET_OFFSETS],
            "collision_policy": "omit_cell_if_all_bucket_candidates_collide",
            "private_target_value_reproduction_allowed": False,
        },
        "publication": {
            **authorization,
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
            "state_adjustment_applied_after_model_lookup": False,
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
            "evaluation_sha256": assets.evaluation_sha256,
            "canonical_evidence_sha256": assets.evidence_sha256,
            "dispositions_sha256": assets.dispositions_sha256,
            "release_manifest_sha256": assets.release_manifest_sha256,
            "governed_release_sha256": assets.governed_release_sha256,
            "geography_release_sha256": assets.release_manifest_sha256,
            "geography_contract_sha256": (
                assets.geography_identity_binding.contract_sha256
            ),
            "geography_crosswalk_sha256": (
                assets.geography_identity_binding.crosswalk_sha256
            ),
            "state_multipliers_sha256": assets.state_multipliers_sha256,
            "governance_policy_sha256": assets.governance_policy_sha256,
            "public_bundle_contract_sha256": _sha256_bytes(
                DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH.read_bytes()
            ),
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
        "model": public_model,
        "head_serving_policies": public_policies,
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
            **authorization,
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
            "source_evaluation_sha256": assets.evaluation_sha256,
            "source_release_manifest_sha256": assets.release_manifest_sha256,
            "governed_release_sha256": assets.governed_release_sha256,
            "geography_release_sha256": assets.release_manifest_sha256,
            "geography_contract_sha256": (
                assets.geography_identity_binding.contract_sha256
            ),
            "geography_crosswalk_sha256": (
                assets.geography_identity_binding.crosswalk_sha256
            ),
            "fit_support_policy_version": public_model[
                "fit_support_policy"
            ]["version"],
            "training_governance_policy_version": public_model[
                "training_governance_controls"
            ]["governance_policy_version"],
            "governance_policy_sha256": assets.governance_policy_sha256,
            "public_bundle_contract_sha256": _sha256_bytes(
                DEFAULT_PUBLIC_BUNDLE_CONTRACT_PATH.read_bytes()
            ),
            "disclosure_policy_version": (
                PUBLIC_LOOKUP_DISCLOSURE_POLICY_VERSION
            ),
            "value_policy_version": PUBLIC_LOOKUP_VALUE_POLICY_VERSION,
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
            "applied_after_model_lookup": False,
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


def build_payloads(
    *,
    authorization_record: Path | None = None,
    expected_authorization_sha256: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return payloads only after an independently anchored authorization."""

    authorization_bytes = verified_authorization_record_bytes(
        authorization_record, expected_authorization_sha256
    )
    return build_payloads_from_assets(
        load_calculator_assets(),
        publication_authorization_bytes=authorization_bytes,
        expected_authorization_sha256=expected_authorization_sha256,
    )


def verified_authorization_record_bytes(
    authorization_record: Path | None,
    expected_authorization_sha256: str | None,
) -> bytes:
    """Return exact record bytes only when their portable SHA-256 matches."""

    if authorization_record is None or not authorization_record.is_file():
        raise ValueError(
            "v2 public-bundle publication is blocked without an authorization record"
        )
    expected_digest = str(expected_authorization_sha256 or "").strip().casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("publication authorization trust anchor is not a SHA-256")
    try:
        authorization_bytes = authorization_record.read_bytes()
    except OSError as exc:
        raise ValueError("publication authorization record is unreadable") from exc
    if _sha256_bytes(authorization_bytes) != expected_digest:
        raise ValueError(
            "publication authorization record does not match its independent "
            "trust anchor"
        )
    return authorization_bytes


def _write_or_check(path: Path, payload: bytes, *, check: bool, overwrite: bool) -> None:
    if check:
        if not path.is_file() or path.read_bytes() != payload:
            raise SystemExit(f"generated public artifact is stale: {path}")
        return
    if path.exists() and not overwrite:
        raise SystemExit(f"refusing to overwrite existing public artifact: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, default=DEFAULT_PUBLIC_BUNDLE_PATH)
    parser.add_argument(
        "--manifest", type=Path, default=DEFAULT_PUBLIC_BUNDLE_MANIFEST_PATH
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--verify-authorization-only", action="store_true")
    parser.add_argument("--authorization-record", type=Path)
    parser.add_argument("--authorization-record-sha256")
    args = parser.parse_args(argv)
    if args.check and args.overwrite:
        parser.error("--check and --overwrite are mutually exclusive")
    if args.verify_authorization_only and (args.check or args.overwrite):
        parser.error(
            "--verify-authorization-only cannot be combined with --check or "
            "--overwrite"
        )
    if args.verify_authorization_only:
        try:
            verified_authorization_record_bytes(
                args.authorization_record,
                args.authorization_record_sha256,
            )
        except ValueError as exc:
            raise SystemExit(f"authorization verification BLOCKED: {exc}") from exc
        print("publication authorization exact-byte SHA-256 verified")
        return 0
    try:
        bundle, manifest = build_payloads(
            authorization_record=args.authorization_record,
            expected_authorization_sha256=args.authorization_record_sha256,
        )
    except ValueError as exc:
        raise SystemExit(f"public bundle BLOCKED: {exc}") from exc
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

"""Canonical, source-aware pricing evidence for the governed estimator.

This module unifies the four RealBooks-authorized pricing lanes without erasing
their financial meaning or grain:

* Insurance 2026 Q2 is authoritative costbook unit/component truth;
* Faster Freedom is an approved investor-planning prior;
* K5 is first-party historical billing evidence at transaction-total grain; and
* ``RehabCalculationItem.typical_cost`` is a RealBooks system allowance.

The output is deliberately long-form.  One source row can emit several target
records (for example an Insurance lump sum plus material and labor components),
but every input row emits at least one record.  ``compatibility_partition`` is
the firewall that lets one target-aware estimator artifact consume all
compatible evidence without pooling incompatible targets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from realbooks_cost_model.integration.realbooks_rehab import (
    CanonicalRealBooksRehabExport,
    DispositionStatus,
    RehabIngestionResult,
    RealBooksRehabAdapter,
    ScopePropertyCrosswalk,
    load_rehab_export,
    load_scope_property_crosswalk,
)


CONTRACT_VERSION = "canonical-pricing-evidence.v1"
BUILDER_VERSION = "canonical-pricing-evidence-builder.v1"
SOURCE_INPUT_MANIFEST_VERSION = "unified-pricing-source-inputs.v1"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MACHINE_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/training/canonical_pricing_evidence.v1.json"
)

SOURCE_INSURANCE = "insurance_2026_q2"
SOURCE_FASTER_FREEDOM = "faster_freedom"
SOURCE_K5 = "k5"
SOURCE_REALBOOKS = "realbooks"
K5_SOURCE_VERSION = "canonical-expense-transactions.local-v1"
KNOWN_SOURCES = frozenset(
    {SOURCE_INSURANCE, SOURCE_FASTER_FREEDOM, SOURCE_K5, SOURCE_REALBOOKS}
)

COMPATIBLE = "compatible"
QUARANTINED = "quarantined"
INCOMPATIBLE = "incompatible"
COMPATIBILITY_STATUSES = frozenset({COMPATIBLE, QUARANTINED, INCOMPATIBLE})

SUPERVISED_TARGET = "supervised_target"
CALIBRATION_TARGET = "calibration_target"
PRIOR_ANCHOR = "prior_anchor"
EXCLUDED = "excluded"
ESTIMATOR_USES = frozenset(
    {SUPERVISED_TARGET, CALIBRATION_TARGET, PRIOR_ANCHOR, EXCLUDED}
)

CANONICAL_EVIDENCE_COLUMNS = (
    "contract_version",
    "evidence_record_id",
    "source_record_id",
    "source_system",
    "source_version",
    "source_role",
    "authority",
    "financial_stage",
    "pricing_basis",
    "cost_inclusion",
    "target_kind",
    "compatibility_partition",
    "source_basis_value",
    "raw_target_value",
    "raw_target_value_unit",
    "target_value",
    "target_value_unit",
    "price_adjustment_status",
    "price_adjustment_factor",
    "price_adjustment_version",
    "price_adjustment_method",
    "rounding_policy",
    "rounding_increment",
    "scope_bridge_status",
    "scope_bridge_version",
    "scope_bridge_method",
    "currency",
    "scope_id",
    "scope_namespace",
    "scope_catalog_version",
    "source_scope_key",
    "canonical_scope_key",
    "native_scope_status",
    "native_scope_approval_semantic",
    "prior_eligibility_scope",
    "eligible_for_cross_source_scope_pooling",
    "category_normalized",
    "description_normalized",
    "work_action",
    "adjustment_semantic",
    "raw_unit",
    "normalized_unit",
    "quantity",
    "finish_tier",
    "material_class",
    "crew_code",
    "crew_trade",
    "country",
    "state",
    "county",
    "zip_code",
    "metro_area",
    "region_id",
    "geography_label",
    "geography_precision",
    "eligible_for_geographic_effect",
    "evidence_family_id",
    "leakage_group_id",
    "identity_conflict_group_id",
    "estimator_use",
    "training_eligible",
    "evaluation_eligible",
    "estimator_eligible",
    "compatibility_status",
    "reason_codes",
    "effective_period",
    "source_artifact_sha256",
    "upstream_source_artifact_sha256",
    "source_locator",
    "raw_disposition",
)

_INSURANCE_TARGETS: tuple[tuple[str, str, str], ...] = (
    ("unit_cost", "normalized_unit_cost", "base_unit_cost"),
    ("material_unit_cost", "material_cost_per_unit", "material_unit_cost"),
    ("labor_unit_cost", "labor_cost_per_unit", "labor_unit_cost"),
    ("equipment_unit_cost", "equipment_cost_per_unit", "equipment_unit_cost"),
    ("manhours_per_unit", "manhours_per_unit", "crew_manhours_per_unit"),
    ("embedded_crew_rate", "embedded_hourly_rate", "crew_hourly_rate"),
)

_UNIT_ALIASES = {
    "ea": "each",
    "each": "each",
    "unit": "each",
    "opening": "opening",
    "sf": "square_foot",
    "sqft": "square_foot",
    "square foot": "square_foot",
    "square_foot": "square_foot",
    "lf": "linear_foot",
    "linear foot": "linear_foot",
    "linear_foot": "linear_foot",
    "cy": "cubic_yard",
    "cubic yard": "cubic_yard",
    "cubic_yard": "cubic_yard",
    "job": "job",
    "total project": "total_project",
    "total_project": "total_project",
    "day": "day",
    "hour": "hour",
}


class CanonicalEvidenceError(ValueError):
    """Raised when evidence cannot satisfy the canonical contract."""


class RequiredPricingSourceMissing(FileNotFoundError):
    """Raised with a clean message when a required private input is absent."""


@dataclass(frozen=True)
class SourceStatus:
    """Availability and row coverage for one requested evidence source."""

    source_system: str
    status: str
    source_path: str | None
    source_row_count: int
    evidence_record_count: int
    detail: str


@dataclass(frozen=True)
class CanonicalEvidenceBuildResult:
    """Canonical evidence and deterministic coverage/audit metadata."""

    evidence: pd.DataFrame
    source_statuses: tuple[SourceStatus, ...]
    summary: Mapping[str, Any]


def sha256_file(path: str | Path) -> str:
    """Return the SHA-256 digest of one source artifact."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_source_input_manifest(path: str | Path) -> Mapping[str, Any]:
    """Load the governed immediate-source fingerprint manifest.

    The manifest contains only privacy-safe counts, schema identifiers, and
    digests.  It is the admission boundary for local/private source artifacts:
    a caller may substitute a path, but never different bytes under the same
    governed release version.
    """

    manifest_path = Path(path)
    if not manifest_path.is_file():
        raise RequiredPricingSourceMissing(
            f"governed pricing source-input manifest is missing: {manifest_path}"
        )
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CanonicalEvidenceError(
            f"governed pricing source-input manifest is unreadable: {manifest_path}"
        ) from exc
    if not isinstance(payload, dict):
        raise CanonicalEvidenceError("pricing source-input manifest root must be an object")
    if payload.get("schema_version") != SOURCE_INPUT_MANIFEST_VERSION:
        raise CanonicalEvidenceError(
            "unsupported pricing source-input manifest schema: "
            f"{payload.get('schema_version')!r}"
        )
    sources = payload.get("sources")
    if not isinstance(sources, dict) or set(sources) != set(KNOWN_SOURCES):
        raise CanonicalEvidenceError(
            "pricing source-input manifest must declare exactly the four governed sources"
        )
    for source_system, entry in sources.items():
        if not isinstance(entry, Mapping) or not isinstance(entry.get("required"), bool):
            raise CanonicalEvidenceError(
                "pricing source-input manifest must declare a boolean required flag "
                f"for {source_system}"
            )
    return payload


def _manifest_required_sources(manifest: Mapping[str, Any]) -> frozenset[str]:
    sources = manifest.get("sources")
    if not isinstance(sources, Mapping):
        raise CanonicalEvidenceError("pricing source-input manifest lacks sources")
    return frozenset(
        str(source_system)
        for source_system, entry in sources.items()
        if isinstance(entry, Mapping) and entry.get("required") is True
    )


def _validate_source_input_artifact(
    manifest: Mapping[str, Any],
    *,
    source_system: str,
    path: Path,
    sha256: str,
    row_count: int,
    column_count: int | None,
) -> None:
    """Fail closed when a present artifact differs from its governed entry."""

    sources = manifest.get("sources")
    entry = sources.get(source_system) if isinstance(sources, Mapping) else None
    artifact = entry.get("artifact") if isinstance(entry, Mapping) else None
    if not isinstance(artifact, Mapping):
        raise CanonicalEvidenceError(
            f"source-input manifest has no artifact contract for {source_system}"
        )
    expected_hash = str(artifact.get("sha256") or "").casefold()
    if sha256.casefold() != expected_hash:
        raise CanonicalEvidenceError(
            f"{source_system} artifact SHA-256 mismatch for {path}; "
            f"expected {expected_hash}, got {sha256.casefold()}"
        )
    expected_rows = artifact.get("row_count")
    if isinstance(expected_rows, bool) or not isinstance(expected_rows, int):
        raise CanonicalEvidenceError(
            f"source-input manifest row_count is invalid for {source_system}"
        )
    if row_count != expected_rows:
        raise CanonicalEvidenceError(
            f"{source_system} row count mismatch: expected {expected_rows}, got {row_count}"
        )
    expected_columns = artifact.get("column_count")
    if expected_columns is not None:
        if isinstance(expected_columns, bool) or not isinstance(expected_columns, int):
            raise CanonicalEvidenceError(
                f"source-input manifest column_count is invalid for {source_system}"
            )
        if column_count != expected_columns:
            raise CanonicalEvidenceError(
                f"{source_system} column count mismatch: expected "
                f"{expected_columns}, got {column_count}"
            )


def _dataframe_sha256(frame: pd.DataFrame) -> str:
    payload = frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _stable_id(prefix: str, *parts: object) -> str:
    payload = json.dumps(
        [_text_or_none(value) for value in parts],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f"{prefix}_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"


def _text_or_none(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if value is pd.NA:
        return None
    text = str(value).strip()
    return text or None


def _decimal_or_none(value: object) -> Decimal | None:
    text = _text_or_none(value)
    if text is None:
        return None
    try:
        result = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            return False
        return bool(value)
    return (_text_or_none(value) or "").casefold() in {"1", "true", "yes", "y"}


def _normalized_unit(value: object) -> str | None:
    text = _text_or_none(value)
    if text is None:
        return None
    token = " ".join(text.casefold().replace("-", " ").split())
    return _UNIT_ALIASES.get(token, token.replace(" ", "_"))


def _reason_list(value: object) -> list[str]:
    text = _text_or_none(value)
    if text is None:
        return []
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, list):
        return sorted({_text_or_none(item) for item in decoded} - {None})  # type: ignore[arg-type]
    separators = ("|", ";")
    values = [text]
    for separator in separators:
        values = [part for item in values for part in item.split(separator)]
    return sorted({item.strip() for item in values if item.strip()})


def _json_reasons(reasons: Iterable[str]) -> str:
    return json.dumps(sorted({reason for reason in reasons if reason}), separators=(",", ":"))


def _target_value_unit(target_kind: str, normalized_unit: str | None) -> str:
    denominator = normalized_unit or "unresolved_unit"
    if target_kind == "manhours_per_unit":
        return f"hour/{denominator}"
    if target_kind == "embedded_crew_rate":
        return "USD/hour"
    if target_kind == "transaction_total":
        return "USD/transaction"
    if target_kind == "line_item_total":
        return "USD/line_item"
    if target_kind == "system_allowance":
        return f"USD/{denominator}"
    return f"USD/{denominator}"


def _base_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {column: None for column in CANONICAL_EVIDENCE_COLUMNS}
    record.update(
        {
            "contract_version": CONTRACT_VERSION,
            "country": "US",
            "eligible_for_geographic_effect": False,
            "eligible_for_cross_source_scope_pooling": False,
            "training_eligible": False,
            "evaluation_eligible": False,
            "estimator_eligible": False,
            "estimator_use": EXCLUDED,
            "compatibility_status": INCOMPATIBLE,
            "reason_codes": _json_reasons(["unclassified"]),
        }
    )
    record.update(overrides)
    return record


def _scope_key(
    namespace: object, catalog_version: object, scope_id: object
) -> str | None:
    parts = tuple(_text_or_none(value) for value in (namespace, catalog_version, scope_id))
    if any(part is None for part in parts):
        return None
    return ":".join(parts)  # type: ignore[arg-type]


def adapt_insurance_evidence(
    frame: pd.DataFrame,
    *,
    source_artifact_sha256: str | None = None,
) -> pd.DataFrame:
    """Explode Insurance rows into governed unit/component evidence targets."""

    required = {
        "source_record_id",
        "source_role",
        "currency",
        "category_normalized",
        "description_normalized",
        "normalized_unit",
        "training_eligible",
        "row_disposition",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise CanonicalEvidenceError(f"Insurance evidence missing columns: {missing}")

    records: list[dict[str, object]] = []
    for row in frame.to_dict(orient="records"):
        source_record_id = _text_or_none(row.get("source_record_id"))
        if source_record_id is None:
            raise CanonicalEvidenceError("Insurance source_record_id cannot be missing")
        upstream_source_hash = (
            _text_or_none(row.get("source_artifact_sha256"))
            or _text_or_none(row.get("source_file_sha256"))
        )
        # The immediate artifact is the validated, deterministic adapter CSV.
        # The workbook digest remains separately available as upstream lineage.
        source_hash = source_artifact_sha256 or upstream_source_hash
        normalized_unit = _normalized_unit(row.get("normalized_unit"))
        scope_id = _text_or_none(row.get("scope_id"))
        scope_namespace = "insurance_controlled_taxonomy"
        scope_catalog_version = _text_or_none(row.get("costbook_version"))
        raw_disposition = (_text_or_none(row.get("row_disposition")) or "quarantine").casefold()
        source_eligible = _bool(row.get("training_eligible"))
        inherited_reasons = _reason_list(row.get("reason_codes"))
        adjustment_semantic = _text_or_none(row.get("adjustment_semantic")) or "none"
        base_value = _decimal_or_none(
            row.get("normalized_unit_cost", row.get("lump_sum_cost"))
        )

        emitted = 0
        for target_kind, source_column, default_partition in _INSURANCE_TARGETS:
            value = base_value if target_kind == "unit_cost" else _decimal_or_none(row.get(source_column))
            # A missing component is absence of that target, not a second copy of
            # the source-row quarantine.  The primary unit-cost record below
            # still guarantees complete source-row coverage.
            if target_kind != "unit_cost" and value is None:
                continue

            actual_kind = target_kind
            partition = default_partition
            if target_kind == "unit_cost" and (
                (value is not None and value < 0)
                or adjustment_semantic.casefold()
                in {"deduction", "credit", "deduction_or_credit", "negative_adjustment"}
            ):
                actual_kind = "adjustment_unit_cost"
                partition = "adjustment_unit_cost"

            reasons = list(inherited_reasons)
            compatible = source_eligible
            status = COMPATIBLE if compatible else QUARANTINED
            if raw_disposition not in {"training", "admitted"}:
                compatible = False
                status = QUARANTINED
            if value is None:
                compatible = False
                status = QUARANTINED
                reasons.append("missing_target_value")
            elif actual_kind != "adjustment_unit_cost" and value < 0:
                compatible = False
                status = QUARANTINED
                reasons.append("unclassified_negative_target")
            if normalized_unit is None:
                compatible = False
                status = QUARANTINED
                reasons.append("unresolved_unit")
            if _text_or_none(row.get("identity_conflict_group_id")) is not None:
                compatible = False
                status = QUARANTINED
                reasons.append("unresolved_identity_conflict")
            if (_text_or_none(row.get("currency")) or "").upper() != "USD":
                compatible = False
                status = INCOMPATIBLE
                reasons.append("unsupported_currency")
            if compatible:
                reasons = [f"compatible_insurance_{actual_kind}"]
            elif not reasons:
                reasons = ["source_row_not_training_eligible"]

            family = (
                _text_or_none(row.get("duplicate_family_id"))
                or _stable_id(
                    "family",
                    SOURCE_INSURANCE,
                    row.get("category_normalized"),
                    row.get("description_normalized"),
                )
            )
            conflict = _text_or_none(row.get("identity_conflict_group_id"))
            leakage = conflict or family
            locator = ":".join(
                part
                for part in (
                    _text_or_none(row.get("source_sheet")),
                    _text_or_none(row.get("source_excel_row")),
                )
                if part is not None
            )
            record = _base_record(
                evidence_record_id=_stable_id("evidence", source_record_id, actual_kind),
                source_record_id=source_record_id,
                source_system=SOURCE_INSURANCE,
                source_version=_text_or_none(row.get("costbook_version")),
                source_role=_text_or_none(row.get("source_role")),
                authority=_text_or_none(row.get("authority"))
                or _text_or_none(row.get("source_authority")),
                financial_stage="approved_costbook_unit_and_component_cost",
                pricing_basis="authoritative_source_unit",
                cost_inclusion="componentized_or_lump_sum_costbook",
                target_kind=actual_kind,
                compatibility_partition=partition,
                source_basis_value=value,
                raw_target_value=value,
                raw_target_value_unit=_target_value_unit(actual_kind, normalized_unit),
                target_value=value,
                target_value_unit=_target_value_unit(actual_kind, normalized_unit),
                price_adjustment_status="not_applicable_current_costbook",
                price_adjustment_factor=Decimal("1"),
                price_adjustment_version="not_applicable",
                price_adjustment_method="not_applicable",
                rounding_policy="source_costbook_precision",
                rounding_increment=None,
                scope_bridge_status=_text_or_none(row.get("taxonomy_mapping_status")),
                scope_bridge_version=_text_or_none(row.get("taxonomy_mapping_method")),
                scope_bridge_method=_text_or_none(row.get("taxonomy_mapping_method")),
                currency=(_text_or_none(row.get("currency")) or "USD").upper(),
                scope_id=scope_id,
                scope_namespace=scope_namespace,
                scope_catalog_version=scope_catalog_version,
                source_scope_key=_scope_key(
                    scope_namespace, scope_catalog_version, scope_id
                ),
                canonical_scope_key=None,
                native_scope_status=(
                    "approved"
                    if "approved"
                    in (_text_or_none(row.get("taxonomy_mapping_status")) or "").casefold()
                    else "unresolved"
                ),
                native_scope_approval_semantic="insurance_namespace_only",
                prior_eligibility_scope=None,
                eligible_for_cross_source_scope_pooling=False,
                category_normalized=_text_or_none(row.get("category_normalized")),
                description_normalized=_text_or_none(row.get("description_normalized")),
                work_action=_text_or_none(row.get("work_action")),
                adjustment_semantic=adjustment_semantic,
                raw_unit=_text_or_none(row.get("raw_unit"))
                or _text_or_none(row.get("raw_unit_token")),
                normalized_unit=normalized_unit,
                quantity=Decimal("1") if normalized_unit is not None else None,
                finish_tier=_text_or_none(row.get("finish_tier")),
                material_class=_text_or_none(row.get("material_class")),
                crew_code=_text_or_none(row.get("crew_code")),
                crew_trade=_text_or_none(row.get("crew_trade")),
                country=None,
                geography_label=_text_or_none(row.get("geography")),
                geography_precision=_text_or_none(row.get("geography_precision")) or "unknown",
                eligible_for_geographic_effect=False,
                evidence_family_id=family,
                leakage_group_id=leakage,
                identity_conflict_group_id=conflict,
                estimator_use=SUPERVISED_TARGET if compatible else EXCLUDED,
                training_eligible=compatible,
                evaluation_eligible=compatible,
                estimator_eligible=compatible,
                compatibility_status=status,
                reason_codes=_json_reasons(reasons),
                effective_period=_text_or_none(row.get("effective_period")),
                source_artifact_sha256=source_hash,
                upstream_source_artifact_sha256=(
                    upstream_source_hash
                    if upstream_source_hash != source_hash
                    else None
                ),
                source_locator=locator or None,
                raw_disposition=raw_disposition,
            )
            records.append(record)
            emitted += 1
        if emitted == 0:  # pragma: no cover - primary target always emits
            raise AssertionError("Insurance source row emitted no evidence record")
    return _records_frame(records)


def adapt_faster_freedom_evidence(
    frame: pd.DataFrame,
    *,
    source_artifact_sha256: str | None = None,
) -> pd.DataFrame:
    """Adapt the Faster Freedom catalog as governed prior anchors."""

    required = {
        "scope_id",
        "category",
        "scope_name",
        "work_action",
        "unit",
        "static_unit_cost",
        "source_role",
        "currency",
        "active",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise CanonicalEvidenceError(f"Faster Freedom evidence missing columns: {missing}")

    records: list[dict[str, object]] = []
    for row_number, row in enumerate(frame.to_dict(orient="records"), start=2):
        scope_id = _text_or_none(row.get("scope_id"))
        source_record_id = f"faster_freedom:{scope_id or row_number}"
        unit = _normalized_unit(row.get("unit"))
        original_basis_value = _first_decimal(
            row.get("original_basis_price"), row.get("static_unit_cost")
        )
        basis_quantity = _decimal_or_none(row.get("basis_quantity")) or Decimal("1")
        computed_raw_value = (
            original_basis_value / basis_quantity
            if original_basis_value is not None and basis_quantity > 0
            else None
        )
        raw_value = _first_decimal(
            row.get("original_normalized_unit_cost"), computed_raw_value
        )
        adjusted_value = _first_decimal(
            row.get("cpi_adjusted_unit_cost"), row.get("adjusted_unit_cost")
        )
        adjustment_status = (
            _text_or_none(
                row.get("cpi_adjustment_status", row.get("price_adjustment_status"))
            )
            or "missing"
        ).casefold()
        native_scope_status = (
            _text_or_none(row.get("native_scope_status")) or "missing"
        ).casefold()
        bridge_status = (
            _text_or_none(row.get("scope_bridge_status")) or "missing"
        ).casefold()
        approved_adjustment = adjustment_status in {
            "approved",
            "applied_and_approved",
            "cpi_adjusted_approved",
            "current_no_adjustment_required",
        }
        approved_native_scope = native_scope_status in {"approved", "governed_approved"}
        eligible_as_prior = _bool(row.get("eligible_as_prior"))
        value = adjusted_value if approved_adjustment else raw_value
        currency = (_text_or_none(row.get("currency")) or "").upper()
        active = _bool(row.get("active"))
        reasons: list[str] = []
        compatible = True
        status = COMPATIBLE
        if not active:
            compatible = False
            status = INCOMPATIBLE
            reasons.append("inactive_catalog_row")
        if scope_id is None:
            compatible = False
            status = QUARANTINED
            reasons.append("missing_scope_id")
        if unit is None:
            compatible = False
            status = QUARANTINED
            reasons.append("unresolved_unit")
        if value is None or value <= 0:
            compatible = False
            status = QUARANTINED
            reasons.append("nonpositive_or_missing_prior_value")
        if not approved_adjustment or adjusted_value is None:
            compatible = False
            status = QUARANTINED
            reasons.append("stale_unadjusted_catalog_price")
        if not approved_native_scope:
            compatible = False
            status = QUARANTINED
            reasons.append("native_scope_not_approved")
        if not eligible_as_prior:
            compatible = False
            status = QUARANTINED
            reasons.append("prior_eligibility_not_approved")
        if currency != "USD":
            compatible = False
            status = INCOMPATIBLE
            reasons.append("unsupported_currency")
        if (_text_or_none(row.get("source_role")) or "") != "static_catalog_prior":
            compatible = False
            status = INCOMPATIBLE
            reasons.append("invalid_source_role")
        if bridge_status not in {"approved", "governed_approved"}:
            reasons.append("cross_source_scope_bridge_not_established")
        if compatible:
            reasons = [
                "compatible_governed_prior_anchor",
                "cross_source_scope_bridge_not_established",
            ]

        metadata = _mapping_json(row.get("metadata_json"))
        geography_label = _text_or_none(row.get("historical_market")) or _text_or_none(
            metadata.get("catalog_base_geography")
        )
        geography_precision = _text_or_none(row.get("geography_precision")) or (
            "policy_anchor" if geography_label else "unknown"
        )
        source_hash = source_artifact_sha256 or _text_or_none(
            row.get("source_snapshot_sha256")
        )
        family = _stable_id("family", SOURCE_FASTER_FREEDOM, scope_id)
        partition = "scope_job_cost" if unit == "job" else "base_unit_cost"
        scope_namespace = _text_or_none(row.get("scope_namespace")) or "faster_freedom"
        scope_catalog_version = _text_or_none(row.get("scope_catalog_version")) or _text_or_none(
            row.get("catalog_version")
        )
        source_scope_key = _scope_key(
            scope_namespace, scope_catalog_version, scope_id
        )
        canonical_scope_key = (
            _text_or_none(row.get("canonical_scope_key"))
            if bridge_status in {"approved", "governed_approved"}
            and "native" not in (_text_or_none(row.get("scope_bridge_method")) or "").casefold()
            else None
        )
        records.append(
            _base_record(
                evidence_record_id=_stable_id("evidence", source_record_id, "unit_cost"),
                source_record_id=source_record_id,
                source_system=SOURCE_FASTER_FREEDOM,
                source_version=_text_or_none(row.get("adjusted_catalog_version"))
                or _text_or_none(row.get("catalog_version")),
                source_role="static_catalog_prior",
                authority="RealBooks",
                financial_stage="investor_planning_prior",
                pricing_basis=_text_or_none(row.get("pricing_basis"))
                or "investor_delivery",
                cost_inclusion=_text_or_none(row.get("cost_inclusion"))
                or "unknown",
                target_kind="unit_cost",
                compatibility_partition=partition,
                source_basis_value=original_basis_value,
                raw_target_value=raw_value,
                raw_target_value_unit=_target_value_unit("unit_cost", unit),
                target_value=value,
                target_value_unit=_target_value_unit("unit_cost", unit),
                price_adjustment_status=adjustment_status,
                price_adjustment_factor=(
                    _decimal_or_none(row.get("cpi_factor"))
                    or (
                        adjusted_value / raw_value
                        if adjusted_value is not None
                        and raw_value is not None
                        and raw_value != 0
                        else None
                    )
                ),
                price_adjustment_version=_text_or_none(
                    row.get("price_adjustment_version")
                ),
                price_adjustment_method=_text_or_none(
                    row.get("price_adjustment_method")
                ),
                rounding_policy=_text_or_none(row.get("rounding_policy")),
                rounding_increment=_decimal_or_none(row.get("rounding_increment")),
                scope_bridge_status=bridge_status,
                scope_bridge_version=_text_or_none(row.get("scope_bridge_version")),
                scope_bridge_method=_text_or_none(row.get("scope_bridge_method")),
                currency=currency or None,
                scope_id=scope_id,
                scope_namespace=scope_namespace,
                scope_catalog_version=scope_catalog_version,
                source_scope_key=source_scope_key,
                canonical_scope_key=canonical_scope_key,
                native_scope_status=native_scope_status,
                native_scope_approval_semantic=_text_or_none(
                    row.get("native_scope_approval_semantic")
                ),
                prior_eligibility_scope=_text_or_none(
                    row.get("prior_eligibility_scope")
                ),
                eligible_for_cross_source_scope_pooling=_bool(
                    row.get("eligible_for_cross_source_scope_pooling")
                ),
                category_normalized=_text_or_none(row.get("category")),
                description_normalized=_text_or_none(row.get("scope_name")),
                work_action=_text_or_none(row.get("work_action")),
                adjustment_semantic="none",
                raw_unit=_text_or_none(row.get("unit")),
                normalized_unit=unit,
                quantity=basis_quantity,
                finish_tier=_text_or_none(row.get("finish_tier")),
                material_class=_text_or_none(row.get("material_class")),
                state=None,
                geography_label=geography_label,
                geography_precision=geography_precision,
                eligible_for_geographic_effect=False,
                evidence_family_id=family,
                leakage_group_id=family,
                estimator_use=PRIOR_ANCHOR if compatible else EXCLUDED,
                # A prior participates in the estimator as an anchor, never as
                # supervised or evaluation truth.
                training_eligible=False,
                evaluation_eligible=False,
                estimator_eligible=compatible,
                compatibility_status=status,
                reason_codes=_json_reasons(reasons),
                effective_period=_text_or_none(row.get("price_effective_period"))
                or _text_or_none(row.get("effective_date")),
                source_artifact_sha256=source_hash,
                upstream_source_artifact_sha256=_text_or_none(
                    row.get("source_snapshot_sha256")
                ),
                source_locator=":".join(
                    part
                    for part in (
                        _text_or_none(row.get("source_sheet")),
                        _text_or_none(row.get("source_cell")),
                    )
                    if part is not None
                )
                or None,
                raw_disposition="active" if active else "inactive",
            )
        )
    return _records_frame(records)


def adapt_k5_evidence(
    frame: pd.DataFrame,
    *,
    source_artifact_sha256: str | None = None,
) -> pd.DataFrame:
    """Adapt K5 first-party billing rows at transaction-total grain."""

    required = {
        "observation_id",
        "amount",
        "service_category",
        "source_type",
        "cost_unit",
        "transaction_date",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise CanonicalEvidenceError(f"K5 evidence missing columns: {missing}")

    records: list[dict[str, object]] = []
    for row_number, row in enumerate(frame.to_dict(orient="records"), start=2):
        source_record_id = _text_or_none(row.get("observation_id"))
        if source_record_id is None:
            source_record_id = f"k5:missing_observation_id:{row_number}"
        source_type = (_text_or_none(row.get("source_type")) or "").casefold()
        raw_unit = _text_or_none(row.get("cost_unit"))
        unit = _normalized_unit(raw_unit)
        primary_source = (_text_or_none(row.get("primary_source")) or "").casefold()
        if unit == "total_project":
            target_kind = "transaction_total"
            partition = "historical_transaction_total"
        elif unit is None and primary_source == "k5_expense_report":
            # The promoted expense rows are canonical line events.  We retain
            # that event grain; this does not claim a physical source unit.
            target_kind = "line_item_total"
            partition = "historical_line_item_total"
            unit = "line_item"
        else:
            target_kind = "transaction_total"
            partition = "historical_transaction_total"
        value = _decimal_or_none(row.get("amount"))
        category = _text_or_none(row.get("service_category"))
        property_id = _text_or_none(row.get("property_id"))
        reasons: list[str] = []
        compatible = True
        status = COMPATIBLE
        if source_type not in {"live_transaction", "internal_realbooks"}:
            compatible = False
            status = INCOMPATIBLE
            reasons.append("not_first_party_historical_billing")
        if unit not in {"total_project", "line_item"}:
            compatible = False
            status = QUARANTINED
            reasons.append("unexpected_k5_cost_unit")
        if value is None or value <= 0:
            compatible = False
            status = QUARANTINED
            reasons.append("nonpositive_or_missing_transaction_amount")
        if category is None:
            compatible = False
            status = QUARANTINED
            reasons.append("missing_service_category")
        if property_id is None:
            compatible = False
            status = QUARANTINED
            reasons.append("missing_property_group")
        if _text_or_none(row.get("transaction_date")) is None:
            compatible = False
            status = QUARANTINED
            reasons.append("missing_transaction_date")
        if compatible:
            reasons = [f"compatible_{partition}"]

        family = _stable_id(
            "family", SOURCE_K5, category, row.get("sub_category")
        )
        leakage = (
            f"k5_property:{property_id}"
            if property_id is not None
            else _stable_id("leakage", SOURCE_K5, source_record_id)
        )
        geo_method = (_text_or_none(row.get("geo_assignment_method")) or "").casefold()
        zip_code = _zip_or_none(row.get("zip_code"))
        geo_precision = (
            "zip"
            if zip_code is not None and "zip" in geo_method
            else "state"
            if _text_or_none(row.get("state")) is not None
            else "unknown"
        )
        geo_eligible = compatible and geo_precision == "zip"
        records.append(
            _base_record(
                evidence_record_id=_stable_id("evidence", SOURCE_K5, source_record_id, target_kind),
                source_record_id=source_record_id,
                source_system=SOURCE_K5,
                source_version=_text_or_none(row.get("training_dataset_version"))
                or K5_SOURCE_VERSION,
                source_role="first_party_historical_billing_record",
                authority="RealBooks",
                financial_stage="historical_billing_event",
                pricing_basis="historical_billing_event",
                cost_inclusion="source_event_inclusion_unknown",
                target_kind=target_kind,
                compatibility_partition=partition,
                source_basis_value=value,
                raw_target_value=value,
                raw_target_value_unit=_target_value_unit(target_kind, unit),
                target_value=value,
                target_value_unit=_target_value_unit(target_kind, unit),
                price_adjustment_status="not_applied_historical_nominal_amount",
                price_adjustment_factor=Decimal("1"),
                price_adjustment_version="not_applied",
                price_adjustment_method="not_applied",
                rounding_policy="source_amount_precision",
                rounding_increment=None,
                scope_bridge_status="native_broad_category",
                scope_bridge_version=None,
                scope_bridge_method="native_source_category",
                currency="USD",
                scope_id=None,
                scope_namespace="k5_service_category",
                scope_catalog_version=_text_or_none(row.get("training_dataset_version"))
                or K5_SOURCE_VERSION,
                source_scope_key=None,
                canonical_scope_key=None,
                native_scope_status="native_broad_category",
                native_scope_approval_semantic="k5_native_category_only",
                prior_eligibility_scope=None,
                eligible_for_cross_source_scope_pooling=False,
                category_normalized=category,
                description_normalized=_text_or_none(row.get("sub_category")),
                work_action=None,
                adjustment_semantic="none",
                raw_unit=raw_unit,
                normalized_unit=unit,
                quantity=Decimal("1") if unit in {"total_project", "line_item"} else None,
                finish_tier=None,
                material_class=None,
                state=(_text_or_none(row.get("state")) or "").upper() or None,
                county=_text_or_none(row.get("county")),
                zip_code=zip_code,
                metro_area=_text_or_none(row.get("metro_area")),
                region_id=_text_or_none(row.get("region_zone_id")),
                geography_label=_text_or_none(row.get("region_zone_name")),
                geography_precision=geo_precision,
                eligible_for_geographic_effect=geo_eligible,
                evidence_family_id=family,
                leakage_group_id=leakage,
                estimator_use=SUPERVISED_TARGET if compatible else EXCLUDED,
                training_eligible=compatible,
                evaluation_eligible=compatible,
                estimator_eligible=compatible,
                compatibility_status=status,
                reason_codes=_json_reasons(reasons),
                effective_period=_date_text(row.get("transaction_date")),
                source_artifact_sha256=source_artifact_sha256,
                upstream_source_artifact_sha256=None,
                source_locator=f"row:{row_number}",
                raw_disposition="validated" if compatible else "quarantine",
            )
        )
    return _records_frame(records)


def adapt_realbooks_evidence(
    ingestion: RehabIngestionResult,
    *,
    export: CanonicalRealBooksRehabExport | None = None,
    source_artifact_sha256: str | None = None,
) -> pd.DataFrame:
    """Adapt all RealBooks item dispositions as system-allowance evidence."""

    admitted_by_uid = {
        row.canonical_realbooks_fields.rehab_calculation_item.uid: row
        for row in ingestion.admitted_records
    }
    assets = {row.uid: row for row in export.assets} if export is not None else {}
    calculations = (
        {row.uid: row for row in export.rehab_calculations}
        if export is not None
        else {}
    )
    effective_period = (
        export.snapshot_as_of.date().isoformat() if export is not None else None
    )
    source_system_name = export.source_system if export is not None else "RealBooks"

    records: list[dict[str, object]] = []
    for disposition in ingestion.dispositions:
        item = disposition.canonical_item
        admitted = admitted_by_uid.get(item.uid)
        status_value = disposition.status.value
        reasons = [reason.value for reason in disposition.reason_codes]
        compatible = disposition.status is DispositionStatus.admitted and admitted is not None
        if compatible:
            status = COMPATIBLE
            reasons = ["compatible_governed_system_allowance"]
        elif disposition.status in {
            DispositionStatus.quarantined,
            DispositionStatus.unmatched,
        }:
            status = QUARANTINED
        else:
            status = INCOMPATIBLE

        scope_id: str | None = None
        scope_catalog_version: str | None = None
        normalized_unit: str | None = None
        quantity = item.quantity
        work_action: str | None = None
        asset = None
        region_id: str | None = None
        leakage_group = _stable_id(
            "leakage", SOURCE_REALBOOKS, item.calculation_id
        )
        if admitted is not None:
            scope_id = admitted.governed_sidecar_evidence.scope_id
            scope_catalog_version = getattr(
                admitted.governed_sidecar_evidence, "catalog_version", None
            )
            normalized_unit = _normalized_unit(
                admitted.proposed_future_production_fields.controlled_unit
            )
            work_action = admitted.derived_estimator_fields.scope_line_input.work_action
            lineage = admitted.canonical_realbooks_fields
            asset = lineage.asset
            region_id = str(lineage.rehab_region.uid)
            leakage_group = f"realbooks_project:{lineage.project.uid}"
        elif export is not None:
            calculation_ref = disposition.resolved_relationship_lineage.rehab_calculation
            calculation = calculations.get(calculation_ref.uid) if calculation_ref else None
            if calculation is not None:
                region_id = str(calculation.region_id) if calculation.region_id is not None else None
            asset_ref = disposition.resolved_relationship_lineage.asset
            asset = assets.get(asset_ref.uid) if asset_ref else None

        value = item.typical_cost
        if value is None and "missing_typical_cost" not in reasons:
            reasons.append("missing_typical_cost")
            compatible = False
            status = QUARANTINED
        elif value is not None and value < 0 and "negative_system_allowance" not in reasons:
            reasons.append("negative_system_allowance")
            compatible = False
            status = QUARANTINED
        if normalized_unit is None and compatible:
            reasons.append("unresolved_unit")
            compatible = False
            status = QUARANTINED
        if not reasons:
            reasons = ["not_admitted_by_realbooks_adapter"]

        family = _stable_id(
            "family",
            SOURCE_REALBOOKS,
            scope_id,
            item.category_name,
            item.property_name,
            item.property_display_name,
        )
        zip_code = _zip_or_none(asset.zip) if asset is not None else None
        records.append(
            _base_record(
                evidence_record_id=_stable_id("evidence", disposition.source_record_id, "system_allowance"),
                source_record_id=disposition.source_record_id,
                source_system=SOURCE_REALBOOKS,
                source_version=ingestion.schema_version,
                source_role="system_allowance",
                authority="RealBooks_development_database_export",
                financial_stage="system_allowance",
                pricing_basis="system_allowance",
                cost_inclusion="allowance_inclusion_unknown",
                target_kind="system_allowance",
                compatibility_partition="system_allowance_calibration",
                source_basis_value=value,
                raw_target_value=value,
                raw_target_value_unit=_target_value_unit("system_allowance", normalized_unit),
                target_value=value,
                target_value_unit=_target_value_unit("system_allowance", normalized_unit),
                price_adjustment_status="not_applied_system_allowance",
                price_adjustment_factor=Decimal("1"),
                price_adjustment_version="not_applied",
                price_adjustment_method="not_applied",
                rounding_policy="source_allowance_precision",
                rounding_increment=None,
                scope_bridge_status="governed_approved" if compatible else "unresolved",
                scope_bridge_version=(
                    getattr(
                        admitted.governed_sidecar_evidence,
                        "catalog_version",
                        None,
                    )
                    if admitted is not None
                    else None
                ),
                scope_bridge_method=(
                    getattr(
                        admitted.governed_sidecar_evidence,
                        "mapping_method",
                        None,
                    )
                    if admitted is not None
                    else None
                ),
                currency="USD",
                scope_id=scope_id,
                scope_namespace="faster_freedom" if scope_id is not None else None,
                scope_catalog_version=scope_catalog_version,
                source_scope_key=_scope_key(
                    "faster_freedom", scope_catalog_version, scope_id
                ),
                canonical_scope_key=(
                    _scope_key("faster_freedom", scope_catalog_version, scope_id)
                    if compatible
                    else None
                ),
                native_scope_status="approved" if compatible else "unresolved",
                native_scope_approval_semantic=(
                    "approved_realbooks_to_faster_freedom_crosswalk"
                    if compatible
                    else None
                ),
                prior_eligibility_scope=None,
                eligible_for_cross_source_scope_pooling=compatible,
                category_normalized=_text_or_none(item.category_name),
                description_normalized=_text_or_none(item.property_display_name)
                or _text_or_none(item.property_name),
                work_action=work_action,
                adjustment_semantic="none",
                raw_unit=normalized_unit,
                normalized_unit=normalized_unit,
                quantity=quantity,
                state=_text_or_none(asset.state) if asset is not None else None,
                zip_code=zip_code,
                region_id=region_id,
                geography_label=None,
                geography_precision="zip" if zip_code is not None else "unknown",
                eligible_for_geographic_effect=False,
                evidence_family_id=family,
                leakage_group_id=leakage_group,
                estimator_use=CALIBRATION_TARGET if compatible else EXCLUDED,
                training_eligible=compatible,
                # A system allowance can calibrate allowance compatibility; it
                # is never observed-outcome evaluation truth.
                evaluation_eligible=False,
                estimator_eligible=compatible,
                compatibility_status=status,
                reason_codes=_json_reasons(reasons),
                effective_period=effective_period,
                source_artifact_sha256=(
                    source_artifact_sha256 or ingestion.source_snapshot_sha256
                ),
                upstream_source_artifact_sha256=(
                    ingestion.source_snapshot_sha256
                    if source_artifact_sha256
                    and source_artifact_sha256 != ingestion.source_snapshot_sha256
                    else None
                ),
                source_locator=f"{source_system_name}:RehabCalculationItem:{item.uid}",
                raw_disposition=status_value,
            )
        )
    return _records_frame(records)


def build_canonical_pricing_evidence(
    *,
    insurance: pd.DataFrame | None = None,
    faster_freedom: pd.DataFrame | None = None,
    k5: pd.DataFrame | None = None,
    realbooks_ingestion: RehabIngestionResult | None = None,
    realbooks_export: CanonicalRealBooksRehabExport | None = None,
    source_hashes: Mapping[str, str] | None = None,
    source_statuses: Sequence[SourceStatus] = (),
) -> CanonicalEvidenceBuildResult:
    """Build and validate one target-aware table from supplied source frames."""

    hashes = dict(source_hashes or {})
    pieces: list[pd.DataFrame] = []
    if insurance is not None:
        pieces.append(
            adapt_insurance_evidence(
                insurance,
                source_artifact_sha256=hashes.get(SOURCE_INSURANCE)
                or _dataframe_sha256(insurance),
            )
        )
    if faster_freedom is not None:
        pieces.append(
            adapt_faster_freedom_evidence(
                faster_freedom,
                source_artifact_sha256=hashes.get(SOURCE_FASTER_FREEDOM)
                or _dataframe_sha256(faster_freedom),
            )
        )
    if k5 is not None:
        pieces.append(
            adapt_k5_evidence(
                k5,
                source_artifact_sha256=hashes.get(SOURCE_K5)
                or _dataframe_sha256(k5),
            )
        )
    if realbooks_ingestion is not None:
        pieces.append(
            adapt_realbooks_evidence(
                realbooks_ingestion,
                export=realbooks_export,
                source_artifact_sha256=hashes.get(SOURCE_REALBOOKS),
            )
        )
    elif realbooks_export is not None:
        raise CanonicalEvidenceError(
            "realbooks_export requires a RealBooks adapter ingestion result"
        )

    evidence = (
        pd.concat(pieces, ignore_index=True)
        if pieces
        else pd.DataFrame(columns=CANONICAL_EVIDENCE_COLUMNS)
    )
    evidence = evidence.loc[:, list(CANONICAL_EVIDENCE_COLUMNS)]
    evidence = evidence.sort_values(
        ["source_system", "source_record_id", "target_kind", "evidence_record_id"],
        kind="mergesort",
    ).reset_index(drop=True)
    validate_canonical_pricing_evidence(evidence)
    validate_canonical_pricing_evidence_machine_contract(evidence)
    summary = summarize_canonical_pricing_evidence(evidence, source_statuses)
    return CanonicalEvidenceBuildResult(
        evidence=evidence,
        source_statuses=tuple(source_statuses),
        summary=summary,
    )


def build_canonical_pricing_evidence_from_paths(
    *,
    insurance_path: str | Path | None,
    faster_freedom_path: str | Path | None,
    k5_path: str | Path | None,
    realbooks_export_path: str | Path | None,
    realbooks_crosswalk_path: str | Path | None,
    required_sources: Iterable[str] = (),
    source_input_manifest_path: str | Path | None = None,
    allow_partial_sources: bool = False,
) -> CanonicalEvidenceBuildResult:
    """Load available artifacts and report optional private inputs cleanly.

    Missing optional sources produce a ``missing_optional`` status. When a
    governed source-input manifest is supplied, its ``required`` declarations
    are enforced unless the caller explicitly requests a diagnostic partial
    build. Present but invalid sources always raise; partial mode never weakens
    hash, shape, schema, or source-role integrity checks.
    """

    source_input_manifest = (
        load_source_input_manifest(source_input_manifest_path)
        if source_input_manifest_path is not None
        else None
    )
    required = frozenset(required_sources)
    if source_input_manifest is not None and not allow_partial_sources:
        required = required | _manifest_required_sources(source_input_manifest)
    unknown = sorted(required - KNOWN_SOURCES)
    if unknown:
        raise CanonicalEvidenceError(f"unknown required sources: {unknown}")

    frames: dict[str, pd.DataFrame] = {}
    hashes: dict[str, str] = {}
    statuses: list[SourceStatus] = []

    csv_sources = (
        (SOURCE_INSURANCE, insurance_path),
        (SOURCE_FASTER_FREEDOM, faster_freedom_path),
        (SOURCE_K5, k5_path),
    )
    for source_system, candidate in csv_sources:
        if candidate is None:
            _record_missing_source(source_system, None, required, statuses)
            continue
        path = Path(candidate)
        if not path.is_file():
            _record_missing_source(source_system, path, required, statuses)
            continue
        dtype = {"zip_code": "string"} if source_system == SOURCE_K5 else None
        frame = pd.read_csv(path, dtype=dtype)
        frames[source_system] = frame
        hashes[source_system] = sha256_file(path)
        if source_input_manifest is not None:
            _validate_source_input_artifact(
                source_input_manifest,
                source_system=source_system,
                path=path,
                sha256=hashes[source_system],
                row_count=len(frame),
                column_count=len(frame.columns),
            )

    realbooks_export: CanonicalRealBooksRehabExport | None = None
    realbooks_ingestion: RehabIngestionResult | None = None
    if realbooks_export_path is None or not Path(realbooks_export_path).is_file():
        _record_missing_source(
            SOURCE_REALBOOKS,
            Path(realbooks_export_path) if realbooks_export_path is not None else None,
            required,
            statuses,
        )
    else:
        export_path = Path(realbooks_export_path)
        realbooks_export = load_rehab_export(export_path)
        hashes[SOURCE_REALBOOKS] = sha256_file(export_path)
        if source_input_manifest is not None:
            _validate_source_input_artifact(
                source_input_manifest,
                source_system=SOURCE_REALBOOKS,
                path=export_path,
                sha256=hashes[SOURCE_REALBOOKS],
                row_count=len(realbooks_export.rehab_calculation_items),
                column_count=None,
            )
            realbooks_entry = source_input_manifest["sources"][SOURCE_REALBOOKS]
            expected_snapshot_hash = str(
                realbooks_entry.get("upstream", {}).get("sha256") or ""
            ).casefold()
            if (
                realbooks_export.source_snapshot_sha256.casefold()
                != expected_snapshot_hash
            ):
                raise CanonicalEvidenceError(
                    "RealBooks logical source snapshot SHA-256 does not match the "
                    "governed source-input manifest"
                )
        if realbooks_crosswalk_path is None:
            crosswalk = ScopePropertyCrosswalk([])
        else:
            crosswalk_path = Path(realbooks_crosswalk_path)
            if not crosswalk_path.is_file():
                raise RequiredPricingSourceMissing(
                    "RealBooks export is present but its governed scope/property "
                    f"crosswalk is missing: {crosswalk_path}"
                )
            crosswalk = load_scope_property_crosswalk(crosswalk_path)
        realbooks_ingestion = RealBooksRehabAdapter(crosswalk).ingest(realbooks_export)

    result = build_canonical_pricing_evidence(
        insurance=frames.get(SOURCE_INSURANCE),
        faster_freedom=frames.get(SOURCE_FASTER_FREEDOM),
        k5=frames.get(SOURCE_K5),
        realbooks_ingestion=realbooks_ingestion,
        realbooks_export=realbooks_export,
        source_hashes=hashes,
        source_statuses=(),
    )

    loaded_statuses: list[SourceStatus] = []
    for source_system in (SOURCE_INSURANCE, SOURCE_FASTER_FREEDOM, SOURCE_K5):
        if source_system not in frames:
            continue
        source_rows = len(frames[source_system])
        evidence_rows = int((result.evidence["source_system"] == source_system).sum())
        candidate = dict(csv_sources)[source_system]
        loaded_statuses.append(
            SourceStatus(
                source_system=source_system,
                status="loaded",
                source_path=_portable_path(candidate),
                source_row_count=source_rows,
                evidence_record_count=evidence_rows,
                detail="source loaded and canonicalized",
            )
        )
    if realbooks_ingestion is not None:
        loaded_statuses.append(
            SourceStatus(
                source_system=SOURCE_REALBOOKS,
                status="loaded",
                source_path=_portable_path(realbooks_export_path),
                source_row_count=realbooks_ingestion.counts.total,
                evidence_record_count=int(
                    (result.evidence["source_system"] == SOURCE_REALBOOKS).sum()
                ),
                detail="authorized export validated by the RealBooks rehab adapter",
            )
        )
    final_statuses = tuple(
        sorted(statuses + loaded_statuses, key=lambda item: item.source_system)
    )
    return CanonicalEvidenceBuildResult(
        evidence=result.evidence,
        source_statuses=final_statuses,
        summary=summarize_canonical_pricing_evidence(result.evidence, final_statuses),
    )


def validate_canonical_pricing_evidence(frame: pd.DataFrame) -> None:
    """Enforce target, provenance, eligibility, and geography firewalls."""

    missing = sorted(set(CANONICAL_EVIDENCE_COLUMNS) - set(frame.columns))
    if missing:
        raise CanonicalEvidenceError(f"canonical evidence missing columns: {missing}")
    extra = sorted(set(frame.columns) - set(CANONICAL_EVIDENCE_COLUMNS))
    if extra:
        raise CanonicalEvidenceError(f"canonical evidence has undeclared columns: {extra}")
    if frame.empty:
        return
    if frame["evidence_record_id"].isna().any() or frame["evidence_record_id"].duplicated().any():
        raise CanonicalEvidenceError("evidence_record_id must be populated and unique")
    required_text = (
        "source_record_id",
        "source_system",
        "source_role",
        "financial_stage",
        "target_kind",
        "compatibility_partition",
        "estimator_use",
        "compatibility_status",
        "reason_codes",
    )
    for column in required_text:
        if frame[column].isna().any() or frame[column].astype(str).str.strip().eq("").any():
            raise CanonicalEvidenceError(f"{column} must be populated")
    hashes = frame["source_artifact_sha256"].fillna("").astype(str)
    invalid_hashes = ~hashes.str.fullmatch(r"[0-9a-f]{64}")
    if invalid_hashes.any():
        raise CanonicalEvidenceError(
            "source_artifact_sha256 must identify every canonical evidence row"
        )
    unknown_status = sorted(set(frame["compatibility_status"]) - COMPATIBILITY_STATUSES)
    if unknown_status:
        raise CanonicalEvidenceError(f"unknown compatibility statuses: {unknown_status}")
    unknown_use = sorted(set(frame["estimator_use"]) - ESTIMATOR_USES)
    if unknown_use:
        raise CanonicalEvidenceError(f"unknown estimator uses: {unknown_use}")

    for field in (
        "training_eligible",
        "evaluation_eligible",
        "estimator_eligible",
        "eligible_for_geographic_effect",
        "eligible_for_cross_source_scope_pooling",
    ):
        if not frame[field].map(lambda value: isinstance(value, bool)).all():
            raise CanonicalEvidenceError(f"{field} must contain booleans")

    train = frame["training_eligible"]
    evaluate = frame["evaluation_eligible"]
    estimator = frame["estimator_eligible"]
    compatible = frame["compatibility_status"].eq(COMPATIBLE)
    if (train & (~compatible | ~estimator)).any():
        raise CanonicalEvidenceError(
            "training-eligible evidence must be compatible and estimator-eligible"
        )
    if (evaluate & (~compatible | ~estimator)).any():
        raise CanonicalEvidenceError(
            "evaluation-eligible evidence must be compatible and estimator-eligible"
        )
    supervised = frame["estimator_use"].eq(SUPERVISED_TARGET)
    if (supervised & ~train).any():
        raise CanonicalEvidenceError("supervised targets must be training eligible")
    prior = frame["estimator_use"].eq(PRIOR_ANCHOR)
    if (prior & (train | evaluate)).any():
        raise CanonicalEvidenceError("prior anchors cannot be supervised/evaluation truth")
    missing_values = frame["target_value"].map(_decimal_or_none).isna()
    if (compatible & missing_values).any():
        raise CanonicalEvidenceError("compatible evidence cannot have a missing target")
    missing_units = frame["normalized_unit"].isna()
    unit_required = ~frame["target_kind"].eq("embedded_crew_rate")
    if (compatible & missing_units & unit_required).any():
        raise CanonicalEvidenceError("compatible unit-bearing evidence needs a resolved unit")
    conflicts = frame["identity_conflict_group_id"].notna()
    if (conflicts & (train | evaluate)).any():
        raise CanonicalEvidenceError("identity-conflict evidence cannot train or evaluate")

    insurance = frame["source_system"].eq(SOURCE_INSURANCE)
    if (insurance & frame["eligible_for_geographic_effect"]).any():
        raise CanonicalEvidenceError("Insurance evidence cannot create geographic effects")
    faster = frame["source_system"].eq(SOURCE_FASTER_FREEDOM)
    if (faster & frame["eligible_for_geographic_effect"]).any():
        raise CanonicalEvidenceError("Faster Freedom policy anchors cannot train geography")
    approved_adjustments = frame["price_adjustment_status"].isin(
        {
            "approved",
            "applied_and_approved",
            "cpi_adjusted_approved",
            "current_no_adjustment_required",
        }
    )
    approved_native_scopes = frame["native_scope_status"].isin(
        {"approved", "governed_approved"}
    )
    if (faster & compatible & (~approved_adjustments | ~approved_native_scopes)).any():
        raise CanonicalEvidenceError(
            "compatible Faster Freedom priors require approved CPI adjustment and native scope"
        )
    has_scope = frame["scope_id"].notna()
    incomplete_namespace = has_scope & (
        frame["scope_namespace"].isna()
        | frame["scope_catalog_version"].isna()
        | frame["source_scope_key"].isna()
    )
    if incomplete_namespace.any():
        raise CanonicalEvidenceError(
            "scope_id requires namespace, catalog version, and source_scope_key"
        )
    expected_source_keys = frame.apply(
        lambda row: _scope_key(
            row["scope_namespace"], row["scope_catalog_version"], row["scope_id"]
        ),
        axis=1,
    )
    if (has_scope & frame["source_scope_key"].ne(expected_source_keys)).any():
        raise CanonicalEvidenceError("source_scope_key does not match namespaced source scope")
    has_canonical_scope = frame["canonical_scope_key"].notna()
    approved_cross_source_bridge = frame["scope_bridge_status"].isin(
        {"approved", "governed_approved"}
    )
    if (has_canonical_scope & ~approved_cross_source_bridge).any():
        raise CanonicalEvidenceError(
            "canonical_scope_key requires an approved cross-source bridge"
        )
    cross_source_pooling = frame["eligible_for_cross_source_scope_pooling"]
    if (has_canonical_scope & ~cross_source_pooling).any():
        raise CanonicalEvidenceError(
            "canonical_scope_key requires explicit cross-source pooling eligibility"
        )
    if (cross_source_pooling & ~approved_cross_source_bridge).any():
        raise CanonicalEvidenceError(
            "cross-source scope pooling requires an approved scope bridge"
        )
    if (faster & cross_source_pooling).any():
        raise CanonicalEvidenceError(
            "Faster Freedom native scopes cannot claim an Insurance scope bridge"
        )
    insurance_namespaces = set(frame.loc[insurance & has_scope, "scope_namespace"])
    faster_namespaces = set(frame.loc[faster & has_scope, "scope_namespace"])
    if insurance_namespaces & faster_namespaces:
        raise CanonicalEvidenceError(
            "Insurance and Faster Freedom source scopes must use distinct namespaces"
        )
    realbooks = frame["source_system"].eq(SOURCE_REALBOOKS)
    if (realbooks & ~frame["financial_stage"].eq("system_allowance")).any():
        raise CanonicalEvidenceError("RealBooks typical_cost must remain system_allowance")
    synthetic = frame["source_role"].astype(str).str.contains("synthetic", case=False, na=False)
    if (synthetic & estimator).any():
        raise CanonicalEvidenceError("synthetic evidence cannot enter the governed estimator")


def validate_canonical_pricing_evidence_machine_contract(
    frame: pd.DataFrame,
    contract_path: str | Path = DEFAULT_MACHINE_CONTRACT_PATH,
) -> Mapping[str, Any]:
    """Validate a frame against the tracked, machine-readable contract."""

    path = Path(contract_path)
    if not path.is_file():
        raise CanonicalEvidenceError(f"canonical evidence contract is missing: {path}")
    try:
        contract = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CanonicalEvidenceError(f"invalid canonical evidence contract: {exc}") from exc
    if contract.get("schema_version") != CONTRACT_VERSION:
        raise CanonicalEvidenceError(
            "canonical evidence contract version does not match implementation"
        )
    declared_columns = tuple(contract.get("column_order", ()))
    if declared_columns != CANONICAL_EVIDENCE_COLUMNS:
        raise CanonicalEvidenceError(
            "canonical evidence contract column order does not match implementation"
        )
    if tuple(frame.columns) != declared_columns:
        raise CanonicalEvidenceError(
            "canonical evidence frame header does not match machine contract"
        )

    for column in contract.get("required_populated_columns", ()):
        if column not in frame:
            raise CanonicalEvidenceError(
                f"machine contract requires missing column: {column}"
            )
        if frame[column].isna().any() or frame[column].astype(str).str.strip().eq("").any():
            raise CanonicalEvidenceError(
                f"machine contract requires populated values for {column}"
            )
    for column, allowed in contract.get("enums", {}).items():
        values = set(frame[column].dropna().astype(str))
        unexpected = sorted(values - set(allowed))
        if unexpected:
            raise CanonicalEvidenceError(
                f"machine contract rejects {column} values: {unexpected}"
            )
    for partition, allowed_targets in contract.get(
        "partition_target_kinds", {}
    ).items():
        actual = set(
            frame.loc[
                frame["compatibility_partition"].eq(partition), "target_kind"
            ].astype(str)
        )
        unexpected = sorted(actual - set(allowed_targets))
        if unexpected:
            raise CanonicalEvidenceError(
                f"partition {partition!r} has incompatible target kinds: {unexpected}"
            )

    for source_system, semantics in contract.get("source_semantics", {}).items():
        source = frame.loc[frame["source_system"].eq(source_system)]
        if source.empty:
            continue
        checks = (
            ("source_role", "source_roles"),
            ("financial_stage", "financial_stages"),
            ("estimator_use", "allowed_estimator_uses"),
        )
        for column, policy_field in checks:
            unexpected = sorted(
                set(source[column].dropna().astype(str))
                - set(semantics.get(policy_field, ()))
            )
            if unexpected:
                raise CanonicalEvidenceError(
                    f"{source_system} violates {policy_field}: {unexpected}"
                )
        if not semantics.get("may_supply_evaluation_truth", False) and source[
            "evaluation_eligible"
        ].any():
            raise CanonicalEvidenceError(
                f"{source_system} cannot supply evaluation truth"
            )
        if not semantics.get("may_train_geographic_effect", False) and source[
            "eligible_for_geographic_effect"
        ].any():
            raise CanonicalEvidenceError(
                f"{source_system} cannot train geographic effects"
            )
        compatible_source = source.loc[
            source["compatibility_status"].eq(COMPATIBLE)
        ]
        for column, policy_field in (
            ("source_version", "required_source_version"),
            ("pricing_basis", "required_pricing_basis"),
            ("cost_inclusion", "required_cost_inclusion"),
        ):
            expected = semantics.get(policy_field)
            if expected is not None and not compatible_source.empty:
                if not compatible_source[column].eq(expected).all():
                    raise CanonicalEvidenceError(
                        f"{source_system} compatible rows require {column}={expected!r}"
                    )
    return contract


def summarize_canonical_pricing_evidence(
    frame: pd.DataFrame,
    source_statuses: Sequence[SourceStatus] = (),
) -> dict[str, Any]:
    """Return machine-readable counts without treating source lanes as rivals."""

    def counts(column: str) -> dict[str, int]:
        if frame.empty:
            return {}
        values = frame[column].fillna("<missing>").astype(str).value_counts()
        return {str(key): int(value) for key, value in sorted(values.items())}

    return {
        "contract_version": CONTRACT_VERSION,
        "builder_version": BUILDER_VERSION,
        "evidence_record_count": int(len(frame)),
        "source_record_count": int(
            frame[["source_system", "source_record_id"]].drop_duplicates().shape[0]
        )
        if not frame.empty
        else 0,
        "source_record_counts": (
            frame[["source_system", "source_record_id"]]
            .drop_duplicates()["source_system"]
            .value_counts()
            .sort_index()
            .astype(int)
            .to_dict()
        )
        if not frame.empty
        else {},
        "evidence_record_counts_by_source": counts("source_system"),
        "target_kind_counts": counts("target_kind"),
        "compatibility_partition_counts": counts("compatibility_partition"),
        "compatibility_status_counts": counts("compatibility_status"),
        "estimator_use_counts": counts("estimator_use"),
        "training_eligible_count": int(frame["training_eligible"].sum())
        if not frame.empty
        else 0,
        "evaluation_eligible_count": int(frame["evaluation_eligible"].sum())
        if not frame.empty
        else 0,
        "estimator_eligible_count": int(frame["estimator_eligible"].sum())
        if not frame.empty
        else 0,
        "source_statuses": [status.__dict__ for status in source_statuses],
    }


def write_canonical_pricing_evidence(
    result: CanonicalEvidenceBuildResult,
    *,
    table_path: str | Path,
    summary_path: str | Path,
    overwrite: bool = False,
) -> tuple[Path, Path]:
    """Write the canonical CSV and summary without accidental overwrite."""

    table = Path(table_path)
    summary = Path(summary_path)
    for path in (table, summary):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and not overwrite:
            raise FileExistsError(f"refusing to overwrite existing artifact: {path}")
    result.evidence.to_csv(table, index=False)
    table.chmod(0o600)
    summary.write_text(
        json.dumps(result.summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    summary.chmod(0o600)
    return table, summary


def _records_frame(records: Sequence[Mapping[str, object]]) -> pd.DataFrame:
    frame = pd.DataFrame.from_records(records, columns=CANONICAL_EVIDENCE_COLUMNS)
    for field in (
        "training_eligible",
        "evaluation_eligible",
        "estimator_eligible",
        "eligible_for_geographic_effect",
        "eligible_for_cross_source_scope_pooling",
    ):
        if field in frame:
            frame[field] = frame[field].astype(bool)
    return frame


def _record_missing_source(
    source_system: str,
    path: Path | None,
    required: frozenset[str],
    statuses: list[SourceStatus],
) -> None:
    if source_system in required:
        location = str(path) if path is not None else "no path supplied"
        raise RequiredPricingSourceMissing(
            f"required pricing source {source_system!r} is unavailable ({location}); "
            "provide the authorized private artifact or remove it from required_sources"
        )
    statuses.append(
        SourceStatus(
            source_system=source_system,
            status="missing_optional",
            source_path=_portable_path(path),
            source_row_count=0,
            evidence_record_count=0,
            detail="optional authorized/private input was not available",
        )
    )


def _mapping_json(value: object) -> dict[str, object]:
    text = _text_or_none(value)
    if text is None:
        return {}
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _first_decimal(*values: object) -> Decimal | None:
    for value in values:
        parsed = _decimal_or_none(value)
        if parsed is not None:
            return parsed
    return None


def _portable_path(value: object) -> str | None:
    text = _text_or_none(value)
    if text is None:
        return None
    path = Path(text)
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.name


def _zip_or_none(value: object) -> str | None:
    text = _text_or_none(value)
    if text is None:
        return None
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    digits = "".join(character for character in text if character.isdigit())
    return digits.zfill(5) if len(digits) <= 5 else digits[:5]


def _date_text(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = _text_or_none(value)
    if text is None:
        return None
    parsed = pd.to_datetime(text, errors="coerce")
    return parsed.date().isoformat() if not pd.isna(parsed) else text


__all__ = [
    "BUILDER_VERSION",
    "CANONICAL_EVIDENCE_COLUMNS",
    "COMPATIBLE",
    "CONTRACT_VERSION",
    "CanonicalEvidenceBuildResult",
    "CanonicalEvidenceError",
    "DEFAULT_MACHINE_CONTRACT_PATH",
    "RequiredPricingSourceMissing",
    "SourceStatus",
    "adapt_faster_freedom_evidence",
    "adapt_insurance_evidence",
    "adapt_k5_evidence",
    "adapt_realbooks_evidence",
    "build_canonical_pricing_evidence",
    "build_canonical_pricing_evidence_from_paths",
    "summarize_canonical_pricing_evidence",
    "validate_canonical_pricing_evidence",
    "validate_canonical_pricing_evidence_machine_contract",
    "write_canonical_pricing_evidence",
]

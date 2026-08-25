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

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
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
from realbooks_cost_model.integration.realbooks_reviewed_sidecar import (
    ReviewedSidecarError,
    SidecarDecision,
    load_reviewed_item_sidecar,
    overlay_reviewed_item_sidecar,
)
from realbooks_cost_model.pricing.scope_governance_v2 import (
    DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    ScopeGovernanceError,
    trusted_scope_decision_set_sha256,
    validate_scope_state_ledger_binding_v2,
)


CONTRACT_VERSION = "canonical-pricing-evidence.v1"
BUILDER_VERSION = "canonical-pricing-evidence-builder.v1"
SOURCE_INPUT_MANIFEST_VERSION = "unified-pricing-source-inputs.v1"
INSURANCE_SCOPE_MAPPING_VERSION = "insurance-job-scope-crosswalk.v1"
INSURANCE_SCOPE_CANDIDATE_MAPPING_VERSION = (
    "insurance-job-scope-candidate-mapping.v1"
)
INSURANCE_SCOPE_DECISION_COMPILER_VERSION = (
    "insurance-job-scope-decision-compiler.v1"
)
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MACHINE_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data/contracts/training/canonical_pricing_evidence.v1.json"
)
DEFAULT_REALBOOKS_SCOPE_CATALOG_PATH = (
    REPOSITORY_ROOT / "data/reference/faster_freedom_scope_catalog.csv"
)
DEFAULT_SCOPE_GOVERNANCE_STATE_PATH = (
    REPOSITORY_ROOT / "data/manifests/scope_mapping_governance_state.v2.json"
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
    "scope_relationship_target_key",
    "scope_relationship_kind",
    "scope_relationship_status",
    "scope_relationship_governance_status",
    "scope_relationship_version",
    "scope_relationship_method",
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

_FASTER_FREEDOM_COMPONENT_PRIORS: tuple[tuple[str, str, str], ...] = (
    ("labor_unit_cost", "labor_share_prior", "labor_unit_cost"),
    ("material_unit_cost", "material_share_prior", "material_unit_cost"),
)
_COMPONENT_SHARE_SUM_TOLERANCE = Decimal("1E-12")

_INSURANCE_SCOPE_MAPPING_COLUMNS = frozenset(
    {
        "crosswalk_version",
        "authorization_reference",
        "source_system",
        "source_costbook_version",
        "source_item_family_id",
        "category_normalized",
        "description_normalized",
        "controlled_unit",
        "work_action",
        "target_scope_namespace",
        "target_scope_catalog_version",
        "target_scope_id",
        "target_canonical_scope_key",
        "target_normalized_unit",
        "candidate_count",
        "bridge_kind",
        "unit_bridge_status",
        "unit_conversion_factor",
        "action_bridge_status",
        "mapping_status",
        "mapping_confidence",
        "mapping_method",
        "manual_review_required",
        "review_reason_codes_json",
        "reviewed_by",
        "reviewed_at",
        "source_adapter_sha256",
        "target_catalog_sha256",
    }
)

_INSURANCE_SCOPE_CANDIDATE_COLUMNS = frozenset(
    {
        "candidate_mapping_version",
        "decision_compiler_version",
        "decision_file_sha256",
        "decision_queue_sha256",
        "substantive_disposition",
        "governance_status",
        "compiled_relationship_kind",
        "compiled_mapping_status",
        "cross_source_pooling_eligible",
        "compiler_reason_codes_json",
        "decision_confidence",
        "decision_rationale",
        "decision_additional_requirements",
        "human_signoff_required",
    }
)

_INSURANCE_SCOPE_RELATIONSHIP_KINDS = frozenset(
    {
        "exact_mapping",
        "component_relationship",
        "assembly_candidate",
        "rejected_candidate",
        "deferred_candidate",
        "source_clarification_required",
        "unreviewed_candidate",
    }
)
_COMPONENT_RECONCILIATION_TOLERANCE = Decimal("0.01")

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


def _validate_insurance_scope_mapping_artifact(
    manifest: Mapping[str, Any],
    *,
    path: Path,
    sha256: str,
    mapping: pd.DataFrame,
) -> None:
    """Bind the governed item-family bridge to the source-input manifest."""

    sources = manifest.get("sources")
    insurance = (
        sources.get(SOURCE_INSURANCE) if isinstance(sources, Mapping) else None
    )
    contract = (
        insurance.get("governed_job_scope_crosswalk")
        if isinstance(insurance, Mapping)
        else None
    )
    if not isinstance(contract, Mapping):
        raise CanonicalEvidenceError(
            "source-input manifest has no governed Insurance job-scope crosswalk"
        )
    expected_hash = str(contract.get("sha256") or "").casefold()
    if sha256.casefold() != expected_hash:
        raise CanonicalEvidenceError(
            f"Insurance scope mapping SHA-256 mismatch for {path}; "
            f"expected {expected_hash}, got {sha256.casefold()}"
        )
    expected_rows = contract.get("row_count")
    if isinstance(expected_rows, bool) or not isinstance(expected_rows, int):
        raise CanonicalEvidenceError(
            "Insurance scope mapping manifest row_count is invalid"
        )
    if len(mapping) != expected_rows:
        raise CanonicalEvidenceError(
            "Insurance scope mapping row count mismatch: "
            f"expected {expected_rows}, got {len(mapping)}"
        )
    versions = set(mapping.get("crosswalk_version", pd.Series(dtype=str)).astype(str))
    if versions != {str(contract.get("schema_version") or "")}:
        raise CanonicalEvidenceError(
            "Insurance scope mapping schema version does not match its manifest"
        )
    status_counts = mapping.get("mapping_status", pd.Series(dtype=str)).value_counts()
    for status, field in (
        ("approved", "approved_mapping_count"),
        ("quarantined", "quarantined_mapping_count"),
    ):
        expected = contract.get(field)
        if isinstance(expected, bool) or not isinstance(expected, int):
            raise CanonicalEvidenceError(
                f"Insurance scope mapping manifest {field} is invalid"
            )
        actual = int(status_counts.get(status, 0))
        if actual != expected:
            raise CanonicalEvidenceError(
                f"Insurance scope mapping {status} count mismatch: "
                f"expected {expected}, got {actual}"
            )


def _insurance_contract(
    manifest: Mapping[str, Any], field: str
) -> Mapping[str, Any]:
    """Return one governed Insurance auxiliary-artifact contract."""

    sources = manifest.get("sources")
    insurance = (
        sources.get(SOURCE_INSURANCE) if isinstance(sources, Mapping) else None
    )
    contract = insurance.get(field) if isinstance(insurance, Mapping) else None
    if not isinstance(contract, Mapping):
        raise CanonicalEvidenceError(
            f"source-input manifest has no governed Insurance {field} contract"
        )
    return contract


def _validate_insurance_scope_candidate_artifacts(
    manifest: Mapping[str, Any],
    *,
    candidate_path: Path,
    candidate_sha256: str,
    candidate: pd.DataFrame,
    base_mapping: pd.DataFrame,
    base_mapping_sha256: str,
    summary_path: Path,
    summary_sha256: str,
    summary: Mapping[str, Any],
) -> None:
    """Bind compiled decisions to their base mapping and accepted summary."""

    contract = _insurance_contract(
        manifest, "governed_job_scope_candidate_mapping"
    )
    expected_candidate_hash = str(contract.get("sha256") or "").casefold()
    if candidate_sha256.casefold() != expected_candidate_hash:
        raise CanonicalEvidenceError(
            f"Insurance scope candidate mapping SHA-256 mismatch for {candidate_path}; "
            f"expected {expected_candidate_hash}, got {candidate_sha256.casefold()}"
        )
    expected_rows = contract.get("row_count")
    if isinstance(expected_rows, bool) or not isinstance(expected_rows, int):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping manifest row_count is invalid"
        )
    if len(candidate) != expected_rows:
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping row count mismatch: "
            f"expected {expected_rows}, got {len(candidate)}"
        )
    expected_columns = contract.get("column_count")
    if isinstance(expected_columns, bool) or not isinstance(expected_columns, int):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping manifest column_count is invalid"
        )
    if len(candidate.columns) != expected_columns:
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping column count mismatch: "
            f"expected {expected_columns}, got {len(candidate.columns)}"
        )
    missing = sorted(
        (_INSURANCE_SCOPE_MAPPING_COLUMNS | _INSURANCE_SCOPE_CANDIDATE_COLUMNS)
        - set(candidate.columns)
    )
    if missing:
        raise CanonicalEvidenceError(
            f"Insurance scope candidate mapping missing columns: {missing}"
        )
    versions = set(candidate["candidate_mapping_version"].astype(str))
    expected_version = str(contract.get("schema_version") or "")
    if versions != {expected_version} or expected_version != (
        INSURANCE_SCOPE_CANDIDATE_MAPPING_VERSION
    ):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping schema version is unsupported"
        )
    compiler_versions = set(candidate["decision_compiler_version"].astype(str))
    expected_compiler = str(contract.get("compiler_version") or "")
    if compiler_versions != {expected_compiler} or expected_compiler != (
        INSURANCE_SCOPE_DECISION_COMPILER_VERSION
    ):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping compiler version is unsupported"
        )
    if set(base_mapping.columns) - set(candidate.columns):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping does not retain every base column"
        )
    if not base_mapping.equals(candidate.loc[:, list(base_mapping.columns)]):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping changed the immutable base mapping"
        )
    expected_base_hash = str(contract.get("base_mapping_sha256") or "").casefold()
    if base_mapping_sha256.casefold() != expected_base_hash:
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping is bound to a different base mapping"
        )

    summary_contract = contract.get("compilation_summary")
    if not isinstance(summary_contract, Mapping):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping manifest lacks its compilation summary"
        )
    expected_summary_hash = str(summary_contract.get("sha256") or "").casefold()
    if summary_sha256.casefold() != expected_summary_hash:
        raise CanonicalEvidenceError(
            f"Insurance scope compilation summary SHA-256 mismatch for {summary_path}; "
            f"expected {expected_summary_hash}, got {summary_sha256.casefold()}"
        )
    if summary.get("schema_version") != summary_contract.get("schema_version"):
        raise CanonicalEvidenceError(
            "Insurance scope compilation summary schema version is unsupported"
        )
    if summary.get("accepted") is not True:
        raise CanonicalEvidenceError(
            "Insurance scope decision compilation was not accepted"
        )
    summary_outputs = summary.get("output_sha256")
    if not isinstance(summary_outputs, Mapping) or (
        str(summary_outputs.get("candidate_mapping.v1.csv") or "").casefold()
        != candidate_sha256.casefold()
    ):
        raise CanonicalEvidenceError(
            "Insurance scope compilation summary does not bind the candidate mapping"
        )
    summary_inputs = summary.get("inputs")
    if not isinstance(summary_inputs, Mapping) or (
        str(summary_inputs.get("base_mapping_sha256") or "").casefold()
        != base_mapping_sha256.casefold()
    ):
        raise CanonicalEvidenceError(
            "Insurance scope compilation summary does not bind the base mapping"
        )
    summary_counts = summary.get("counts")
    if not isinstance(summary_counts, Mapping):
        raise CanonicalEvidenceError(
            "Insurance scope compilation summary lacks decision counts"
        )
    if int(summary_counts.get("invalid", -1)) != 0 or int(
        summary_counts.get("unexplained_decision_loss", -1)
    ) != 0:
        raise CanonicalEvidenceError(
            "Insurance scope compilation has invalid or unexplained decisions"
        )

    actual_counts = candidate["compiled_relationship_kind"].value_counts()
    count_contract = {
        "exact_mapping": "effective_exact_mapping_count",
        "component_relationship": "component_relationship_count",
        "assembly_candidate": "assembly_candidate_count",
        "rejected_candidate": "rejected_candidate_count",
        "unreviewed_candidate": "unreviewed_candidate_count",
    }
    for relationship_kind, field in count_contract.items():
        expected = contract.get(field)
        if isinstance(expected, bool) or not isinstance(expected, int):
            raise CanonicalEvidenceError(
                f"Insurance scope candidate mapping manifest {field} is invalid"
            )
        actual = int(actual_counts.get(relationship_kind, 0))
        if actual != expected:
            raise CanonicalEvidenceError(
                f"Insurance scope candidate {relationship_kind} count mismatch: "
                f"expected {expected}, got {actual}"
            )
    expected_deferred = contract.get("deferred_candidate_count")
    if isinstance(expected_deferred, bool) or not isinstance(
        expected_deferred, int
    ):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping manifest deferred_candidate_count "
            "is invalid"
        )
    actual_deferred = int(
        candidate["compiled_relationship_kind"]
        .isin({"deferred_candidate", "source_clarification_required"})
        .sum()
    )
    if actual_deferred != expected_deferred:
        raise CanonicalEvidenceError(
            "Insurance scope candidate deferred count mismatch: "
            f"expected {expected_deferred}, got {actual_deferred}"
        )
    expected_pending = contract.get("pending_human_signoff_count")
    if isinstance(expected_pending, bool) or not isinstance(expected_pending, int):
        raise CanonicalEvidenceError(
            "Insurance scope candidate mapping manifest pending count is invalid"
        )
    actual_pending = int(
        candidate["governance_status"].eq("pending_human_signoff").sum()
    )
    if actual_pending != expected_pending:
        raise CanonicalEvidenceError(
            "Insurance scope candidate pending-signoff count mismatch: "
            f"expected {expected_pending}, got {actual_pending}"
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


def _faster_freedom_component_shares(
    row: Mapping[str, object],
) -> tuple[dict[str, Decimal], list[str]]:
    """Return validated engineering share priors and any quarantine reasons."""

    shares: dict[str, Decimal] = {}
    reasons: list[str] = []
    for _, source_column, _ in _FASTER_FREEDOM_COMPONENT_PRIORS:
        raw_share = row.get(source_column)
        if _text_or_none(raw_share) is None:
            reasons.append(f"missing_{source_column}")
            continue
        share = _decimal_or_none(raw_share)
        if share is None:
            reasons.append(f"nonfinite_or_invalid_{source_column}")
            continue
        if share < 0:
            reasons.append(f"negative_{source_column}")
            continue
        shares[source_column] = share

    if not reasons:
        share_total = sum(shares.values(), Decimal("0"))
        if abs(share_total - Decimal("1")) > _COMPONENT_SHARE_SUM_TOLERANCE:
            reasons.append("component_share_priors_do_not_sum_to_one")
    if reasons:
        reasons.append("invalid_component_share_priors")
    return shares, reasons


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            return False
        return bool(value)
    return (_text_or_none(value) or "").casefold() in {"1", "true", "yes", "y"}


def _insurance_scope_mapping_by_family(
    source: pd.DataFrame,
    mapping: pd.DataFrame | None,
) -> dict[str, Mapping[str, object]]:
    """Validate and index the governed Insurance item-family scope bridge.

    The bridge is optional for library callers so existing diagnostic adapters
    remain usable.  When supplied, however, it must cover the exact source
    snapshot: unseen or stale family keys fail closed instead of silently
    falling back to a raw category label.
    """

    if mapping is None:
        return {}
    missing = sorted(_INSURANCE_SCOPE_MAPPING_COLUMNS - set(mapping.columns))
    if missing:
        raise CanonicalEvidenceError(
            f"Insurance scope mapping missing columns: {missing}"
        )
    if mapping.empty:
        raise CanonicalEvidenceError("Insurance scope mapping cannot be empty")
    family_values = mapping["source_item_family_id"].map(_text_or_none)
    if family_values.isna().any() or family_values.duplicated().any():
        raise CanonicalEvidenceError(
            "Insurance scope mapping family keys must be populated and unique"
        )
    source_families = {
        _text_or_none(value) for value in source.get("duplicate_family_id", ())
    } - {None}
    mapping_families = set(family_values.astype(str))
    if source_families != mapping_families:
        raise CanonicalEvidenceError(
            "Insurance scope mapping must cover the exact item-family snapshot; "
            f"missing={len(source_families - mapping_families)}, "
            f"extra={len(mapping_families - source_families)}"
        )

    indexed: dict[str, Mapping[str, object]] = {}
    human_review_references: set[str] = set()
    for row_number, row in enumerate(mapping.to_dict(orient="records"), start=2):
        family = _text_or_none(row.get("source_item_family_id"))
        assert family is not None
        version = _text_or_none(row.get("crosswalk_version"))
        if version != INSURANCE_SCOPE_MAPPING_VERSION:
            raise CanonicalEvidenceError(
                f"Insurance scope mapping row {row_number} has unsupported version "
                f"{version!r}"
            )
        if _text_or_none(row.get("source_system")) != SOURCE_INSURANCE:
            raise CanonicalEvidenceError(
                f"Insurance scope mapping row {row_number} has the wrong source system"
            )
        status = (_text_or_none(row.get("mapping_status")) or "").casefold()
        if status not in {"approved", "quarantined"}:
            raise CanonicalEvidenceError(
                f"Insurance scope mapping row {row_number} has invalid status {status!r}"
            )
        target_key = _scope_key(
            row.get("target_scope_namespace"),
            row.get("target_scope_catalog_version"),
            row.get("target_scope_id"),
        )
        if target_key != _text_or_none(row.get("target_canonical_scope_key")):
            raise CanonicalEvidenceError(
                f"Insurance scope mapping row {row_number} has a stale target key"
            )
        candidate_version = _text_or_none(row.get("candidate_mapping_version"))
        if candidate_version is not None:
            missing_candidate = sorted(
                _INSURANCE_SCOPE_CANDIDATE_COLUMNS - set(mapping.columns)
            )
            if missing_candidate:
                raise CanonicalEvidenceError(
                    "Insurance scope candidate mapping missing columns: "
                    f"{missing_candidate}"
                )
            if candidate_version != INSURANCE_SCOPE_CANDIDATE_MAPPING_VERSION:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} has unsupported "
                    f"candidate version {candidate_version!r}"
                )
            if _text_or_none(row.get("decision_compiler_version")) != (
                INSURANCE_SCOPE_DECISION_COMPILER_VERSION
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} has unsupported "
                    "decision compiler"
                )
            relationship_kind = _text_or_none(
                row.get("compiled_relationship_kind")
            )
            if relationship_kind not in _INSURANCE_SCOPE_RELATIONSHIP_KINDS:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} has invalid "
                    f"relationship kind {relationship_kind!r}"
                )
            compiled_status = _text_or_none(row.get("compiled_mapping_status"))
            governance_status = _text_or_none(row.get("governance_status"))
            candidate_pooling = _bool(row.get("cross_source_pooling_eligible"))
            signoff_required = _bool(row.get("human_signoff_required"))
            if relationship_kind == "exact_mapping":
                if compiled_status != "approved" or not candidate_pooling:
                    raise CanonicalEvidenceError(
                        f"Insurance scope mapping row {row_number} has an "
                        "unapproved exact relationship"
                    )
                if signoff_required or governance_status not in {
                    "human_reviewed",
                    "retained_existing_approval",
                }:
                    raise CanonicalEvidenceError(
                        f"Insurance scope mapping row {row_number} exact relationship "
                        "lacks completed governance"
                    )
            elif candidate_pooling:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} non-exact relationship "
                    "cannot pool across sources"
                )
            if relationship_kind == "component_relationship" and (
                compiled_status != "quarantined_component"
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} component relationship "
                    "must remain quarantined"
                )
            if relationship_kind == "assembly_candidate" and (
                compiled_status != "quarantined_assembly"
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} assembly relationship "
                    "must remain quarantined"
                )
        approved = status == "approved"
        method = _text_or_none(row.get("mapping_method"))
        authorization = _text_or_none(row.get("authorization_reference"))
        reviewer = _text_or_none(row.get("reviewed_by"))
        reviewed_at = _text_or_none(row.get("reviewed_at"))
        reasons = set(_reason_list(row.get("review_reason_codes_json")))
        human_reviewed = bool(
            authorization and authorization.startswith("review_decision:")
        )
        if human_reviewed:
            assert authorization is not None
            decision_id = authorization.removeprefix("review_decision:")
            if not decision_id:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} lacks a review decision ID"
                )
            if authorization in human_review_references:
                raise CanonicalEvidenceError(
                    "Insurance scope mapping review decision references must be unique"
                )
            human_review_references.add(authorization)
            if reviewer is None or re.match(
                r"automation\s*:", reviewer, flags=re.IGNORECASE
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} requires a "
                    "non-automation reviewer"
                )
            if method is None or re.match(
                r"automation\s*:", method, flags=re.IGNORECASE
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} requires a human "
                    "review method"
                )
            if re.search(r"name[\s_-]*only", method, flags=re.IGNORECASE):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} cannot use "
                    "name-only identity evidence"
                )
            if reviewed_at is None:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} lacks reviewed_at"
                )
            try:
                parsed_reviewed_at = datetime.fromisoformat(
                    reviewed_at.replace("Z", "+00:00")
                )
            except ValueError as exc:
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} has invalid reviewed_at"
                ) from exc
            if (
                parsed_reviewed_at.tzinfo is None
                or parsed_reviewed_at.utcoffset() is None
            ):
                raise CanonicalEvidenceError(
                    f"Insurance scope mapping row {row_number} reviewed_at must be "
                    "timezone-aware"
                )
        if approved:
            invariants = {
                "candidate_count": "1",
                "bridge_kind": "direct_unit",
                "unit_bridge_status": "exact",
                "unit_conversion_factor": "1",
                "action_bridge_status": "compatible",
                "manual_review_required": "false",
            }
            for field, expected in invariants.items():
                actual = (_text_or_none(row.get(field)) or "").casefold()
                if actual != expected:
                    raise CanonicalEvidenceError(
                        f"approved Insurance scope mapping row {row_number} "
                        f"violates {field}={expected!r}"
                    )
            confidence = _decimal_or_none(row.get("mapping_confidence"))
            if confidence is None or confidence <= 0 or confidence > 1:
                raise CanonicalEvidenceError(
                    f"approved Insurance scope mapping row {row_number} has invalid "
                    "mapping_confidence"
                )
            if reviewer is None or reviewed_at is None or authorization is None:
                raise CanonicalEvidenceError(
                    f"approved Insurance scope mapping row {row_number} lacks "
                    "review provenance"
                )
            if not human_reviewed:
                try:
                    parsed_automation_reviewed_at = datetime.fromisoformat(
                        reviewed_at.replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise CanonicalEvidenceError(
                        f"approved Insurance scope mapping row {row_number} has "
                        "invalid reviewed_at"
                    ) from exc
                if (
                    parsed_automation_reviewed_at.tzinfo is None
                    or parsed_automation_reviewed_at.utcoffset() is None
                ):
                    raise CanonicalEvidenceError(
                        f"approved Insurance scope mapping row {row_number} "
                        "reviewed_at must be timezone-aware"
                    )
            if human_reviewed:
                if "human_review_approved" not in reasons:
                    raise CanonicalEvidenceError(
                        f"approved Insurance scope mapping row {row_number} lacks its "
                        "human approval reason"
                    )
            elif (
                not reviewer.casefold().startswith("automation:")
                or method != "explicit_semantic_direct_rule.v1"
            ):
                raise CanonicalEvidenceError(
                    f"approved Insurance scope mapping row {row_number} has invalid "
                    "automation provenance"
                )
        elif human_reviewed:
            rejected = "human_review_rejected" in reasons
            deferred = "human_review_deferred" in reasons
            if rejected == deferred:
                raise CanonicalEvidenceError(
                    f"quarantined Insurance scope mapping row {row_number} must have "
                    "exactly one human reject/defer disposition"
                )
            if rejected and _bool(row.get("manual_review_required")):
                raise CanonicalEvidenceError(
                    f"rejected Insurance scope mapping row {row_number} must be terminal"
                )
            if deferred and not _bool(row.get("manual_review_required")):
                raise CanonicalEvidenceError(
                    f"deferred Insurance scope mapping row {row_number} must remain queued"
                )
        elif not _bool(row.get("manual_review_required")):
            raise CanonicalEvidenceError(
                f"quarantined Insurance scope mapping row {row_number} must require review"
            )
        indexed[family] = row
    return indexed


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
    scope_mapping: pd.DataFrame | None = None,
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

    scope_mapping_by_family = _insurance_scope_mapping_by_family(
        frame, scope_mapping
    )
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
        family = (
            _text_or_none(row.get("duplicate_family_id"))
            or _stable_id(
                "family",
                SOURCE_INSURANCE,
                row.get("category_normalized"),
                row.get("description_normalized"),
            )
        )
        bridge = scope_mapping_by_family.get(family)
        bridge_status = (
            (_text_or_none(bridge.get("mapping_status")) or "").casefold()
            if bridge is not None
            else None
        )
        compiled_relationship_kind = (
            _text_or_none(bridge.get("compiled_relationship_kind"))
            if bridge is not None
            else None
        )
        compiled_mapping_status = (
            _text_or_none(bridge.get("compiled_mapping_status"))
            if bridge is not None
            else None
        )
        relationship_governance_status = (
            _text_or_none(bridge.get("governance_status"))
            if bridge is not None
            else None
        )
        compiled_exact_approved = bool(
            compiled_relationship_kind == "exact_mapping"
            and compiled_mapping_status == "approved"
            and _bool(bridge.get("cross_source_pooling_eligible"))
            and not _bool(bridge.get("human_signoff_required"))
            and relationship_governance_status
            in {"human_reviewed", "retained_existing_approval"}
        ) if bridge is not None else False
        bridge_approved = bridge_status == "approved" or compiled_exact_approved
        if bridge is not None:
            comparisons = (
                ("category_normalized", row.get("category_normalized")),
                ("description_normalized", row.get("description_normalized")),
                (
                    "controlled_unit",
                    row.get("controlled_unit", row.get("normalized_unit")),
                ),
                ("work_action", row.get("work_action")),
            )
            for mapping_field, source_value in comparisons:
                if _text_or_none(bridge.get(mapping_field)) != _text_or_none(
                    source_value
                ):
                    raise CanonicalEvidenceError(
                        "Insurance scope mapping is stale for item family "
                        f"{family}: {mapping_field} changed"
                    )
        if bridge_approved and _normalized_unit(
            bridge.get("target_normalized_unit") if bridge is not None else None
        ) != normalized_unit:
            raise CanonicalEvidenceError(
                f"approved Insurance scope mapping has a unit mismatch for {family}"
            )
        canonical_scope_key = (
            _text_or_none(bridge.get("target_canonical_scope_key"))
            if bridge_approved and bridge is not None
            else None
        )
        if bridge is not None and _text_or_none(
            bridge.get("candidate_mapping_version")
        ):
            relationship_kind = compiled_relationship_kind
            relationship_status = compiled_mapping_status
            relationship_version = _text_or_none(
                bridge.get("candidate_mapping_version")
            )
            relationship_method = _text_or_none(
                bridge.get("decision_compiler_version")
            )
        elif bridge_approved and bridge is not None:
            relationship_kind = "exact_mapping"
            relationship_status = "approved"
            relationship_governance_status = "retained_existing_approval"
            relationship_version = _text_or_none(bridge.get("crosswalk_version"))
            relationship_method = _text_or_none(bridge.get("mapping_method"))
        else:
            relationship_kind = None
            relationship_status = None
            relationship_governance_status = None
            relationship_version = None
            relationship_method = None
        relationship_target_key = (
            _text_or_none(bridge.get("target_canonical_scope_key"))
            if bridge is not None
            and relationship_kind
            in {"exact_mapping", "component_relationship", "assembly_candidate"}
            else None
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
            if relationship_kind == "component_relationship" and actual_kind in {
                "unit_cost",
                "adjustment_unit_cost",
            }:
                compatible = False
                status = QUARANTINED
                reasons.append(
                    "component_relationship_excluded_from_all_in_base_head"
                )
            if relationship_kind == "assembly_candidate" and actual_kind in {
                "unit_cost",
                "adjustment_unit_cost",
            }:
                compatible = False
                status = QUARANTINED
                reasons.extend(
                    [
                        "assembly_recipe_required_for_scope_price",
                        "assembly_bom_quantities_not_established",
                    ]
                )
            if relationship_governance_status == "pending_human_signoff":
                reasons.append("scope_relationship_pending_human_signoff")
            if compatible:
                reasons = [f"compatible_insurance_{actual_kind}"]
            elif not reasons:
                reasons = ["source_row_not_training_eligible"]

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
                scope_bridge_status=(
                    "governed_approved"
                    if bridge_approved
                    else bridge_status
                    or _text_or_none(row.get("taxonomy_mapping_status"))
                ),
                scope_bridge_version=(
                    _text_or_none(bridge.get("crosswalk_version"))
                    if bridge is not None
                    else _text_or_none(row.get("taxonomy_mapping_method"))
                ),
                scope_bridge_method=(
                    _text_or_none(bridge.get("mapping_method"))
                    if bridge is not None
                    else _text_or_none(row.get("taxonomy_mapping_method"))
                ),
                scope_relationship_target_key=relationship_target_key,
                scope_relationship_kind=relationship_kind,
                scope_relationship_status=relationship_status,
                scope_relationship_governance_status=(
                    relationship_governance_status
                ),
                scope_relationship_version=relationship_version,
                scope_relationship_method=relationship_method,
                currency=(_text_or_none(row.get("currency")) or "USD").upper(),
                scope_id=scope_id,
                scope_namespace=scope_namespace,
                scope_catalog_version=scope_catalog_version,
                source_scope_key=_scope_key(
                    scope_namespace, scope_catalog_version, scope_id
                ),
                canonical_scope_key=canonical_scope_key,
                native_scope_status=(
                    "approved"
                    if "approved"
                    in (_text_or_none(row.get("taxonomy_mapping_status")) or "").casefold()
                    else "unresolved"
                ),
                native_scope_approval_semantic="insurance_namespace_only",
                prior_eligibility_scope=None,
                eligible_for_cross_source_scope_pooling=bridge_approved,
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
        base_record = _base_record(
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
        records.append(base_record)

        component_shares, component_share_reasons = (
            _faster_freedom_component_shares(row)
        )
        component_shares_valid = not component_share_reasons
        for (
            target_kind,
            share_column,
            component_partition,
        ) in _FASTER_FREEDOM_COMPONENT_PRIORS:
            share = component_shares.get(share_column)
            component_compatible = compatible and component_shares_valid
            component_status = (
                COMPATIBLE
                if component_compatible
                else QUARANTINED
                if compatible
                else status
            )
            component_reasons = list(reasons)
            if component_share_reasons:
                component_reasons = [
                    reason
                    for reason in component_reasons
                    if reason != "compatible_governed_prior_anchor"
                ]
                component_reasons.extend(component_share_reasons)
                component_reasons.append("component_share_prior_quarantined")
            component_reasons.append(
                "derived_from_engineering_planning_share_prior"
            )

            # The component shares are engineering/planning assumptions. They
            # may anchor the estimator, but never become supervised or
            # evaluation truth. An invalid pair fails closed for both targets.
            component_record = dict(base_record)
            component_record.update(
                evidence_record_id=_stable_id(
                    "evidence", source_record_id, target_kind
                ),
                target_kind=target_kind,
                compatibility_partition=component_partition,
                source_basis_value=(
                    original_basis_value * share
                    if component_shares_valid
                    and original_basis_value is not None
                    and share is not None
                    else None
                ),
                raw_target_value=(
                    raw_value * share
                    if component_shares_valid
                    and raw_value is not None
                    and share is not None
                    else None
                ),
                raw_target_value_unit=_target_value_unit(target_kind, unit),
                target_value=(
                    value * share
                    if component_shares_valid
                    and value is not None
                    and share is not None
                    else None
                ),
                target_value_unit=_target_value_unit(target_kind, unit),
                estimator_use=PRIOR_ANCHOR if component_compatible else EXCLUDED,
                training_eligible=False,
                evaluation_eligible=False,
                estimator_eligible=component_compatible,
                compatibility_status=component_status,
                reason_codes=_json_reasons(component_reasons),
            )
            records.append(component_record)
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
    insurance_scope_mapping: pd.DataFrame | None = None,
    insurance_scope_candidate_mapping: pd.DataFrame | None = None,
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
                scope_mapping=(
                    insurance_scope_candidate_mapping
                    if insurance_scope_candidate_mapping is not None
                    else insurance_scope_mapping
                ),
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
    insurance_scope_mapping_path: str | Path | None = None,
    insurance_scope_candidate_mapping_path: str | Path | None = None,
    insurance_scope_decision_summary_path: str | Path | None = None,
    faster_freedom_path: str | Path | None,
    k5_path: str | Path | None,
    realbooks_export_path: str | Path | None,
    realbooks_crosswalk_path: str | Path | None,
    realbooks_reviewed_item_sidecar_path: str | Path | None = None,
    realbooks_scope_catalog_path: str | Path = DEFAULT_REALBOOKS_SCOPE_CATALOG_PATH,
    required_sources: Iterable[str] = (),
    source_input_manifest_path: str | Path | None = None,
    scope_governance_state_path: str | Path = DEFAULT_SCOPE_GOVERNANCE_STATE_PATH,
    scope_decision_ledger_path: str | Path = DEFAULT_SCOPE_DECISION_LEDGER_PATH,
    allow_partial_sources: bool = False,
) -> CanonicalEvidenceBuildResult:
    """Load available artifacts and report optional private inputs cleanly.

    Missing optional sources produce a ``missing_optional`` status. When a
    governed source-input manifest is supplied, its ``required`` declarations
    are enforced unless the caller explicitly requests a diagnostic partial
    build. Present but invalid sources always raise; partial mode never weakens
    hash, shape, schema, or source-role integrity checks.
    """

    try:
        scope_state = json.loads(
            Path(scope_governance_state_path).read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise CanonicalEvidenceError(
            "scope mapping governance state is missing or unreadable"
        ) from exc
    if scope_state.get("schema_version") != "scope-mapping-governance-state.v2":
        raise CanonicalEvidenceError("scope mapping governance state is unsupported")
    try:
        validate_scope_state_ledger_binding_v2(
            scope_state,
            ledger_path=scope_decision_ledger_path,
            trusted_decision_set_sha256=(
                trusted_scope_decision_set_sha256()
            ),
        )
    except ScopeGovernanceError as exc:
        raise CanonicalEvidenceError(str(exc)) from exc
    ledger = scope_state.get("decision_ledger")
    queue_state = scope_state.get("queue")
    compiled_state = scope_state.get("compiled_candidate")
    if not all(
        isinstance(value, Mapping)
        for value in (ledger, queue_state, compiled_state)
    ):
        raise CanonicalEvidenceError("scope mapping governance state is malformed")
    if queue_state.get("unseen_or_stale_binding_count") != 0:
        raise CanonicalEvidenceError(
            "source mapping drift must be reviewed before canonical rebuild"
        )
    if ledger.get("decision_count") != 0 or compiled_state.get(
        "canonical_rebuild_allowed"
    ) is not True:
        raise CanonicalEvidenceError(
            "v2 scope decisions require a materialized exact active crosswalk "
            "before canonical evidence can rebuild"
        )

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

    insurance_scope_mapping: pd.DataFrame | None = None
    insurance_scope_mapping_hash: str | None = None
    insurance_scope_candidate_mapping: pd.DataFrame | None = None
    insurance_scope_candidate_mapping_hash: str | None = None
    insurance_scope_decision_summary: Mapping[str, Any] | None = None
    insurance_scope_decision_summary_hash: str | None = None
    if SOURCE_INSURANCE in frames:
        sources_contract = (
            source_input_manifest.get("sources")
            if isinstance(source_input_manifest, Mapping)
            else None
        )
        insurance_contract = (
            sources_contract.get(SOURCE_INSURANCE)
            if isinstance(sources_contract, Mapping)
            else None
        )
        mapping_contract = (
            insurance_contract.get("governed_job_scope_crosswalk")
            if isinstance(insurance_contract, Mapping)
            else None
        )
        mapping_required = (
            isinstance(mapping_contract, Mapping)
            and mapping_contract.get("required") is True
        )
        if insurance_scope_mapping_path is None:
            if mapping_required:
                raise RequiredPricingSourceMissing(
                    "Insurance evidence is present but its governed item-family "
                    "job-scope mapping path was not supplied"
                )
        elif not Path(insurance_scope_mapping_path).is_file():
            raise RequiredPricingSourceMissing(
                "Insurance evidence is present but its governed item-family "
                f"job-scope mapping is missing: {insurance_scope_mapping_path}"
            )
        else:
            mapping_path = Path(insurance_scope_mapping_path)
            insurance_scope_mapping = pd.read_csv(
                mapping_path, dtype=str, keep_default_na=False
            )
            insurance_scope_mapping_hash = sha256_file(mapping_path)
            adapter_hashes = set(
                insurance_scope_mapping.get(
                    "source_adapter_sha256", pd.Series(dtype=str)
                ).astype(str)
            )
            if adapter_hashes != {hashes[SOURCE_INSURANCE]}:
                raise CanonicalEvidenceError(
                    "Insurance scope mapping is not bound to the loaded source adapter"
                )
            if source_input_manifest is not None:
                _validate_insurance_scope_mapping_artifact(
                    source_input_manifest,
                    path=mapping_path,
                    sha256=insurance_scope_mapping_hash,
                    mapping=insurance_scope_mapping,
                )

        candidate_contract = (
            insurance_contract.get("governed_job_scope_candidate_mapping")
            if isinstance(insurance_contract, Mapping)
            else None
        )
        candidate_required = (
            isinstance(candidate_contract, Mapping)
            and candidate_contract.get("required") is True
        )
        if insurance_scope_candidate_mapping_path is None:
            if candidate_required:
                raise RequiredPricingSourceMissing(
                    "Insurance evidence is present but its governed compiled "
                    "scope-candidate mapping path was not supplied"
                )
        elif not Path(insurance_scope_candidate_mapping_path).is_file():
            raise RequiredPricingSourceMissing(
                "Insurance evidence is present but its governed compiled "
                "scope-candidate mapping is missing: "
                f"{insurance_scope_candidate_mapping_path}"
            )
        else:
            if insurance_scope_mapping is None or insurance_scope_mapping_hash is None:
                raise CanonicalEvidenceError(
                    "Insurance scope candidate mapping requires its immutable base mapping"
                )
            candidate_path = Path(insurance_scope_candidate_mapping_path)
            insurance_scope_candidate_mapping = pd.read_csv(
                candidate_path, dtype=str, keep_default_na=False
            )
            insurance_scope_candidate_mapping_hash = sha256_file(candidate_path)
            if insurance_scope_decision_summary_path is None or not Path(
                insurance_scope_decision_summary_path
            ).is_file():
                raise RequiredPricingSourceMissing(
                    "Insurance scope candidate mapping requires its compilation "
                    f"summary: {insurance_scope_decision_summary_path}"
                )
            decision_summary_path = Path(insurance_scope_decision_summary_path)
            try:
                insurance_scope_decision_summary = json.loads(
                    decision_summary_path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                raise CanonicalEvidenceError(
                    "Insurance scope compilation summary is unreadable"
                ) from exc
            if not isinstance(insurance_scope_decision_summary, Mapping):
                raise CanonicalEvidenceError(
                    "Insurance scope compilation summary root must be an object"
                )
            insurance_scope_decision_summary_hash = sha256_file(
                decision_summary_path
            )
            adapter_hashes = set(
                insurance_scope_candidate_mapping.get(
                    "source_adapter_sha256", pd.Series(dtype=str)
                ).astype(str)
            )
            if adapter_hashes != {hashes[SOURCE_INSURANCE]}:
                raise CanonicalEvidenceError(
                    "Insurance scope candidate mapping is not bound to the loaded "
                    "source adapter"
                )
            if source_input_manifest is not None:
                _validate_insurance_scope_candidate_artifacts(
                    source_input_manifest,
                    candidate_path=candidate_path,
                    candidate_sha256=insurance_scope_candidate_mapping_hash,
                    candidate=insurance_scope_candidate_mapping,
                    base_mapping=insurance_scope_mapping,
                    base_mapping_sha256=insurance_scope_mapping_hash,
                    summary_path=decision_summary_path,
                    summary_sha256=insurance_scope_decision_summary_hash,
                    summary=insurance_scope_decision_summary,
                )

    realbooks_export: CanonicalRealBooksRehabExport | None = None
    realbooks_ingestion: RehabIngestionResult | None = None
    realbooks_reviewed_sidecar_hash: str | None = None
    realbooks_review_decision_counts: dict[str, int] | None = None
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
        if realbooks_reviewed_item_sidecar_path is not None:
            sidecar_path = Path(realbooks_reviewed_item_sidecar_path)
            if not sidecar_path.is_file():
                raise RequiredPricingSourceMissing(
                    "RealBooks export is present but its reviewed item sidecar "
                    f"is missing: {sidecar_path}"
                )
            try:
                sidecar_rows = load_reviewed_item_sidecar(sidecar_path)
                realbooks_export = overlay_reviewed_item_sidecar(
                    export=realbooks_export,
                    sidecar_rows=sidecar_rows,
                    crosswalk=crosswalk,
                    catalog_path=realbooks_scope_catalog_path,
                )
            except ReviewedSidecarError as exc:
                raise CanonicalEvidenceError(
                    f"RealBooks reviewed item sidecar failed validation: {exc}"
                ) from exc
            realbooks_reviewed_sidecar_hash = sha256_file(sidecar_path)
            decision_counts = Counter(row.review_decision for row in sidecar_rows)
            realbooks_review_decision_counts = {
                decision.value: int(decision_counts[decision])
                for decision in SidecarDecision
            }
        realbooks_ingestion = RealBooksRehabAdapter(crosswalk).ingest(realbooks_export)

    result = build_canonical_pricing_evidence(
        insurance=frames.get(SOURCE_INSURANCE),
        insurance_scope_mapping=insurance_scope_mapping,
        insurance_scope_candidate_mapping=insurance_scope_candidate_mapping,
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
                detail=(
                    "authorized export and reviewed item sidecar validated by the "
                    "RealBooks rehab adapter"
                    if realbooks_reviewed_sidecar_hash is not None
                    else "authorized export validated by the RealBooks rehab adapter"
                ),
            )
        )
    final_statuses = tuple(
        sorted(statuses + loaded_statuses, key=lambda item: item.source_system)
    )
    summary = summarize_canonical_pricing_evidence(result.evidence, final_statuses)
    if realbooks_ingestion is not None:
        realbooks_evidence = result.evidence.loc[
            result.evidence["source_system"].eq(SOURCE_REALBOOKS)
        ]
        summary["realbooks_admission"] = {
            "reviewed_item_sidecar_sha256": realbooks_reviewed_sidecar_hash,
            "review_decision_counts": realbooks_review_decision_counts,
            "source_record_count": int(realbooks_ingestion.counts.total),
            "adapter_disposition_counts": realbooks_ingestion.counts.model_dump(
                mode="json"
            ),
            "admitted_system_allowance_count": int(
                (
                    realbooks_evidence["compatibility_partition"].eq(
                        "system_allowance_calibration"
                    )
                    & realbooks_evidence["estimator_eligible"]
                ).sum()
            ),
            "evaluation_truth_count": int(
                realbooks_evidence["evaluation_eligible"].sum()
            ),
            "unit_cost_training_count": int(
                (
                    realbooks_evidence["compatibility_partition"].isin(
                        {"base_unit_cost", "scope_job_cost"}
                    )
                    & realbooks_evidence["training_eligible"]
                ).sum()
            ),
            "permitted_analytical_use": (
                "system_allowance_calibration_only_when_adapter_admitted; "
                "never evaluation truth or unit-cost division"
            ),
        }
    if insurance_scope_mapping is not None:
        mapping_counts = insurance_scope_mapping["mapping_status"].value_counts()
        summary["insurance_scope_mapping"] = {
            "schema_version": INSURANCE_SCOPE_MAPPING_VERSION,
            "sha256": insurance_scope_mapping_hash,
            "item_family_count": int(len(insurance_scope_mapping)),
            "source_row_count": int(
                insurance_scope_mapping["source_row_count"].astype(int).sum()
            ),
            "approved_mapping_count": int(mapping_counts.get("approved", 0)),
            "quarantined_mapping_count": int(
                mapping_counts.get("quarantined", 0)
            ),
            "cross_source_pooling_evidence_count": int(
                result.evidence["eligible_for_cross_source_scope_pooling"].sum()
            ),
        }
    if insurance_scope_candidate_mapping is not None:
        relationship_counts = insurance_scope_candidate_mapping[
            "compiled_relationship_kind"
        ].value_counts()
        governance_counts = insurance_scope_candidate_mapping[
            "governance_status"
        ].value_counts()
        insurance_evidence = result.evidence.loc[
            result.evidence["source_system"].eq(SOURCE_INSURANCE)
        ]
        summary["insurance_scope_candidate_mapping"] = {
            "schema_version": INSURANCE_SCOPE_CANDIDATE_MAPPING_VERSION,
            "compiler_version": INSURANCE_SCOPE_DECISION_COMPILER_VERSION,
            "sha256": insurance_scope_candidate_mapping_hash,
            "compilation_summary_sha256": (
                insurance_scope_decision_summary_hash
            ),
            "item_family_count": int(len(insurance_scope_candidate_mapping)),
            "relationship_counts": {
                str(key): int(value)
                for key, value in sorted(relationship_counts.items())
            },
            "governance_counts": {
                str(key): int(value)
                for key, value in sorted(governance_counts.items())
            },
            "cross_source_pooling_evidence_count": int(
                insurance_evidence[
                    "eligible_for_cross_source_scope_pooling"
                ].sum()
            ),
            "component_relationship_evidence_count": int(
                insurance_evidence["scope_relationship_kind"]
                .eq("component_relationship")
                .sum()
            ),
            "assembly_candidate_evidence_count": int(
                insurance_evidence["scope_relationship_kind"]
                .eq("assembly_candidate")
                .sum()
            ),
            "component_or_assembly_base_rows_quarantined": int(
                (
                    insurance_evidence["scope_relationship_kind"].isin(
                        {"component_relationship", "assembly_candidate"}
                    )
                    & insurance_evidence["target_kind"].isin(
                        {"unit_cost", "adjustment_unit_cost"}
                    )
                    & insurance_evidence["compatibility_status"].eq(QUARANTINED)
                ).sum()
            ),
            "review_decision_effect": {
                "new_exact_mapping_family_count": int(
                    insurance_scope_decision_summary.get("counts", {}).get(
                        "exact_mappings_approved", 0
                    )
                )
                if insurance_scope_decision_summary is not None
                else 0,
                "component_family_count": int(
                    relationship_counts.get("component_relationship", 0)
                ),
                "assembly_family_count": int(
                    relationship_counts.get("assembly_candidate", 0)
                ),
                "base_rows_moved_from_all_in_admission_to_quarantine": int(
                    (
                        insurance_evidence["scope_relationship_kind"].isin(
                            {"component_relationship", "assembly_candidate"}
                        )
                        & insurance_evidence["target_kind"].isin(
                            {"unit_cost", "adjustment_unit_cost"}
                        )
                        & insurance_evidence["compatibility_status"].eq(
                            QUARANTINED
                        )
                    ).sum()
                ),
                "other_admission_changes": 0,
                "explanation": (
                    "Only reviewed component and assembly semantics alter "
                    "admission: their source-unit totals cannot represent all-in "
                    "scope prices. Component financial rows remain in their native "
                    "component partitions. Reject/defer decisions change no native "
                    "evidence eligibility, and pending decisions create no canonical "
                    "scope identity."
                ),
            },
            "production_eligible": bool(
                insurance_scope_decision_summary.get("production_eligible", False)
            )
            if insurance_scope_decision_summary is not None
            else False,
        }
    return CanonicalEvidenceBuildResult(
        evidence=result.evidence,
        source_statuses=final_statuses,
        summary=summary,
    )


def _component_reconciliation_audit(frame: pd.DataFrame) -> dict[str, object]:
    """Reconcile financial component rows to their source-record base values."""

    key = ["source_system", "source_record_id"]
    financial_components = {
        "material_unit_cost",
        "labor_unit_cost",
        "equipment_unit_cost",
    }
    base = frame.loc[
        frame["target_kind"].isin({"unit_cost", "adjustment_unit_cost"}),
        [*key, "target_value"],
    ].copy()
    components = frame.loc[
        frame["target_kind"].isin(financial_components),
        [*key, "target_value"],
    ].copy()
    if base.empty or components.empty:
        applicable = 0
        reconciled = 0
        failures: list[str] = []
        maximum_delta = 0.0
    else:
        base["base_count"] = 1
        base["base_value"] = pd.to_numeric(base["target_value"], errors="coerce")
        base_by_record = base.groupby(key, dropna=False, sort=False).agg(
            base_count=("base_count", "sum"),
            base_value=("base_value", "first"),
        )
        components["component_count"] = 1
        components["component_value"] = pd.to_numeric(
            components["target_value"], errors="coerce"
        )
        component_by_record = components.groupby(
            key, dropna=False, sort=False
        ).agg(
            component_count=("component_count", "sum"),
            populated_component_count=("component_value", "count"),
            component_total=("component_value", lambda values: values.sum(min_count=1)),
        )
        audit = base_by_record.join(component_by_record, how="inner").reset_index()
        applicable = len(audit)
        audit["delta"] = (audit["base_value"] - audit["component_total"]).abs()
        audit["failure_reason"] = ""
        audit.loc[audit["base_count"].ne(1), "failure_reason"] = (
            "base_count=" + audit["base_count"].astype(str)
        )
        missing_value = (
            audit["base_value"].isna()
            | audit["component_total"].isna()
            | audit["populated_component_count"].ne(audit["component_count"])
        )
        audit.loc[missing_value, "failure_reason"] = "missing_value"
        tolerance = float(_COMPONENT_RECONCILIATION_TOLERANCE) + 1e-9
        mismatch = audit["delta"].gt(tolerance) & audit[
            "failure_reason"
        ].eq("")
        if mismatch.any():
            audit.loc[mismatch, "failure_reason"] = audit.loc[
                mismatch, "delta"
            ].map(lambda value: f"delta={value:.12g}")
        failed = audit.loc[audit["failure_reason"].ne("")]
        failures = [
            f"{row.source_system}:{row.source_record_id}:{row.failure_reason}"
            for row in failed.head(10).itertuples(index=False)
        ]
        reconciled = int(audit["failure_reason"].eq("").sum())
        maximum_delta = (
            float(audit["delta"].max()) if audit["delta"].notna().any() else 0.0
        )
    return {
        "applicable_source_record_count": applicable,
        "reconciled_source_record_count": reconciled,
        "failure_count": applicable - reconciled,
        "maximum_absolute_delta": f"{maximum_delta:.12g}",
        "tolerance": format(_COMPONENT_RECONCILIATION_TOLERANCE, "f"),
        "failure_examples": failures,
    }


def _evidence_family_integrity_audit(frame: pd.DataFrame) -> dict[str, int]:
    """Audit the family key that prevents sibling rows gaining extra mass."""

    if frame.empty:
        return {
            "source_record_count": 0,
            "source_record_multi_family_count": 0,
            "duplicate_source_partition_count": 0,
            "source_record_without_final_disposition_count": 0,
        }
    by_record = frame.groupby(
        ["source_system", "source_record_id"], dropna=False
    )
    multi_family = by_record["evidence_family_id"].nunique(dropna=False).gt(1)
    duplicate_partition = frame.groupby(
        ["source_system", "source_record_id", "compatibility_partition"],
        dropna=False,
    ).size().gt(1)
    without_disposition = by_record["compatibility_status"].apply(
        lambda values: values.isna().all()
        or values.astype(str).str.strip().eq("").all()
    )
    return {
        "source_record_count": int(len(multi_family)),
        "source_record_multi_family_count": int(multi_family.sum()),
        "duplicate_source_partition_count": int(duplicate_partition.sum()),
        "source_record_without_final_disposition_count": int(
            without_disposition.sum()
        ),
    }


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
    if frame["evidence_family_id"].isna().any() or frame[
        "evidence_family_id"
    ].astype(str).str.strip().eq("").any():
        raise CanonicalEvidenceError("evidence_family_id must be populated")
    family_audit = _evidence_family_integrity_audit(frame)
    if family_audit["source_record_multi_family_count"]:
        raise CanonicalEvidenceError(
            "one source record cannot receive multiple evidence-family weights"
        )
    if family_audit["duplicate_source_partition_count"]:
        raise CanonicalEvidenceError(
            "sibling target rows cannot receive duplicate within-partition record mass"
        )
    if family_audit["source_record_without_final_disposition_count"]:
        raise CanonicalEvidenceError(
            "every source record requires a final compatibility disposition"
        )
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
    relationship_kind = frame["scope_relationship_kind"]
    unknown_relationships = sorted(
        set(relationship_kind.dropna().astype(str))
        - _INSURANCE_SCOPE_RELATIONSHIP_KINDS
    )
    if unknown_relationships:
        raise CanonicalEvidenceError(
            f"unknown scope relationship kinds: {unknown_relationships}"
        )
    has_relationship = relationship_kind.notna()
    for field in (
        "scope_relationship_status",
        "scope_relationship_governance_status",
        "scope_relationship_version",
        "scope_relationship_method",
    ):
        if (has_relationship & frame[field].isna()).any():
            raise CanonicalEvidenceError(
                f"scope relationship rows require populated {field}"
            )
    non_insurance_relationship = ~insurance & has_relationship
    if non_insurance_relationship.any():
        raise CanonicalEvidenceError(
            "compiled Insurance scope relationships cannot be attached to other sources"
        )
    related_key = frame["scope_relationship_target_key"]
    identity_relationship = relationship_kind.isin(
        {"exact_mapping", "component_relationship", "assembly_candidate"}
    )
    if (identity_relationship & related_key.isna()).any():
        raise CanonicalEvidenceError(
            "exact, component, and assembly relationships require a target scope key"
        )
    if (~identity_relationship & related_key.notna()).any():
        raise CanonicalEvidenceError(
            "rejected, deferred, and unreviewed candidates cannot claim a target relation"
        )
    exact_relationship = relationship_kind.eq("exact_mapping")
    if (
        exact_relationship
        & (
            frame["canonical_scope_key"].ne(related_key)
            | ~cross_source_pooling
        )
    ).any():
        raise CanonicalEvidenceError(
            "exact scope relationships require matching canonical identity and pooling"
        )
    component_or_assembly = relationship_kind.isin(
        {"component_relationship", "assembly_candidate"}
    )
    if (
        component_or_assembly
        & (frame["canonical_scope_key"].notna() | cross_source_pooling)
    ).any():
        raise CanonicalEvidenceError(
            "component and assembly relationships cannot become canonical job identity"
        )
    if (
        component_or_assembly
        & frame["compatibility_partition"].eq("scope_job_cost")
    ).any():
        raise CanonicalEvidenceError(
            "component and assembly relationships cannot enter the scope-job partition"
        )
    component_or_assembly_base = component_or_assembly & frame[
        "target_kind"
    ].isin({"unit_cost", "adjustment_unit_cost"})
    if (
        component_or_assembly_base
        & (
            frame["compatibility_status"].ne(QUARANTINED)
            | frame["training_eligible"]
            | frame["evaluation_eligible"]
            | frame["estimator_eligible"]
        )
    ).any():
        raise CanonicalEvidenceError(
            "component and assembly base rows must remain quarantined from all-in pricing"
        )
    pending_relationship = frame["scope_relationship_governance_status"].eq(
        "pending_human_signoff"
    )
    if (
        pending_relationship
        & (frame["canonical_scope_key"].notna() | cross_source_pooling)
    ).any():
        raise CanonicalEvidenceError(
            "pending scope decisions cannot create cross-source identity"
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
    if (
        realbooks
        & (
            ~frame["target_kind"].eq("system_allowance")
            | ~frame["compatibility_partition"].eq(
                "system_allowance_calibration"
            )
        )
    ).any():
        raise CanonicalEvidenceError(
            "RealBooks typical_cost may enter only the system-allowance target "
            "and calibration partition"
        )
    if (
        realbooks
        & frame["estimator_eligible"]
        & ~frame["estimator_use"].eq(CALIBRATION_TARGET)
    ).any():
        raise CanonicalEvidenceError(
            "eligible RealBooks allowances must remain calibration targets"
        )
    synthetic = frame["source_role"].astype(str).str.contains("synthetic", case=False, na=False)
    if (synthetic & estimator).any():
        raise CanonicalEvidenceError("synthetic evidence cannot enter the governed estimator")
    component_audit = _component_reconciliation_audit(frame)
    if component_audit["failure_count"]:
        raise CanonicalEvidenceError(
            "financial components do not reconcile to their source-record base values: "
            f"{component_audit['failure_examples']}"
        )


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
        "scope_relationship_kind_counts": counts("scope_relationship_kind"),
        "scope_relationship_status_counts": counts("scope_relationship_status"),
        "evidence_family_integrity": _evidence_family_integrity_audit(frame),
        "component_reconciliation": _component_reconciliation_audit(frame),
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

"""Compile reviewed Insurance scope decisions into governed candidate artifacts.

The deterministic v1 Insurance mapping remains immutable.  This compiler
validates a row-level semantic review against the exact review queue, source,
and target-catalog bindings, then emits a new candidate-mapping surface plus
separate decision partitions.  Component and assembly decisions are never
promoted to exact job mappings, and an assembly never receives an inferred
unit conversion.

The current review workbook intentionally records that governed human sign-off
is still required.  Such rows may be compiled as non-pooling candidates, but
only a fully signed, financially compatible exact mapping can become eligible
for cross-source pooling in the candidate artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Iterable, Mapping

from openpyxl import load_workbook
import pandas as pd

from realbooks_cost_model.pricing.insurance_scope_mapping import MAPPING_COLUMNS
from realbooks_cost_model.pricing.insurance_scope_review import (
    REVIEW_QUEUE_COLUMNS,
    REVIEW_QUEUE_VERSION,
)


COMPILER_VERSION = "insurance-job-scope-decision-compiler.v1"
CANDIDATE_MAPPING_VERSION = "insurance-job-scope-candidate-mapping.v1"
SUMMARY_VERSION = "insurance-job-scope-decision-compilation-summary.v1"
DECISION_SHEET = "Review Decisions"

SUBSTANTIVE_DISPOSITIONS = frozenset(
    {
        "approve_exact_mapping",
        "approve_component_relationship",
        "assembly_required",
        "reject_mapping",
        "defer",
        "needs_source_clarification",
    }
)
CONTROLLED_SOURCE_ACTIONS = frozenset(
    {
        "add_or_upgrade",
        "cleaning",
        "deduction_or_credit",
        "installation",
        "minimum_charge",
        "refinishing",
        "removal_or_demolition",
        "removal_plus_replacement",
        "remove_then_reinstall",
        "repair",
        "replacement",
        "unspecified",
    }
)
CONTROLLED_SOURCE_UNITS = frozenset(
    {
        "cubic_yard",
        "day",
        "each",
        "hour",
        "job",
        "linear_foot",
        "lump_sum",
        "opening",
        "square_foot",
    }
)
CONTROLLED_TARGET_ACTIONS = frozenset(
    {"full_replacement", "maintenance", "new_installation", "not_applicable", "repair"}
)
CONTROLLED_TARGET_UNITS = frozenset(
    {"cubic_yard", "each", "job", "opening", "square_foot"}
)
REVIEW_STATUSES = frozenset(
    {"analysis_complete_pending_governed_human_signoff", "human_review_complete"}
)

INPUT_HEADERS = (
    "Review Row",
    "Family ID",
    "Native Insurance Category",
    "Native Insurance Description",
    "Normalized Category",
    "Normalized Description",
    "Source Action",
    "Source Unit",
    "Material $/unit",
    "Labor $/unit",
    "Equipment $/unit",
    "Lump-sum $/unit",
    "Source Cost Coverage",
    "Financial Grain",
    "Target Scope ID",
    "Target Scope",
    "Target Operation",
    "Target Action",
    "Target Unit",
    "Target Material",
    "Unit Compatible",
    "Action Compatible",
    "Material/System Compatible",
    "Complete Job vs Component",
    "Additional Requirements",
    "Substantive Disposition",
    "Executable Ledger Recommendation",
    "Confidence",
    "Supporting Explanation",
    "Review Status",
    "Human Sign-off Required",
    "Base Mapping SHA-256",
    "Candidate Fingerprint SHA-256",
    "Source Workbook SHA-256",
    "Source Adapter SHA-256",
    "Target Catalog SHA-256",
)
OPTIONAL_INPUT_HEADERS = (
    "Decision ID",
    "Review Method",
    "Reviewed By",
    "Reviewed At",
    "Unit Conversion Factor",
)

_HEADER_TO_FIELD = {
    "Review Row": "review_row",
    "Family ID": "duplicate_family_id",
    "Native Insurance Category": "native_category",
    "Native Insurance Description": "native_description",
    "Normalized Category": "category_normalized",
    "Normalized Description": "description_normalized",
    "Source Action": "source_action",
    "Source Unit": "source_unit",
    "Material $/unit": "material_cost_per_unit",
    "Labor $/unit": "labor_cost_per_unit",
    "Equipment $/unit": "equipment_cost_per_unit",
    "Lump-sum $/unit": "lump_sum_cost_per_unit",
    "Source Cost Coverage": "source_cost_coverage",
    "Financial Grain": "financial_grain",
    "Target Scope ID": "target_scope_id",
    "Target Scope": "target_scope_name",
    "Target Operation": "target_operation",
    "Target Action": "target_action",
    "Target Unit": "target_unit",
    "Target Material": "target_material",
    "Unit Compatible": "unit_compatible",
    "Action Compatible": "action_compatible",
    "Material/System Compatible": "material_system_compatible",
    "Complete Job vs Component": "complete_job_vs_component",
    "Additional Requirements": "additional_requirements",
    "Substantive Disposition": "substantive_disposition",
    "Executable Ledger Recommendation": "executable_ledger_recommendation",
    "Confidence": "confidence",
    "Supporting Explanation": "supporting_explanation",
    "Review Status": "review_status",
    "Human Sign-off Required": "human_signoff_required",
    "Base Mapping SHA-256": "base_mapping_sha256",
    "Candidate Fingerprint SHA-256": "candidate_fingerprint_sha256",
    "Source Workbook SHA-256": "source_workbook_sha256",
    "Source Adapter SHA-256": "source_adapter_sha256",
    "Target Catalog SHA-256": "target_catalog_sha256",
    "Decision ID": "decision_id",
    "Review Method": "review_method",
    "Reviewed By": "reviewed_by",
    "Reviewed At": "reviewed_at",
    "Unit Conversion Factor": "requested_unit_conversion_factor",
}

DECISION_OUTPUT_COLUMNS = (
    "compiler_version",
    "candidate_mapping_version",
    "decision_file_sha256",
    "queue_file_sha256",
    "queue_version",
    "base_crosswalk_version",
    "base_mapping_sha256",
    "source_workbook_sha256",
    "source_adapter_sha256",
    "target_catalog_sha256",
    "review_row",
    "duplicate_family_id",
    "source_item_family_id",
    "source_category_key",
    "candidate_fingerprint_sha256",
    "native_category",
    "native_description",
    "category_normalized",
    "description_normalized",
    "source_action",
    "source_unit",
    "source_cost_coverage",
    "financial_grain",
    "target_scope_id",
    "target_scope_name",
    "target_operation",
    "target_action",
    "target_unit",
    "target_material",
    "unit_compatible",
    "action_compatible",
    "material_system_compatible",
    "complete_job_vs_component",
    "additional_requirements",
    "substantive_disposition",
    "executable_ledger_recommendation",
    "confidence",
    "supporting_explanation",
    "review_status",
    "human_signoff_required",
    "decision_id",
    "review_method",
    "reviewed_by",
    "reviewed_at",
    "governance_status",
    "compiled_relationship_kind",
    "compiled_mapping_status",
    "cross_source_pooling_eligible",
    "unit_conversion_factor",
    "compiler_reason_codes_json",
)

CANDIDATE_DECISION_COLUMNS = (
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
)
CANDIDATE_MAPPING_COLUMNS = MAPPING_COLUMNS + CANDIDATE_DECISION_COLUMNS

PARTITION_FILENAMES = {
    "approved_exact": "approved_exact_mappings.v1.csv",
    "approved_components": "approved_component_relationships.v1.csv",
    "assemblies": "assembly_candidates.v1.csv",
    "rejected": "rejected_mappings.v1.csv",
    "deferred": "deferred_mappings.v1.csv",
    "invalid": "invalid_or_conflicting_decisions.v1.csv",
}

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_COMPLETE_FINANCIAL_GRAINS = frozenset(
    {
        "all in scope unit cost",
        "complete all in scope unit cost",
        "complete job cost",
        "complete scope unit cost",
        "installed complete scope unit cost",
    }
)
_COMPLETE_SCOPE_GRAINS = frozenset(
    {"complete job", "complete scope", "complete scope level unit cost"}
)


class InsuranceScopeDecisionCompilerError(ValueError):
    """Raised when decision compilation violates a structural contract."""


@dataclass(frozen=True)
class CompiledInsuranceScopeDecisions:
    """Deterministic candidate mapping, decision partitions, and summary."""

    candidate_mapping: pd.DataFrame
    approved_exact: pd.DataFrame
    approved_components: pd.DataFrame
    assemblies: pd.DataFrame
    rejected: pd.DataFrame
    deferred: pd.DataFrame
    invalid: pd.DataFrame
    summary: dict[str, object]


def _text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _token(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _text(value).casefold()).strip()


def _bool_text(value: object) -> str | None:
    normalized = _text(value).casefold()
    if normalized in {"true", "yes", "1"}:
        return "true"
    if normalized in {"false", "no", "0"}:
        return "false"
    return None


def sha256_path(path: str | Path) -> str:
    """Return the SHA-256 digest of a local artifact."""

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dataframe_csv_bytes(frame: pd.DataFrame, columns: tuple[str, ...]) -> bytes:
    """Serialize a governed frame with exact columns and line endings."""

    if tuple(frame.columns) != columns:
        raise InsuranceScopeDecisionCompilerError(
            "compiled CSV columns do not match the governed schema"
        )
    buffer = io.StringIO(newline="")
    frame.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue().encode("utf-8")


def summary_json_bytes(summary: Mapping[str, object]) -> bytes:
    """Serialize the aggregate summary deterministically."""

    return (
        json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _normalize_headers(headers: Iterable[object]) -> list[str]:
    return [_text(value) for value in headers]


def _rows_from_matrix(matrix: list[list[object]]) -> pd.DataFrame:
    header_index = next(
        (
            index
            for index, row in enumerate(matrix[:20])
            if "Family ID" in _normalize_headers(row)
            and "Substantive Disposition" in _normalize_headers(row)
        ),
        None,
    )
    if header_index is None:
        raise InsuranceScopeDecisionCompilerError(
            "decision input has no recognizable Review Decisions header row"
        )
    headers = _normalize_headers(matrix[header_index])
    if len(headers) != len(set(headers)):
        raise InsuranceScopeDecisionCompilerError(
            "decision input contains duplicate column headers"
        )
    missing = sorted(set(INPUT_HEADERS) - set(headers))
    if missing:
        raise InsuranceScopeDecisionCompilerError(
            f"decision input is missing required columns: {missing}"
        )
    records: list[dict[str, str]] = []
    for values in matrix[header_index + 1 :]:
        padded = list(values) + [None] * max(0, len(headers) - len(values))
        raw = {header: padded[index] for index, header in enumerate(headers)}
        if not any(_text(value) for value in raw.values()):
            continue
        record = {
            field: _text(raw.get(header, ""))
            for header, field in _HEADER_TO_FIELD.items()
        }
        records.append(record)
    internal_columns = tuple(_HEADER_TO_FIELD.values())
    return pd.DataFrame(records, columns=internal_columns)


def load_reviewed_decisions(path: str | Path) -> pd.DataFrame:
    """Load the reviewed decision workbook or an exported decision CSV."""

    decision_path = Path(path)
    suffix = decision_path.suffix.casefold()
    if suffix == ".xlsx":
        try:
            workbook = load_workbook(
                decision_path, read_only=True, data_only=False
            )
        except (OSError, ValueError) as exc:
            raise InsuranceScopeDecisionCompilerError(
                f"could not read decision workbook {decision_path}: {exc}"
            ) from exc
        try:
            if DECISION_SHEET not in workbook.sheetnames:
                raise InsuranceScopeDecisionCompilerError(
                    f"decision workbook is missing sheet {DECISION_SHEET!r}"
                )
            worksheet = workbook[DECISION_SHEET]
            matrix = [list(row) for row in worksheet.iter_rows(values_only=True)]
        finally:
            workbook.close()
        return _rows_from_matrix(matrix)
    if suffix == ".csv":
        try:
            csv_frame = pd.read_csv(
                decision_path, dtype=object, keep_default_na=False, na_filter=False
            )
        except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            raise InsuranceScopeDecisionCompilerError(
                f"could not read decision CSV {decision_path}: {exc}"
            ) from exc
        matrix = [list(csv_frame.columns), *csv_frame.to_numpy(dtype=object).tolist()]
        return _rows_from_matrix(matrix)
    raise InsuranceScopeDecisionCompilerError(
        "decision input must be an .xlsx workbook or .csv export"
    )


def _require_columns(
    frame: pd.DataFrame, columns: tuple[str, ...], *, label: str
) -> None:
    if tuple(frame.columns) != columns:
        raise InsuranceScopeDecisionCompilerError(
            f"{label} columns do not match the governed schema"
        )


def _single(frame: pd.DataFrame, column: str, *, label: str) -> str:
    values = sorted({_text(value) for value in frame[column]})
    if len(values) != 1 or not values[0]:
        raise InsuranceScopeDecisionCompilerError(
            f"{label} must contain one populated {column}"
        )
    return values[0]


def _valid_sha(value: object) -> bool:
    return _SHA256_RE.fullmatch(_text(value)) is not None


def _invalid_record(
    row: Mapping[str, object],
    *,
    reasons: Iterable[str],
    decision_file_sha256: str,
    queue_file_sha256: str,
    queue_row: Mapping[str, object] | None = None,
) -> dict[str, str]:
    source = queue_row or {}
    return {
        "compiler_version": COMPILER_VERSION,
        "candidate_mapping_version": CANDIDATE_MAPPING_VERSION,
        "decision_file_sha256": decision_file_sha256,
        "queue_file_sha256": queue_file_sha256,
        "queue_version": _text(source.get("queue_version", "")),
        "base_crosswalk_version": _text(source.get("base_crosswalk_version", "")),
        "base_mapping_sha256": _text(row.get("base_mapping_sha256", "")),
        "source_workbook_sha256": _text(row.get("source_workbook_sha256", "")),
        "source_adapter_sha256": _text(row.get("source_adapter_sha256", "")),
        "target_catalog_sha256": _text(row.get("target_catalog_sha256", "")),
        "review_row": _text(row.get("review_row", "")),
        "duplicate_family_id": _text(row.get("duplicate_family_id", "")),
        "source_item_family_id": _text(source.get("source_item_family_id", "")),
        "source_category_key": _text(source.get("source_category_key", "")),
        "candidate_fingerprint_sha256": _text(
            row.get("candidate_fingerprint_sha256", "")
        ),
        "native_category": _text(row.get("native_category", "")),
        "native_description": _text(row.get("native_description", "")),
        "category_normalized": _text(row.get("category_normalized", "")),
        "description_normalized": _text(row.get("description_normalized", "")),
        "source_action": _text(row.get("source_action", "")),
        "source_unit": _text(row.get("source_unit", "")),
        "source_cost_coverage": _text(row.get("source_cost_coverage", "")),
        "financial_grain": _text(row.get("financial_grain", "")),
        "target_scope_id": _text(row.get("target_scope_id", "")),
        "target_scope_name": _text(row.get("target_scope_name", "")),
        "target_operation": _text(row.get("target_operation", "")),
        "target_action": _text(row.get("target_action", "")),
        "target_unit": _text(row.get("target_unit", "")),
        "target_material": _text(row.get("target_material", "")),
        "unit_compatible": _text(row.get("unit_compatible", "")),
        "action_compatible": _text(row.get("action_compatible", "")),
        "material_system_compatible": _text(
            row.get("material_system_compatible", "")
        ),
        "complete_job_vs_component": _text(
            row.get("complete_job_vs_component", "")
        ),
        "additional_requirements": _text(row.get("additional_requirements", "")),
        "substantive_disposition": _text(row.get("substantive_disposition", "")),
        "executable_ledger_recommendation": _text(
            row.get("executable_ledger_recommendation", "")
        ),
        "confidence": _text(row.get("confidence", "")),
        "supporting_explanation": _text(row.get("supporting_explanation", "")),
        "review_status": _text(row.get("review_status", "")),
        "human_signoff_required": _text(row.get("human_signoff_required", "")),
        "decision_id": _text(row.get("decision_id", "")),
        "review_method": _text(row.get("review_method", "")),
        "reviewed_by": _text(row.get("reviewed_by", "")),
        "reviewed_at": _text(row.get("reviewed_at", "")),
        "governance_status": "invalid",
        "compiled_relationship_kind": "invalid",
        "compiled_mapping_status": "invalid",
        "cross_source_pooling_eligible": "false",
        "unit_conversion_factor": "",
        "compiler_reason_codes_json": json.dumps(
            sorted(set(reasons)), separators=(",", ":")
        ),
    }


def _reviewer_errors(row: Mapping[str, object], *, signoff_required: str) -> list[str]:
    errors: list[str] = []
    human_fields = ("decision_id", "review_method", "reviewed_by", "reviewed_at")
    populated = [field for field in human_fields if _text(row.get(field, ""))]
    if populated and len(populated) != len(human_fields):
        errors.append("partially_filled_human_review_fields")
    if signoff_required == "true" and populated:
        errors.append("pending_review_contains_human_attestation")
    if signoff_required == "false":
        for field in human_fields:
            if not _text(row.get(field, "")):
                errors.append(f"missing_{field}")
        for field in ("review_method", "reviewed_by"):
            value = _text(row.get(field, ""))
            if re.match(r"automation\s*:", value, flags=re.IGNORECASE):
                errors.append(f"automation_{field}_not_allowed")
        if re.search(
            r"name[\s_-]*only",
            _text(row.get("review_method", "")),
            flags=re.IGNORECASE,
        ):
            errors.append("name_only_review_method_not_allowed")
        reviewed_at = _text(row.get("reviewed_at", ""))
        if reviewed_at:
            try:
                parsed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
            except ValueError:
                errors.append("invalid_reviewed_at")
            else:
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    errors.append("reviewed_at_must_be_timezone_aware")
    return errors


def _exact_financial_grain_errors(row: Mapping[str, object]) -> list[str]:
    errors: list[str] = []
    if _text(row.get("unit_compatible", "")).casefold() != "yes":
        errors.append("exact_mapping_unit_incompatible")
    if _text(row.get("action_compatible", "")).casefold() != "yes":
        errors.append("exact_mapping_action_incompatible")
    if not _token(row.get("material_system_compatible", "")).startswith("yes"):
        errors.append("exact_mapping_material_system_incompatible")
    if _token(row.get("financial_grain", "")) not in _COMPLETE_FINANCIAL_GRAINS:
        errors.append("exact_mapping_financial_grain_incomplete")
    if _token(row.get("complete_job_vs_component", "")) not in _COMPLETE_SCOPE_GRAINS:
        errors.append("exact_mapping_not_complete_scope")
    coverage = _token(row.get("source_cost_coverage", ""))
    if "material" not in coverage or "labor" not in coverage:
        errors.append("exact_mapping_missing_material_or_labor_coverage")
    return errors


def _semantic_contract(
    row: Mapping[str, object], *, signoff_required: str
) -> tuple[list[str], str, str, str, str, str]:
    disposition = _text(row.get("substantive_disposition", "")).casefold()
    errors: list[str] = []
    expected_executable = {
        "approve_exact_mapping": "approve",
        "approve_component_relationship": "defer",
        "assembly_required": "defer",
        "reject_mapping": "reject",
        "defer": "defer",
        "needs_source_clarification": "defer",
    }.get(disposition)
    if expected_executable is None:
        errors.append("unsupported_substantive_disposition")
        return errors, "invalid", "invalid", "false", "", "invalid"
    if _text(row.get("executable_ledger_recommendation", "")).casefold() != expected_executable:
        errors.append("executable_recommendation_mismatch")

    governance_status = (
        "pending_human_signoff"
        if signoff_required == "true"
        else "human_reviewed"
    )
    if disposition == "approve_exact_mapping":
        errors.extend(_exact_financial_grain_errors(row))
        if signoff_required != "false":
            errors.append("exact_mapping_requires_governed_human_signoff")
        errors.append("legacy_v1_exact_approval_requires_append_only_v2_decision")
        return (
            errors,
            "legacy_exact_candidate_non_executable",
            "quarantined",
            "false",
            "",
            "legacy_v1_review_retired",
        )
    if disposition == "approve_component_relationship":
        if _token(row.get("complete_job_vs_component", "")) in _COMPLETE_SCOPE_GRAINS:
            errors.append("component_relationship_claims_complete_job")
        return (
            errors,
            "component_relationship",
            "quarantined_component",
            "false",
            "1" if _text(row.get("unit_compatible", "")).casefold() == "yes" else "",
            governance_status,
        )
    if disposition == "assembly_required":
        if _text(row.get("requested_unit_conversion_factor", "")):
            errors.append("assembly_has_unsupported_unit_conversion")
        return errors, "assembly_candidate", "quarantined_assembly", "false", "", governance_status
    if disposition == "reject_mapping":
        return errors, "rejected_candidate", "rejected", "false", "", governance_status
    if disposition == "needs_source_clarification":
        return (
            errors,
            "source_clarification_required",
            "deferred",
            "false",
            "",
            governance_status,
        )
    return errors, "deferred_candidate", "deferred", "false", "", governance_status


def _validate_base_inputs(
    queue: pd.DataFrame,
    base_mapping: pd.DataFrame,
    catalog: pd.DataFrame,
    *,
    base_mapping_sha256: str,
    queue_file_sha256: str,
) -> tuple[dict[str, Mapping[str, object]], dict[str, Mapping[str, object]]]:
    _require_columns(queue, REVIEW_QUEUE_COLUMNS, label="review queue")
    _require_columns(base_mapping, MAPPING_COLUMNS, label="base mapping")
    if not _valid_sha(queue_file_sha256) or not _valid_sha(base_mapping_sha256):
        raise InsuranceScopeDecisionCompilerError("input SHA-256 value is invalid")
    if queue["duplicate_family_id"].duplicated().any():
        raise InsuranceScopeDecisionCompilerError("review queue family IDs are not unique")
    if base_mapping["duplicate_family_id"].duplicated().any():
        raise InsuranceScopeDecisionCompilerError("base mapping family IDs are not unique")
    if not queue["duplicate_family_id"].astype(str).equals(
        queue["source_item_family_id"].astype(str)
    ):
        raise InsuranceScopeDecisionCompilerError(
            "review queue source_item_family_id aliases changed"
        )
    if _single(queue, "queue_version", label="review queue") != REVIEW_QUEUE_VERSION:
        raise InsuranceScopeDecisionCompilerError("unsupported review queue version")
    if _single(queue, "base_mapping_sha256", label="review queue") != base_mapping_sha256:
        raise InsuranceScopeDecisionCompilerError("review queue has a stale base mapping hash")
    required_catalog = {"scope_id", "scope_name", "operation", "work_action", "unit", "material_class"}
    missing_catalog = sorted(required_catalog - set(catalog.columns))
    if missing_catalog:
        raise InsuranceScopeDecisionCompilerError(
            f"target catalog is missing columns: {missing_catalog}"
        )
    if catalog["scope_id"].astype(str).duplicated().any():
        raise InsuranceScopeDecisionCompilerError("target catalog scope IDs are not unique")
    queue_rows = {
        _text(row["duplicate_family_id"]): row
        for row in queue.to_dict(orient="records")
    }
    catalog_rows = {
        _text(row["scope_id"]): row for row in catalog.to_dict(orient="records")
    }
    return queue_rows, catalog_rows


def compile_reviewed_decisions(
    reviewed: pd.DataFrame,
    queue: pd.DataFrame,
    base_mapping: pd.DataFrame,
    catalog: pd.DataFrame,
    *,
    decision_file_sha256: str,
    queue_file_sha256: str,
    base_mapping_sha256: str,
) -> CompiledInsuranceScopeDecisions:
    """Validate, partition, and compile reviewed rows without mutating v1."""

    if not _valid_sha(decision_file_sha256):
        raise InsuranceScopeDecisionCompilerError("decision file SHA-256 is invalid")
    queue_rows, catalog_rows = _validate_base_inputs(
        queue,
        base_mapping,
        catalog,
        base_mapping_sha256=base_mapping_sha256,
        queue_file_sha256=queue_file_sha256,
    )
    expected_internal_columns = tuple(_HEADER_TO_FIELD.values())
    _require_columns(reviewed, expected_internal_columns, label="reviewed decisions")
    if reviewed.empty:
        raise InsuranceScopeDecisionCompilerError("reviewed decision input is empty")

    normalized = reviewed.copy()
    for column in normalized.columns:
        normalized[column] = normalized[column].map(_text)
    family_counts = normalized["duplicate_family_id"].value_counts()
    review_row_counts = normalized["review_row"].value_counts()
    fingerprint_counts = normalized["candidate_fingerprint_sha256"].value_counts()
    decision_id_counts = normalized.loc[
        normalized["decision_id"].ne(""), "decision_id"
    ].value_counts()

    partitions: dict[str, list[dict[str, str]]] = {
        key: [] for key in PARTITION_FILENAMES
    }
    valid_by_family: dict[str, dict[str, str]] = {}

    for row in normalized.to_dict(orient="records"):
        family = row["duplicate_family_id"]
        queue_row = queue_rows.get(family)
        reasons: list[str] = []
        if not family:
            reasons.append("missing_family_id")
        elif family_counts.get(family, 0) > 1:
            dispositions = set(
                normalized.loc[
                    normalized["duplicate_family_id"].eq(family),
                    "substantive_disposition",
                ]
            )
            reasons.append(
                "conflicting_duplicate_decisions"
                if len(dispositions) > 1
                else "duplicate_decision_for_family"
            )
        if not row["review_row"]:
            reasons.append("missing_review_row")
        elif review_row_counts.get(row["review_row"], 0) > 1:
            reasons.append("duplicate_review_row")
        if not row["candidate_fingerprint_sha256"]:
            reasons.append("missing_candidate_fingerprint")
        elif fingerprint_counts.get(row["candidate_fingerprint_sha256"], 0) > 1:
            reasons.append("duplicate_candidate_fingerprint")
        if row["decision_id"] and decision_id_counts.get(row["decision_id"], 0) > 1:
            reasons.append("duplicate_decision_id")
        if queue_row is None:
            reasons.append("unknown_queue_family")
        else:
            exact_queue_fields = {
                "base_mapping_sha256": "base_mapping_sha256",
                "source_workbook_sha256": "source_workbook_sha256",
                "source_adapter_sha256": "source_adapter_sha256",
                "target_catalog_sha256": "target_catalog_sha256",
                "candidate_fingerprint_sha256": "candidate_fingerprint_sha256",
                "category_normalized": "category_normalized",
                "description_normalized": "description_normalized",
                "source_action": "work_action",
                "source_unit": "controlled_unit",
                "target_scope_id": "target_scope_id",
                "target_scope_name": "target_scope_name",
                "target_operation": "target_operation",
                "target_action": "target_work_action",
                "target_unit": "target_normalized_unit",
            }
            for input_field, queue_field in exact_queue_fields.items():
                if row[input_field] != _text(queue_row[queue_field]):
                    reasons.append(f"stale_or_changed_{input_field}")
            if queue_row["duplicate_family_id"] != queue_row["source_item_family_id"]:
                reasons.append("queue_family_alias_changed")

        if row["source_action"] not in CONTROLLED_SOURCE_ACTIONS:
            reasons.append("uncontrolled_source_action")
        if row["source_unit"] not in CONTROLLED_SOURCE_UNITS:
            reasons.append("uncontrolled_source_unit")
        if row["target_action"] not in CONTROLLED_TARGET_ACTIONS:
            reasons.append("uncontrolled_target_action")
        if row["target_unit"] not in CONTROLLED_TARGET_UNITS:
            reasons.append("uncontrolled_target_unit")
        target = catalog_rows.get(row["target_scope_id"])
        if target is None:
            reasons.append("unknown_target_scope")
        else:
            target_pairs = {
                "target_scope_name": "scope_name",
                "target_operation": "operation",
                "target_action": "work_action",
                "target_material": "material_class",
            }
            unit_alias = {
                "sqft": "square_foot",
                "square_foot": "square_foot",
                "opening": "opening",
                "each": "each",
                "job": "job",
                "cubic_yard": "cubic_yard",
            }
            for input_field, catalog_field in target_pairs.items():
                if row[input_field] != _text(target[catalog_field]):
                    reasons.append(f"stale_catalog_{input_field}")
            expected_unit = unit_alias.get(_text(target["unit"]), "")
            if row["target_unit"] != expected_unit:
                reasons.append("stale_catalog_target_unit")

        for field in (
            "additional_requirements",
            "supporting_explanation",
            "confidence",
            "financial_grain",
            "complete_job_vs_component",
        ):
            if not row[field]:
                reasons.append(f"missing_{field}")
        if row["substantive_disposition"] not in SUBSTANTIVE_DISPOSITIONS:
            reasons.append("unsupported_substantive_disposition")
        if row["review_status"] not in REVIEW_STATUSES:
            reasons.append("unsupported_review_status")
        signoff_required = _bool_text(row["human_signoff_required"])
        if signoff_required is None:
            reasons.append("invalid_human_signoff_required")
            signoff_required = "true"
        if row["review_status"] == "human_review_complete" and signoff_required != "false":
            reasons.append("human_review_complete_still_requires_signoff")
        if (
            row["review_status"]
            == "analysis_complete_pending_governed_human_signoff"
            and signoff_required != "true"
        ):
            reasons.append("pending_review_missing_signoff_requirement")
        reasons.extend(_reviewer_errors(row, signoff_required=signoff_required))
        (
            semantic_errors,
            relationship_kind,
            mapping_status,
            pooling,
            factor,
            governance_status,
        ) = _semantic_contract(row, signoff_required=signoff_required)
        reasons.extend(semantic_errors)

        if reasons:
            partitions["invalid"].append(
                _invalid_record(
                    row,
                    reasons=reasons,
                    decision_file_sha256=decision_file_sha256,
                    queue_file_sha256=queue_file_sha256,
                    queue_row=queue_row,
                )
            )
            continue

        assert queue_row is not None
        compiled = _invalid_record(
            row,
            reasons=[],
            decision_file_sha256=decision_file_sha256,
            queue_file_sha256=queue_file_sha256,
            queue_row=queue_row,
        )
        compiled.update(
            {
                "governance_status": governance_status,
                "compiled_relationship_kind": relationship_kind,
                "compiled_mapping_status": mapping_status,
                "cross_source_pooling_eligible": pooling,
                "unit_conversion_factor": factor,
                "human_signoff_required": signoff_required,
                "compiler_reason_codes_json": "[]",
            }
        )
        disposition = row["substantive_disposition"]
        partition = {
            "approve_exact_mapping": "approved_exact",
            "approve_component_relationship": "approved_components",
            "assembly_required": "assemblies",
            "reject_mapping": "rejected",
            "defer": "deferred",
            "needs_source_clarification": "deferred",
        }[disposition]
        partitions[partition].append(compiled)
        valid_by_family[family] = compiled

    frames: dict[str, pd.DataFrame] = {}
    for key, rows in partitions.items():
        frame = pd.DataFrame(rows, columns=DECISION_OUTPUT_COLUMNS)
        if not frame.empty:
            frame = frame.sort_values(
                ["duplicate_family_id", "review_row"], kind="mergesort"
            ).reset_index(drop=True)
        frames[key] = frame

    candidate = base_mapping.copy(deep=True)
    for column in CANDIDATE_DECISION_COLUMNS:
        candidate[column] = ""
    for index, base_row in candidate.iterrows():
        family = _text(base_row["duplicate_family_id"])
        compiled = valid_by_family.get(family)
        candidate.at[index, "candidate_mapping_version"] = CANDIDATE_MAPPING_VERSION
        candidate.at[index, "decision_compiler_version"] = COMPILER_VERSION
        candidate.at[index, "decision_file_sha256"] = decision_file_sha256
        candidate.at[index, "decision_queue_sha256"] = queue_file_sha256
        if compiled is not None:
            candidate.at[index, "substantive_disposition"] = compiled[
                "substantive_disposition"
            ]
            candidate.at[index, "governance_status"] = compiled["governance_status"]
            candidate.at[index, "compiled_relationship_kind"] = compiled[
                "compiled_relationship_kind"
            ]
            candidate.at[index, "compiled_mapping_status"] = compiled[
                "compiled_mapping_status"
            ]
            candidate.at[index, "cross_source_pooling_eligible"] = compiled[
                "cross_source_pooling_eligible"
            ]
            candidate.at[index, "compiler_reason_codes_json"] = compiled[
                "compiler_reason_codes_json"
            ]
            candidate.at[index, "decision_confidence"] = compiled["confidence"]
            candidate.at[index, "decision_rationale"] = compiled[
                "supporting_explanation"
            ]
            candidate.at[index, "decision_additional_requirements"] = compiled[
                "additional_requirements"
            ]
            candidate.at[index, "human_signoff_required"] = compiled[
                "human_signoff_required"
            ]
        elif _text(base_row["mapping_status"]) == "approved":
            candidate.at[index, "substantive_disposition"] = (
                "previously_approved_exact_mapping"
            )
            candidate.at[index, "governance_status"] = "retained_existing_approval"
            candidate.at[index, "compiled_relationship_kind"] = "exact_mapping"
            candidate.at[index, "compiled_mapping_status"] = "approved"
            candidate.at[index, "cross_source_pooling_eligible"] = "true"
            candidate.at[index, "compiler_reason_codes_json"] = "[]"
            candidate.at[index, "human_signoff_required"] = "false"
        else:
            candidate.at[index, "substantive_disposition"] = "not_reviewed"
            candidate.at[index, "governance_status"] = "base_candidate_unchanged"
            candidate.at[index, "compiled_relationship_kind"] = "unreviewed_candidate"
            candidate.at[index, "compiled_mapping_status"] = _text(
                base_row["mapping_status"]
            )
            candidate.at[index, "cross_source_pooling_eligible"] = "false"
            candidate.at[index, "compiler_reason_codes_json"] = "[]"
            candidate.at[index, "human_signoff_required"] = _text(
                base_row["manual_review_required"]
            )
    candidate = candidate.loc[:, CANDIDATE_MAPPING_COLUMNS]

    partition_count = sum(len(frame) for frame in frames.values())
    input_partition_loss = len(normalized) - partition_count
    if input_partition_loss != 0:
        raise InsuranceScopeDecisionCompilerError(
            f"decision partitioning lost {input_partition_loss} input rows"
        )
    if not base_mapping.loc[:, MAPPING_COLUMNS].equals(
        candidate.loc[:, MAPPING_COLUMNS]
    ):
        raise InsuranceScopeDecisionCompilerError(
            "candidate compilation changed the original mapping columns"
        )
    reviewed_families = set(normalized["duplicate_family_id"])
    missing_queue_families = sorted(set(queue_rows) - reviewed_families)
    unknown_review_families = sorted(reviewed_families - set(queue_rows))
    unexplained_loss = len(missing_queue_families)
    previous_approved = base_mapping.loc[
        base_mapping["mapping_status"].eq("approved"), "duplicate_family_id"
    ].astype(str)
    retained = int(
        previous_approved.isin(candidate["duplicate_family_id"].astype(str)).sum()
    )

    output_hashes = {
        "candidate_mapping.v1.csv": hashlib.sha256(
            dataframe_csv_bytes(candidate, CANDIDATE_MAPPING_COLUMNS)
        ).hexdigest(),
        **{
            PARTITION_FILENAMES[key]: hashlib.sha256(
                dataframe_csv_bytes(frame, DECISION_OUTPUT_COLUMNS)
            ).hexdigest()
            for key, frame in frames.items()
        },
    }
    counts = {
        "rows_in_decision_file": len(normalized),
        "rows_reviewed": len(normalized) - len(frames["invalid"]),
        "exact_mappings_approved": len(frames["approved_exact"]),
        "component_relationships_approved": len(frames["approved_components"]),
        "assemblies_required": len(frames["assemblies"]),
        "rejected": len(frames["rejected"]),
        "deferred": len(frames["deferred"]),
        "invalid": len(frames["invalid"]),
        "previously_approved_mappings_retained": retained,
        "candidate_mapping_rows": len(candidate),
        "reviewed_family_count": len(reviewed_families),
        "queue_rows": len(queue),
        "queue_rows_without_decision": len(missing_queue_families),
        "decision_families_not_in_queue": len(unknown_review_families),
        "unexplained_decision_loss": unexplained_loss,
        "human_signoff_still_required": int(
            sum(
                int(frame["human_signoff_required"].eq("true").sum())
                for key, frame in frames.items()
                if key != "invalid"
            )
        ),
    }
    accepted = (
        counts["invalid"] == 0
        and counts["queue_rows_without_decision"] == 0
        and counts["decision_families_not_in_queue"] == 0
        and unexplained_loss == 0
    )
    summary: dict[str, object] = {
        "schema_version": SUMMARY_VERSION,
        "compiler_version": COMPILER_VERSION,
        "candidate_mapping_version": CANDIDATE_MAPPING_VERSION,
        "accepted": accepted,
        "production_eligible": (
            accepted
            and counts["human_signoff_still_required"] == 0
            and counts["exact_mappings_approved"] > 0
        ),
        "inputs": {
            "decision_file_sha256": decision_file_sha256,
            "queue_file_sha256": queue_file_sha256,
            "queue_version": _single(queue, "queue_version", label="review queue"),
            "base_crosswalk_version": _single(
                queue, "base_crosswalk_version", label="review queue"
            ),
            "base_mapping_sha256": base_mapping_sha256,
            "source_workbook_sha256": _single(
                queue, "source_workbook_sha256", label="review queue"
            ),
            "source_adapter_sha256": _single(
                queue, "source_adapter_sha256", label="review queue"
            ),
            "target_catalog_sha256": _single(
                queue, "target_catalog_sha256", label="review queue"
            ),
        },
        "counts": counts,
        "invariants": {
            "base_mapping_columns_unchanged": True,
            "component_relationships_cross_source_pooling_eligible": 0,
            "assembly_rows_with_unit_conversion": 0,
            "decision_partition_total": partition_count,
            "input_decision_partition_loss": input_partition_loss,
            "queue_rows_without_decision": missing_queue_families,
            "decision_families_not_in_queue": unknown_review_families,
            "decision_loss_explained": unexplained_loss == 0,
        },
        "output_sha256": dict(sorted(output_hashes.items())),
        "governance_note": (
            "Compilation accepts the semantic review as a versioned candidate "
            "artifact. Rows requiring human sign-off remain non-pooling and do "
            "not modify the original full mapping table."
        ),
    }
    return CompiledInsuranceScopeDecisions(
        candidate_mapping=candidate,
        approved_exact=frames["approved_exact"],
        approved_components=frames["approved_components"],
        assemblies=frames["assemblies"],
        rejected=frames["rejected"],
        deferred=frames["deferred"],
        invalid=frames["invalid"],
        summary=summary,
    )


def artifact_bytes(
    artifacts: CompiledInsuranceScopeDecisions,
) -> dict[str, bytes]:
    """Return every deterministic compiler output keyed by file name."""

    payloads = {
        "candidate_mapping.v1.csv": dataframe_csv_bytes(
            artifacts.candidate_mapping, CANDIDATE_MAPPING_COLUMNS
        ),
        PARTITION_FILENAMES["approved_exact"]: dataframe_csv_bytes(
            artifacts.approved_exact, DECISION_OUTPUT_COLUMNS
        ),
        PARTITION_FILENAMES["approved_components"]: dataframe_csv_bytes(
            artifacts.approved_components, DECISION_OUTPUT_COLUMNS
        ),
        PARTITION_FILENAMES["assemblies"]: dataframe_csv_bytes(
            artifacts.assemblies, DECISION_OUTPUT_COLUMNS
        ),
        PARTITION_FILENAMES["rejected"]: dataframe_csv_bytes(
            artifacts.rejected, DECISION_OUTPUT_COLUMNS
        ),
        PARTITION_FILENAMES["deferred"]: dataframe_csv_bytes(
            artifacts.deferred, DECISION_OUTPUT_COLUMNS
        ),
        PARTITION_FILENAMES["invalid"]: dataframe_csv_bytes(
            artifacts.invalid, DECISION_OUTPUT_COLUMNS
        ),
    }
    payloads["summary.v1.json"] = summary_json_bytes(artifacts.summary)
    return payloads


__all__ = [
    "CANDIDATE_MAPPING_COLUMNS",
    "CANDIDATE_MAPPING_VERSION",
    "COMPILER_VERSION",
    "CompiledInsuranceScopeDecisions",
    "DECISION_OUTPUT_COLUMNS",
    "INPUT_HEADERS",
    "OPTIONAL_INPUT_HEADERS",
    "PARTITION_FILENAMES",
    "SUMMARY_VERSION",
    "InsuranceScopeDecisionCompilerError",
    "artifact_bytes",
    "compile_reviewed_decisions",
    "dataframe_csv_bytes",
    "load_reviewed_decisions",
    "sha256_path",
    "summary_json_bytes",
]

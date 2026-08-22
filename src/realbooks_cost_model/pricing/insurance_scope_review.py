"""Human-review overlay for the governed Insurance job-scope crosswalk.

Candidate generation remains deterministic and immutable in
``insurance_scope_mapping``.  This module creates a review queue only for
unambiguous candidates whose unit, conversion factor, and work action already
pass the mechanical bridge gates.  Human decisions live in a separate ledger
and are bound to both the complete base mapping bytes and a row fingerprint.

Reviewers may approve, reject, or defer a queued candidate.  They cannot
change its target: a different target requires a new governed candidate and,
therefore, a new fingerprint.  Approvals for ambiguous, assembly-grain, unit-
incompatible, or action-incompatible candidates fail closed.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Mapping

import pandas as pd

from realbooks_cost_model.pricing.insurance_scope_mapping import (
    MAPPING_COLUMNS,
    MAPPING_VERSION,
    InsuranceScopeMappingError,
    mapping_csv_bytes,
)


REVIEW_QUEUE_VERSION = "insurance-job-scope-review-queue.v1"
REVIEW_LEDGER_VERSION = "insurance-job-scope-review-decisions.v1"
REVIEW_ELIGIBILITY_RULE = (
    "single_candidate_direct_unit_exact_factor_1_action_compatible.v1"
)
REVIEW_DECISIONS = frozenset({"approve", "reject", "defer"})

REVIEW_QUEUE_COLUMNS = (
    "queue_version",
    "base_crosswalk_version",
    "base_mapping_sha256",
    "source_workbook_sha256",
    "source_adapter_sha256",
    "target_catalog_sha256",
    "duplicate_family_id",
    "source_item_family_id",
    "source_category_key",
    "candidate_fingerprint_sha256",
    "review_eligibility_rule",
    "category_normalized",
    "description_normalized",
    "controlled_unit",
    "work_action",
    "source_row_count",
    "target_scope_id",
    "target_category",
    "target_scope_name",
    "target_normalized_unit",
    "target_operation",
    "target_work_action",
    "candidate_rule_id",
    "candidate_rule_kind",
    "candidate_count",
    "bridge_kind",
    "unit_bridge_status",
    "unit_conversion_factor",
    "action_bridge_status",
    "mapping_status",
    "review_decision",
    "review_decision_id",
    "review_mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_rationale",
)

REVIEW_DECISION_COLUMNS = (
    "ledger_version",
    "base_crosswalk_version",
    "base_mapping_sha256",
    "source_workbook_sha256",
    "source_adapter_sha256",
    "target_catalog_sha256",
    "duplicate_family_id",
    "source_category_key",
    "candidate_fingerprint_sha256",
    "target_scope_id",
    "review_decision",
    "review_decision_id",
    "review_mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_rationale",
)
REVIEW_MUTABLE_DECISION_COLUMNS = (
    "review_decision",
    "review_decision_id",
    "review_mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_rationale",
)

# These are the only fields a decision overlay may change.  Every source,
# candidate, target, bridge, and lineage field remains byte-for-byte identical
# to the validated base mapping.
REVIEW_GOVERNANCE_COLUMNS = frozenset(
    {
        "authorization_reference",
        "mapping_status",
        "mapping_confidence",
        "mapping_method",
        "manual_review_required",
        "review_reason_codes_json",
        "reviewed_by",
        "reviewed_at",
        "effective_from",
        "effective_to",
        "notes",
    }
)
FINGERPRINT_COLUMNS = tuple(
    column for column in MAPPING_COLUMNS if column not in REVIEW_GOVERNANCE_COLUMNS
)

_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class InsuranceScopeReviewError(InsuranceScopeMappingError):
    """Raised when a review queue, ledger, or effective mapping is invalid."""


def _text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value)


def _require_base_surface(mapping: pd.DataFrame) -> None:
    if tuple(mapping.columns) != MAPPING_COLUMNS:
        raise InsuranceScopeReviewError(
            "base mapping columns do not match the governed mapping schema"
        )
    families = mapping["duplicate_family_id"].map(_text)
    if families.eq("").any() or families.duplicated().any():
        raise InsuranceScopeReviewError(
            "base mapping family keys must be populated and unique"
        )
    if not families.equals(mapping["source_item_family_id"].map(_text)):
        raise InsuranceScopeReviewError(
            "source_item_family_id must remain an exact duplicate_family_id alias"
        )


def base_mapping_sha256(mapping: pd.DataFrame) -> str:
    """Return the digest of the exact deterministic base-mapping CSV bytes."""

    _require_base_surface(mapping)
    return hashlib.sha256(mapping_csv_bytes(mapping)).hexdigest()


def approval_eligible_mask(mapping: pd.DataFrame) -> pd.Series:
    """Return the governed human-approval eligibility mask.

    The rule is deliberately derived from row fields rather than source labels
    or a pinned row count.  It admits only current quarantines with exactly one
    candidate at the same unit grain and a compatible action.
    """

    _require_base_surface(mapping)
    text = mapping.astype(str)
    return (
        text["mapping_status"].eq("quarantined")
        & text["manual_review_required"].eq("true")
        & text["candidate_count"].eq("1")
        & text["bridge_kind"].eq("direct_unit")
        & text["unit_bridge_status"].eq("exact")
        & text["unit_conversion_factor"].eq("1")
        & text["action_bridge_status"].eq("compatible")
    )


def candidate_fingerprint_sha256(
    row: Mapping[str, object],
    *,
    mapping_sha256: str,
) -> str:
    """Bind an immutable candidate row to the complete base mapping snapshot."""

    if _SHA256_RE.fullmatch(mapping_sha256) is None:
        raise InsuranceScopeReviewError("base mapping SHA-256 is invalid")
    missing = sorted(set(FINGERPRINT_COLUMNS) - set(row))
    if missing:
        raise InsuranceScopeReviewError(
            f"candidate fingerprint row is missing columns: {missing}"
        )
    payload = {
        "base_mapping_sha256": mapping_sha256,
        "candidate": {column: _text(row[column]) for column in FINGERPRINT_COLUMNS},
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_review_queue(mapping: pd.DataFrame) -> pd.DataFrame:
    """Build the deterministic, human-readable queue of eligible candidates."""

    mapping_hash = base_mapping_sha256(mapping)
    eligible = mapping.loc[approval_eligible_mask(mapping)].copy()
    records: list[dict[str, str]] = []
    for row in eligible.to_dict(orient="records"):
        records.append(
            {
                "queue_version": REVIEW_QUEUE_VERSION,
                "base_crosswalk_version": _text(row["crosswalk_version"]),
                "base_mapping_sha256": mapping_hash,
                "source_workbook_sha256": _text(row["source_workbook_sha256"]),
                "source_adapter_sha256": _text(row["source_adapter_sha256"]),
                "target_catalog_sha256": _text(row["target_catalog_sha256"]),
                "duplicate_family_id": _text(row["duplicate_family_id"]),
                "source_item_family_id": _text(row["source_item_family_id"]),
                "source_category_key": _text(row["source_category_key"]),
                "candidate_fingerprint_sha256": candidate_fingerprint_sha256(
                    row,
                    mapping_sha256=mapping_hash,
                ),
                "review_eligibility_rule": REVIEW_ELIGIBILITY_RULE,
                "category_normalized": _text(row["category_normalized"]),
                "description_normalized": _text(row["description_normalized"]),
                "controlled_unit": _text(row["controlled_unit"]),
                "work_action": _text(row["work_action"]),
                "source_row_count": _text(row["source_row_count"]),
                "target_scope_id": _text(row["target_scope_id"]),
                "target_category": _text(row["target_category"]),
                "target_scope_name": _text(row["target_scope_name"]),
                "target_normalized_unit": _text(row["target_normalized_unit"]),
                "target_operation": _text(row["target_operation"]),
                "target_work_action": _text(row["target_work_action"]),
                "candidate_rule_id": _text(row["candidate_rule_id"]),
                "candidate_rule_kind": _text(row["candidate_rule_kind"]),
                "candidate_count": _text(row["candidate_count"]),
                "bridge_kind": _text(row["bridge_kind"]),
                "unit_bridge_status": _text(row["unit_bridge_status"]),
                "unit_conversion_factor": _text(row["unit_conversion_factor"]),
                "action_bridge_status": _text(row["action_bridge_status"]),
                "mapping_status": _text(row["mapping_status"]),
                "review_decision": "",
                "review_decision_id": "",
                "review_mapping_method": "",
                "reviewed_by": "",
                "reviewed_at": "",
                "review_rationale": "",
            }
        )
    return pd.DataFrame(records, columns=REVIEW_QUEUE_COLUMNS).sort_values(
        "duplicate_family_id", kind="mergesort"
    ).reset_index(drop=True)


def review_queue_csv_bytes(queue: pd.DataFrame) -> bytes:
    """Serialize a review queue deterministically."""

    if tuple(queue.columns) != REVIEW_QUEUE_COLUMNS:
        raise InsuranceScopeReviewError("review queue columns do not match its schema")
    buffer = io.StringIO(newline="")
    queue.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue().encode("utf-8")


def build_review_decision_template(queue: pd.DataFrame) -> pd.DataFrame:
    """Prefill immutable ledger bindings while leaving human fields blank.

    The template is directly usable as an incremental decision ledger.  Rows
    with all human fields blank are ignored; a reviewer may complete one or
    more rows without deleting the remaining pristine rows.
    """

    if tuple(queue.columns) != REVIEW_QUEUE_COLUMNS:
        raise InsuranceScopeReviewError("review queue columns do not match its schema")
    records: list[dict[str, str]] = []
    for row in queue.to_dict(orient="records"):
        records.append(
            {
                "ledger_version": REVIEW_LEDGER_VERSION,
                "base_crosswalk_version": _text(row["base_crosswalk_version"]),
                "base_mapping_sha256": _text(row["base_mapping_sha256"]),
                "source_workbook_sha256": _text(row["source_workbook_sha256"]),
                "source_adapter_sha256": _text(row["source_adapter_sha256"]),
                "target_catalog_sha256": _text(row["target_catalog_sha256"]),
                "duplicate_family_id": _text(row["duplicate_family_id"]),
                "source_category_key": _text(row["source_category_key"]),
                "candidate_fingerprint_sha256": _text(
                    row["candidate_fingerprint_sha256"]
                ),
                "target_scope_id": _text(row["target_scope_id"]),
                "review_decision": "",
                "review_decision_id": "",
                "review_mapping_method": "",
                "reviewed_by": "",
                "reviewed_at": "",
                "review_rationale": "",
            }
        )
    return pd.DataFrame(records, columns=REVIEW_DECISION_COLUMNS)


def review_decisions_csv_bytes(decisions: pd.DataFrame) -> bytes:
    """Serialize a decision ledger or blank decision template deterministically."""

    if tuple(decisions.columns) != REVIEW_DECISION_COLUMNS:
        raise InsuranceScopeReviewError(
            "review ledger columns do not match REVIEW_DECISION_COLUMNS"
        )
    buffer = io.StringIO(newline="")
    decisions.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue().encode("utf-8")


def empty_review_decisions() -> pd.DataFrame:
    """Return a header-only decision frame without fabricating a decision."""

    return pd.DataFrame(columns=REVIEW_DECISION_COLUMNS)


def load_review_decisions(path: str | Path) -> pd.DataFrame:
    """Load a human-authored review ledger while preserving all IDs as text."""

    ledger_path = Path(path)
    try:
        decisions = pd.read_csv(
            ledger_path,
            dtype=str,
            keep_default_na=False,
            na_filter=False,
        )
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise InsuranceScopeReviewError(
            f"could not read Insurance scope review ledger {ledger_path}: {exc}"
        ) from exc
    if tuple(decisions.columns) != REVIEW_DECISION_COLUMNS:
        raise InsuranceScopeReviewError(
            "review ledger columns do not match REVIEW_DECISION_COLUMNS"
        )
    return decisions


def _parse_reviewed_at(value: str, *, row_number: int) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InsuranceScopeReviewError(
            f"review ledger row {row_number} has an invalid reviewed_at"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise InsuranceScopeReviewError(
            f"review ledger row {row_number} reviewed_at must be timezone-aware"
        )
    return parsed


def _reason_codes(value: object) -> list[str]:
    text = _text(value)
    if not text:
        return []
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InsuranceScopeReviewError(
            "base mapping review_reason_codes_json is invalid"
        ) from exc
    if not isinstance(decoded, list) or not all(
        isinstance(reason, str) and reason for reason in decoded
    ):
        raise InsuranceScopeReviewError(
            "base mapping review_reason_codes_json must be a string array"
        )
    return decoded


def _review_reason_json(base_value: object, decision: str) -> str:
    if decision == "approve":
        reasons = ["human_review_approved"]
    else:
        reasons = _reason_codes(base_value)
        reasons.append(
            "human_review_rejected" if decision == "reject" else "human_review_deferred"
        )
    return json.dumps(sorted(set(reasons)), separators=(",", ":"))


def _validate_review_decisions(
    mapping: pd.DataFrame,
    decisions: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Mapping[str, object]], str]:
    _require_base_surface(mapping)
    if tuple(decisions.columns) != REVIEW_DECISION_COLUMNS:
        raise InsuranceScopeReviewError(
            "review ledger columns do not match REVIEW_DECISION_COLUMNS"
        )
    if decisions.isna().any(axis=None):
        raise InsuranceScopeReviewError("review ledger cannot contain null cells")
    mapping_hash = base_mapping_sha256(mapping)
    queue = build_review_queue(mapping)
    eligible = {
        _text(row["duplicate_family_id"]): row
        for row in queue.to_dict(orient="records")
    }
    source_rows = {
        _text(row["duplicate_family_id"]): row
        for row in mapping.to_dict(orient="records")
    }

    normalized = decisions.copy()
    for column in REVIEW_DECISION_COLUMNS:
        normalized[column] = normalized[column].astype(str).str.strip()
    mutable_filled = normalized[list(REVIEW_MUTABLE_DECISION_COLUMNS)].ne("")
    mutable_counts = mutable_filled.sum(axis=1)
    partial = mutable_counts.between(1, len(REVIEW_MUTABLE_DECISION_COLUMNS) - 1)
    if partial.any():
        row_number = int(partial.to_numpy().nonzero()[0][0]) + 2
        raise InsuranceScopeReviewError(
            f"review ledger row {row_number} has partially filled decision fields; "
            "complete every human field or leave all of them blank"
        )
    normalized = normalized.loc[
        mutable_counts.eq(len(REVIEW_MUTABLE_DECISION_COLUMNS))
    ].reset_index(drop=True)
    if normalized["duplicate_family_id"].duplicated().any():
        raise InsuranceScopeReviewError(
            "review ledger may contain only one decision per item family"
        )
    if normalized["review_decision_id"].duplicated().any():
        raise InsuranceScopeReviewError("review decision IDs must be unique")

    for row_number, decision_row in enumerate(
        normalized.to_dict(orient="records"), start=2
    ):
        family = decision_row["duplicate_family_id"]
        decision = decision_row["review_decision"].casefold()
        if decision not in REVIEW_DECISIONS:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} has invalid review_decision"
            )
        if decision_row["ledger_version"] != REVIEW_LEDGER_VERSION:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} has unsupported ledger_version"
            )
        if decision_row["base_crosswalk_version"] != MAPPING_VERSION:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} has a stale crosswalk version"
            )
        if decision_row["base_mapping_sha256"] != mapping_hash:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} has a stale base mapping hash"
            )
        if family not in source_rows:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} references an unknown item family"
            )
        if family not in eligible:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} is not approval eligible; "
                "ambiguous and incompatible candidates fail closed"
            )
        source_row = source_rows[family]
        queue_row = eligible[family]
        exact_fields = {
            "source_workbook_sha256": source_row["source_workbook_sha256"],
            "source_adapter_sha256": source_row["source_adapter_sha256"],
            "target_catalog_sha256": source_row["target_catalog_sha256"],
            "source_category_key": source_row["source_category_key"],
            "candidate_fingerprint_sha256": queue_row[
                "candidate_fingerprint_sha256"
            ],
            "target_scope_id": source_row["target_scope_id"],
        }
        for field, expected in exact_fields.items():
            if decision_row[field] != _text(expected):
                label = (
                    "target override"
                    if field == "target_scope_id"
                    else f"stale {field}"
                )
                raise InsuranceScopeReviewError(
                    f"review ledger row {row_number} has a {label}"
                )
        required = (
            "review_decision_id",
            "review_mapping_method",
            "reviewed_by",
            "reviewed_at",
            "review_rationale",
        )
        for field in required:
            if not decision_row[field]:
                raise InsuranceScopeReviewError(
                    f"review ledger row {row_number} requires {field}"
                )
        if re.match(
            r"automation\s*:", decision_row["reviewed_by"], flags=re.IGNORECASE
        ):
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} requires a non-automation reviewer"
            )
        review_method = decision_row["review_mapping_method"]
        if re.match(r"automation\s*:", review_method, flags=re.IGNORECASE):
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} requires a human review method"
            )
        if re.search(r"name[\s_-]*only", review_method, flags=re.IGNORECASE):
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} cannot use name-only identity "
                "evidence"
            )
        if len(decision_row["review_decision_id"]) > 200:
            raise InsuranceScopeReviewError(
                f"review ledger row {row_number} review_decision_id is too long"
            )
        _parse_reviewed_at(decision_row["reviewed_at"], row_number=row_number)
        decision_row["review_decision"] = decision

    return normalized, source_rows, mapping_hash


def apply_review_decisions(
    mapping: pd.DataFrame,
    decisions: pd.DataFrame,
) -> pd.DataFrame:
    """Overlay validated human decisions without changing candidate identity."""

    normalized, source_rows, _ = _validate_review_decisions(mapping, decisions)
    if normalized.empty:
        return mapping.copy(deep=True)

    effective = mapping.copy(deep=True)
    row_indexes = {
        _text(value): index
        for index, value in effective["duplicate_family_id"].items()
    }
    for row_number, decision_row in enumerate(
        normalized.to_dict(orient="records"), start=2
    ):
        family = decision_row["duplicate_family_id"]
        decision = decision_row["review_decision"].casefold()
        index = row_indexes[family]
        base_row = source_rows[family]
        reviewed_at = _parse_reviewed_at(
            decision_row["reviewed_at"], row_number=row_number
        )
        effective.at[index, "authorization_reference"] = (
            f"review_decision:{decision_row['review_decision_id']}"
        )
        effective.at[index, "mapping_status"] = (
            "approved" if decision == "approve" else "quarantined"
        )
        effective.at[index, "mapping_confidence"] = (
            "1.0000" if decision == "approve" else ""
        )
        effective.at[index, "mapping_method"] = decision_row[
            "review_mapping_method"
        ]
        effective.at[index, "manual_review_required"] = (
            "true" if decision == "defer" else "false"
        )
        effective.at[index, "review_reason_codes_json"] = _review_reason_json(
            base_row["review_reason_codes_json"], decision
        )
        effective.at[index, "reviewed_by"] = decision_row["reviewed_by"]
        effective.at[index, "reviewed_at"] = decision_row["reviewed_at"]
        effective.at[index, "effective_from"] = reviewed_at.date().isoformat()
        effective.at[index, "effective_to"] = ""
        effective.at[index, "notes"] = decision_row["review_rationale"]

    validate_effective_mapping(mapping, effective, normalized)
    return effective


def validate_effective_mapping(
    base_mapping: pd.DataFrame,
    effective_mapping: pd.DataFrame,
    decisions: pd.DataFrame,
) -> None:
    """Validate that the effective mapping is the exact authorized overlay."""

    normalized, _, _ = _validate_review_decisions(base_mapping, decisions)
    _require_base_surface(effective_mapping)
    if len(base_mapping) != len(effective_mapping):
        raise InsuranceScopeReviewError("effective mapping row count changed")
    if not base_mapping["duplicate_family_id"].equals(
        effective_mapping["duplicate_family_id"]
    ):
        raise InsuranceScopeReviewError("effective mapping family order changed")
    immutable = [
        column
        for column in MAPPING_COLUMNS
        if column not in REVIEW_GOVERNANCE_COLUMNS
    ]
    if not base_mapping[immutable].equals(effective_mapping[immutable]):
        raise InsuranceScopeReviewError(
            "effective mapping changed source, candidate, target, bridge, or "
            "hash fields"
        )

    # Reconstruct without recursive validation and compare every governance cell.
    expected = base_mapping.copy(deep=True)
    indexes = {
        _text(value): index
        for index, value in expected["duplicate_family_id"].items()
    }
    base_rows = {
        _text(row["duplicate_family_id"]): row
        for row in base_mapping.to_dict(orient="records")
    }
    for row_number, row in enumerate(normalized.to_dict(orient="records"), start=2):
        family = row["duplicate_family_id"]
        decision = row["review_decision"].casefold()
        index = indexes[family]
        reviewed_at = _parse_reviewed_at(row["reviewed_at"], row_number=row_number)
        values = {
            "authorization_reference": f"review_decision:{row['review_decision_id']}",
            "mapping_status": "approved" if decision == "approve" else "quarantined",
            "mapping_confidence": "1.0000" if decision == "approve" else "",
            "mapping_method": row["review_mapping_method"],
            "manual_review_required": "true" if decision == "defer" else "false",
            "review_reason_codes_json": _review_reason_json(
                base_rows[family]["review_reason_codes_json"], decision
            ),
            "reviewed_by": row["reviewed_by"],
            "reviewed_at": row["reviewed_at"],
            "effective_from": reviewed_at.date().isoformat(),
            "effective_to": "",
            "notes": row["review_rationale"],
        }
        for column, value in values.items():
            expected.at[index, column] = value
    if not expected.equals(effective_mapping):
        raise InsuranceScopeReviewError(
            "effective mapping does not match the authorized decision overlay"
        )


def decision_counts(decisions: pd.DataFrame) -> dict[str, int]:
    """Return aggregate-only ledger disposition counts for CLI reporting."""

    if tuple(decisions.columns) != REVIEW_DECISION_COLUMNS:
        raise InsuranceScopeReviewError(
            "review ledger columns do not match REVIEW_DECISION_COLUMNS"
        )
    counts = decisions["review_decision"].astype(str).str.casefold().value_counts()
    return {
        decision: int(counts.get(decision, 0))
        for decision in sorted(REVIEW_DECISIONS)
    }


__all__ = [
    "FINGERPRINT_COLUMNS",
    "REVIEW_DECISION_COLUMNS",
    "REVIEW_DECISIONS",
    "REVIEW_ELIGIBILITY_RULE",
    "REVIEW_GOVERNANCE_COLUMNS",
    "REVIEW_LEDGER_VERSION",
    "REVIEW_MUTABLE_DECISION_COLUMNS",
    "REVIEW_QUEUE_COLUMNS",
    "REVIEW_QUEUE_VERSION",
    "InsuranceScopeReviewError",
    "apply_review_decisions",
    "approval_eligible_mask",
    "base_mapping_sha256",
    "build_review_decision_template",
    "build_review_queue",
    "candidate_fingerprint_sha256",
    "decision_counts",
    "empty_review_decisions",
    "load_review_decisions",
    "review_decisions_csv_bytes",
    "review_queue_csv_bytes",
    "validate_effective_mapping",
]

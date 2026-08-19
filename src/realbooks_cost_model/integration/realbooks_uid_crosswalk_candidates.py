"""Build review-only RealBooks production-UID mapping candidates.

This module never promotes a normalized-label match to an approved identity.
It uses actual ``RehabCategory`` and ``RehabProperty`` UIDs from one canonical
private export, but emits only quarantined/unmatched crosswalk candidates and a
separate item-level review queue.  A human-reviewed sidecar must make any later
identity decision.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from realbooks_cost_model.integration.realbooks_rehab import (
    CROSSWALK_COLUMNS,
    CanonicalRealBooksRehabExport,
    RehabCategoryRecord,
    RehabPropertyRecord,
    compute_taxonomy_snapshot_sha256,
)


GENERATOR_VERSION = "realbooks-production-uid-crosswalk-candidate-builder.v1"
SUMMARY_SCHEMA_VERSION = "realbooks-production-uid-crosswalk-review-summary.v1"
ITEM_REVIEW_QUEUE_VERSION = "realbooks-item-scope-review-queue.v1"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

ITEM_REVIEW_COLUMNS = (
    "queue_version",
    "source_snapshot_hash",
    "catalog_version",
    "rehab_calculation_item_uid",
    "source_record_id",
    "source_row",
    "raw_category_name",
    "raw_property_name",
    "raw_property_display_name",
    "candidate_rank",
    "candidate_count",
    "candidate_scope_id",
    "candidate_rehab_category_uid",
    "candidate_rehab_category_name",
    "candidate_rehab_property_uid",
    "candidate_rehab_property_name",
    "candidate_rehab_property_display_name",
    "candidate_rehab_property_unit",
    "mapping_status",
    "reason_code",
    "mapping_method",
    "manual_review_required",
    "review_decision",
    "reviewed_scope_id",
    "reviewed_rehab_category_uid",
    "reviewed_rehab_property_uid",
    "reviewed_unit",
    "review_mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_notes",
)


class CandidateBuildError(ValueError):
    """Raised when candidate generation cannot proceed deterministically."""


@dataclass(frozen=True)
class CatalogScope:
    """One active governed scope from the tracked Faster Freedom catalog."""

    catalog_version: str
    effective_date: date
    scope_id: str
    category_raw: str
    scope_name_raw: str
    unit_raw: str

    @property
    def category_normalized(self) -> str:
        return normalize_label(self.category_raw)

    @property
    def scope_name_normalized(self) -> str:
        return normalize_label(self.scope_name_raw)


@dataclass(frozen=True)
class ProductionCandidate:
    """One active production category/property pair with unchanged labels."""

    category: RehabCategoryRecord
    rehab_property: RehabPropertyRecord
    category_labels_normalized: frozenset[str]
    property_labels_normalized: frozenset[str]


@dataclass(frozen=True)
class CandidateArtifacts:
    """Deterministic private artifact payloads and their safe summary."""

    crosswalk_rows: tuple[dict[str, str], ...]
    item_review_rows: tuple[dict[str, str], ...]
    crosswalk_csv: str
    item_review_csv: str
    summary: Mapping[str, Any]
    summary_json: str


def normalize_label(value: str | None) -> str:
    """Normalize case, accents, punctuation, and whitespace without fuzzy edits."""

    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKD", value).casefold().replace("&", " and ")
    normalized = "".join(
        character for character in normalized if not unicodedata.combining(character)
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", normalized).split())


def sha256_file(path: str | Path) -> str:
    """Return the lowercase SHA-256 of one file without reading it into memory."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(payload: str) -> str:
    """Return the SHA-256 of a deterministic UTF-8 artifact payload."""

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _required_text(row: Mapping[str, str | None], field: str, row_number: int) -> str:
    value = row.get(field)
    if value is None or not value.strip():
        raise CandidateBuildError(f"catalog row {row_number} has blank {field}")
    return value


def _parse_catalog_active(value: str | None, row_number: int) -> bool:
    normalized = (value or "").strip().casefold()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise CandidateBuildError(
        f"catalog row {row_number} active must be true/false or 1/0"
    )


def load_catalog_scopes(
    path: str | Path, *, expected_catalog_version: str
) -> tuple[CatalogScope, ...]:
    """Load active scopes from the tracked catalog and reject identity ambiguity."""

    source = Path(path)
    if not source.is_file():
        raise CandidateBuildError(f"tracked Faster Freedom catalog is missing: {source}")
    required = {
        "catalog_version",
        "effective_date",
        "scope_id",
        "category",
        "scope_name",
        "unit",
        "active",
    }
    scopes: list[CatalogScope] = []
    seen_scope_ids: set[str] = set()
    with source.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise CandidateBuildError("tracked Faster Freedom catalog has no header")
        missing = sorted(required - set(reader.fieldnames))
        if missing:
            raise CandidateBuildError(f"tracked catalog missing columns: {missing}")
        for row_number, row in enumerate(reader, start=2):
            catalog_version = _required_text(row, "catalog_version", row_number)
            scope_id = _required_text(row, "scope_id", row_number)
            if scope_id in seen_scope_ids:
                raise CandidateBuildError(f"catalog has duplicate scope_id: {scope_id}")
            seen_scope_ids.add(scope_id)
            if catalog_version != expected_catalog_version:
                raise CandidateBuildError(
                    "canonical export catalog_version does not match the tracked catalog"
                )
            try:
                effective_date = date.fromisoformat(
                    _required_text(row, "effective_date", row_number)
                )
            except ValueError as exc:
                raise CandidateBuildError(
                    f"catalog row {row_number} effective_date is not ISO-8601"
                ) from exc
            active = _parse_catalog_active(row.get("active"), row_number)
            category = _required_text(row, "category", row_number)
            scope_name = _required_text(row, "scope_name", row_number)
            unit = _required_text(row, "unit", row_number)
            if active:
                scopes.append(
                    CatalogScope(
                        catalog_version=catalog_version,
                        effective_date=effective_date,
                        scope_id=scope_id,
                        category_raw=category,
                        scope_name_raw=scope_name,
                        unit_raw=unit,
                    )
                )
    return tuple(sorted(scopes, key=lambda scope: scope.scope_id))


def _normalized_values(values: Iterable[str | None]) -> frozenset[str]:
    normalized = {normalize_label(value) for value in values}
    normalized.discard("")
    return frozenset(normalized)


def production_candidates(
    export: CanonicalRealBooksRehabExport,
) -> tuple[ProductionCandidate, ...]:
    """Return active, relationship-valid production category/property pairs."""

    categories = {category.uid: category for category in export.rehab_categories}
    candidates: list[ProductionCandidate] = []
    for rehab_property in export.rehab_properties:
        category = categories.get(rehab_property.category_id)
        if category is None:
            raise CandidateBuildError(
                "canonical export contains a RehabProperty with no RehabCategory"
            )
        if not category.is_active or not rehab_property.is_active:
            continue
        category_labels = _normalized_values((category.name, category.display_name))
        property_labels = _normalized_values(
            (rehab_property.name, rehab_property.display_name)
        )
        if not category_labels or not property_labels:
            raise CandidateBuildError(
                "active production category/property has no usable normalized label"
            )
        candidates.append(
            ProductionCandidate(
                category=category,
                rehab_property=rehab_property,
                category_labels_normalized=category_labels,
                property_labels_normalized=property_labels,
            )
        )
    return tuple(
        sorted(
            candidates,
            key=lambda candidate: (
                candidate.category.uid,
                candidate.rehab_property.uid,
            ),
        )
    )


def _matches_scope(
    scope: CatalogScope, candidate: ProductionCandidate
) -> bool:
    return (
        scope.category_normalized in candidate.category_labels_normalized
        and scope.scope_name_normalized in candidate.property_labels_normalized
    )


def _crosswalk_row(
    *,
    scope: CatalogScope,
    source_hash: str,
    candidate: ProductionCandidate | None,
    candidate_count: int,
) -> dict[str, str]:
    if candidate is None:
        return {
            "catalog_version": scope.catalog_version,
            "scope_id": scope.scope_id,
            "rehab_category_uid": "",
            "rehab_category_name": "",
            "rehab_property_uid": "",
            "rehab_property_name": "",
            "rehab_property_display_name": "",
            "rehab_property_unit": "",
            "mapping_status": "unmatched",
            "mapping_confidence": "",
            "mapping_method": "normalized_labels_name_only_no_candidate.v1",
            "manual_review_required": "true",
            "reviewed_by": "",
            "reviewed_at": "",
            "effective_from": scope.effective_date.isoformat(),
            "effective_to": "",
            "source_hash": source_hash,
            "notes": (
                "No active production category/property pair matched normalized "
                "catalog labels; manual review required."
            ),
        }
    ambiguous = candidate_count > 1
    return {
        "catalog_version": scope.catalog_version,
        "scope_id": scope.scope_id,
        "rehab_category_uid": str(candidate.category.uid),
        "rehab_category_name": candidate.category.name,
        "rehab_property_uid": str(candidate.rehab_property.uid),
        "rehab_property_name": candidate.rehab_property.name,
        "rehab_property_display_name": candidate.rehab_property.display_name or "",
        "rehab_property_unit": candidate.rehab_property.unit or "",
        "mapping_status": "quarantined",
        "mapping_confidence": "",
        "mapping_method": (
            "normalized_labels_name_only_ambiguous_candidate.v1"
            if ambiguous
            else "normalized_labels_name_only_unique_candidate.v1"
        ),
        "manual_review_required": "true",
        "reviewed_by": "",
        "reviewed_at": "",
        "effective_from": scope.effective_date.isoformat(),
        "effective_to": "",
        "source_hash": source_hash,
        "notes": (
            "Name-only candidate using actual export UIDs; no evidentiary "
            "confidence is assigned before review; "
            f"candidate_count={candidate_count}; explicit review is required "
            "before approval."
        ),
    }


def build_crosswalk_candidates(
    export: CanonicalRealBooksRehabExport,
    scopes: Sequence[CatalogScope],
) -> tuple[
    tuple[dict[str, str], ...],
    Mapping[str, tuple[ProductionCandidate, ...]],
    Mapping[str, int],
]:
    """Build review-only candidate rows and a safe scope disposition summary."""

    production = production_candidates(export)
    taxonomy_snapshot_sha256 = compute_taxonomy_snapshot_sha256(export)
    matches_by_scope: dict[str, tuple[ProductionCandidate, ...]] = {}
    rows: list[dict[str, str]] = []
    disposition_counts: Counter[str] = Counter()
    for scope in scopes:
        matches = tuple(
            candidate for candidate in production if _matches_scope(scope, candidate)
        )
        matches_by_scope[scope.scope_id] = matches
        if not matches:
            disposition_counts["unmatched"] += 1
            rows.append(
                _crosswalk_row(
                    scope=scope,
                    source_hash=taxonomy_snapshot_sha256,
                    candidate=None,
                    candidate_count=0,
                )
            )
            continue
        disposition_counts[
            "ambiguous_candidate" if len(matches) > 1 else "unique_candidate"
        ] += 1
        rows.extend(
            _crosswalk_row(
                scope=scope,
                source_hash=taxonomy_snapshot_sha256,
                candidate=candidate,
                candidate_count=len(matches),
            )
            for candidate in matches
        )
    return tuple(rows), matches_by_scope, dict(sorted(disposition_counts.items()))


@dataclass(frozen=True)
class _ItemSelection:
    scope: CatalogScope | None
    production: ProductionCandidate | None


def _blank_item_queue_row(
    *,
    export: CanonicalRealBooksRehabExport,
    item_uid: int,
    source_record_id: str,
    source_row: int | None,
    category_raw: str | None,
    property_raw: str | None,
    property_display_raw: str | None,
    status: str,
    reason: str,
    mapping_method: str,
) -> dict[str, str]:
    return _item_queue_row(
        export=export,
        item_uid=item_uid,
        source_record_id=source_record_id,
        source_row=source_row,
        category_raw=category_raw,
        property_raw=property_raw,
        property_display_raw=property_display_raw,
        selection=_ItemSelection(scope=None, production=None),
        rank=1,
        candidate_count=0,
        status=status,
        reason=reason,
        mapping_method=mapping_method,
    )


def _item_queue_row(
    *,
    export: CanonicalRealBooksRehabExport,
    item_uid: int,
    source_record_id: str,
    source_row: int | None,
    category_raw: str | None,
    property_raw: str | None,
    property_display_raw: str | None,
    selection: _ItemSelection,
    rank: int,
    candidate_count: int,
    status: str,
    reason: str,
    mapping_method: str,
) -> dict[str, str]:
    scope = selection.scope
    production = selection.production
    return {
        "queue_version": ITEM_REVIEW_QUEUE_VERSION,
        "source_snapshot_hash": export.source_snapshot_sha256,
        "catalog_version": export.catalog_version,
        "rehab_calculation_item_uid": str(item_uid),
        "source_record_id": source_record_id,
        "source_row": "" if source_row is None else str(source_row),
        "raw_category_name": category_raw or "",
        "raw_property_name": property_raw or "",
        "raw_property_display_name": property_display_raw or "",
        "candidate_rank": str(rank),
        "candidate_count": str(candidate_count),
        "candidate_scope_id": "" if scope is None else scope.scope_id,
        "candidate_rehab_category_uid": (
            "" if production is None else str(production.category.uid)
        ),
        "candidate_rehab_category_name": (
            "" if production is None else production.category.name
        ),
        "candidate_rehab_property_uid": (
            "" if production is None else str(production.rehab_property.uid)
        ),
        "candidate_rehab_property_name": (
            "" if production is None else production.rehab_property.name
        ),
        "candidate_rehab_property_display_name": (
            ""
            if production is None
            else production.rehab_property.display_name or ""
        ),
        "candidate_rehab_property_unit": (
            "" if production is None else production.rehab_property.unit or ""
        ),
        "mapping_status": status,
        "reason_code": reason,
        "mapping_method": mapping_method,
        "manual_review_required": "true",
        "review_decision": "",
        "reviewed_scope_id": "",
        "reviewed_rehab_category_uid": "",
        "reviewed_rehab_property_uid": "",
        "reviewed_unit": "",
        "review_mapping_method": "",
        "reviewed_by": "",
        "reviewed_at": "",
        "review_notes": "",
    }


def build_item_review_queue(
    export: CanonicalRealBooksRehabExport,
    scopes: Sequence[CatalogScope],
    matches_by_scope: Mapping[str, tuple[ProductionCandidate, ...]],
) -> tuple[tuple[dict[str, str], ...], Mapping[str, Any]]:
    """Build a review queue without changing any ``SourceIdentity`` record."""

    identities = {
        identity.rehab_calculation_item_uid: identity
        for identity in export.source_identities
    }
    rows: list[dict[str, str]] = []
    item_status_counts: Counter[str] = Counter()
    item_reason_counts: Counter[str] = Counter()
    items_with_scope_candidate = 0
    items_with_property_uid_candidate = 0

    for item in sorted(export.rehab_calculation_items, key=lambda record: record.uid):
        identity = identities[item.uid]
        category_normalized = normalize_label(item.category_name)
        item_property_labels = _normalized_values(
            (item.property_name, item.property_display_name)
        )
        if not item.is_active:
            status = "rejected"
            reason = "source_item_inactive"
            item_rows = [
                _blank_item_queue_row(
                    export=export,
                    item_uid=item.uid,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                    category_raw=item.category_name,
                    property_raw=item.property_name,
                    property_display_raw=item.property_display_name,
                    status=status,
                    reason=reason,
                    mapping_method="source_activity_gate.v1",
                )
            ]
        elif not category_normalized:
            status = "unmatched"
            reason = "missing_raw_category_label"
            item_rows = [
                _blank_item_queue_row(
                    export=export,
                    item_uid=item.uid,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                    category_raw=item.category_name,
                    property_raw=item.property_name,
                    property_display_raw=item.property_display_name,
                    status=status,
                    reason=reason,
                    mapping_method="normalized_item_labels_name_only_no_candidate.v1",
                )
            ]
        elif not item_property_labels:
            status = "unmatched"
            reason = "missing_raw_property_label"
            item_rows = [
                _blank_item_queue_row(
                    export=export,
                    item_uid=item.uid,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                    category_raw=item.category_name,
                    property_raw=item.property_name,
                    property_display_raw=item.property_display_name,
                    status=status,
                    reason=reason,
                    mapping_method="normalized_item_labels_name_only_no_candidate.v1",
                )
            ]
        else:
            matching_scopes = tuple(
                scope
                for scope in scopes
                if scope.category_normalized == category_normalized
                and scope.scope_name_normalized in item_property_labels
            )
            if not matching_scopes:
                status = "unmatched"
                reason = "no_normalized_catalog_scope_candidate"
                item_rows = [
                    _blank_item_queue_row(
                        export=export,
                        item_uid=item.uid,
                        source_record_id=identity.source_record_id,
                        source_row=identity.source_row,
                        category_raw=item.category_name,
                        property_raw=item.property_name,
                        property_display_raw=item.property_display_name,
                        status=status,
                        reason=reason,
                        mapping_method="normalized_item_labels_name_only_no_candidate.v1",
                    )
                ]
            else:
                selections: list[_ItemSelection] = []
                for scope in matching_scopes:
                    production_matches = matches_by_scope.get(scope.scope_id, ())
                    if production_matches:
                        selections.extend(
                            _ItemSelection(scope=scope, production=candidate)
                            for candidate in production_matches
                        )
                    else:
                        selections.append(
                            _ItemSelection(scope=scope, production=None)
                        )
                selections = sorted(
                    selections,
                    key=lambda selection: (
                        selection.scope.scope_id if selection.scope else "",
                        (
                            selection.production.rehab_property.uid
                            if selection.production is not None
                            else 0
                        ),
                    ),
                )
                candidate_count = len(selections)
                status = "quarantined"
                has_production_uid = any(
                    selection.production is not None for selection in selections
                )
                if candidate_count == 1 and has_production_uid:
                    reason = "unique_name_only_scope_property_candidate"
                    method = "normalized_item_and_production_labels_name_only_unique.v1"
                elif candidate_count == 1:
                    reason = "scope_candidate_without_production_property_uid"
                    method = "normalized_item_labels_name_only_scope_candidate.v1"
                else:
                    reason = "ambiguous_name_only_scope_or_property_candidates"
                    method = "normalized_item_and_production_labels_name_only_ambiguous.v1"
                item_rows = [
                    _item_queue_row(
                        export=export,
                        item_uid=item.uid,
                        source_record_id=identity.source_record_id,
                        source_row=identity.source_row,
                        category_raw=item.category_name,
                        property_raw=item.property_name,
                        property_display_raw=item.property_display_name,
                        selection=selection,
                        rank=rank,
                        candidate_count=candidate_count,
                        status=status,
                        reason=reason,
                        mapping_method=method,
                    )
                    for rank, selection in enumerate(selections, start=1)
                ]
                items_with_scope_candidate += 1
                if has_production_uid:
                    items_with_property_uid_candidate += 1

        rows.extend(item_rows)
        item_status_counts[status] += 1
        item_reason_counts[reason] += 1

    total_items = len(export.rehab_calculation_items)
    summary = {
        "total_items": total_items,
        "source_identity_covered_items": len(identities),
        "queue_row_count": len(rows),
        "mapping_status_item_counts": dict(sorted(item_status_counts.items())),
        "reason_item_counts": dict(sorted(item_reason_counts.items())),
        "items_with_scope_candidate": items_with_scope_candidate,
        "items_with_scope_and_property_uid_candidate": (
            items_with_property_uid_candidate
        ),
        "scope_candidate_coverage": (
            round(items_with_scope_candidate / total_items, 6)
            if total_items
            else 0.0
        ),
        "scope_and_property_uid_candidate_coverage": (
            round(items_with_property_uid_candidate / total_items, 6)
            if total_items
            else 0.0
        ),
    }
    return tuple(rows), summary


def render_csv(
    rows: Sequence[Mapping[str, str]], columns: Sequence[str]
) -> str:
    """Render deterministic RFC-style CSV with the governed column order."""

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream,
        fieldnames=list(columns),
        extrasaction="raise",
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def build_candidate_artifacts(
    *,
    export: CanonicalRealBooksRehabExport,
    catalog_path: str | Path,
    source_transport_sha256: str,
) -> CandidateArtifacts:
    """Build deterministic candidate artifacts from validated private inputs."""

    export.verify_source_snapshot_sha256()
    source_transport_sha256 = source_transport_sha256.lower()
    if not SHA256_RE.fullmatch(source_transport_sha256):
        raise CandidateBuildError("source transport SHA-256 must be 64 lowercase hex")
    scopes = load_catalog_scopes(
        catalog_path,
        expected_catalog_version=export.catalog_version,
    )
    crosswalk_rows, matches_by_scope, scope_dispositions = (
        build_crosswalk_candidates(export, scopes)
    )
    item_rows, item_summary = build_item_review_queue(
        export,
        scopes,
        matches_by_scope,
    )
    queue_row_keys = [
        (
            row["rehab_calculation_item_uid"],
            row["source_record_id"],
            row["candidate_rank"],
        )
        for row in item_rows
    ]
    if len(queue_row_keys) != len(set(queue_row_keys)):
        raise CandidateBuildError("item review queue row key is not unique")
    if any(row["mapping_status"] == "approved" for row in crosswalk_rows):
        raise CandidateBuildError("candidate builder must never emit approved mappings")
    if any(row["mapping_status"] == "approved" for row in item_rows):
        raise CandidateBuildError("item review queue must never emit approved mappings")

    crosswalk_csv = render_csv(crosswalk_rows, CROSSWALK_COLUMNS)
    item_review_csv = render_csv(item_rows, ITEM_REVIEW_COLUMNS)
    catalog_sha256 = sha256_file(catalog_path)
    active_production_pairs = len(production_candidates(export))
    summary: dict[str, Any] = {
        "schema_version": SUMMARY_SCHEMA_VERSION,
        "generator_version": GENERATOR_VERSION,
        "source_export_schema_version": export.schema_version,
        "source_snapshot_sha256": export.source_snapshot_sha256,
        "taxonomy_snapshot_sha256": compute_taxonomy_snapshot_sha256(export),
        "snapshot_canonicalization_version": (
            export.snapshot_canonicalization_version
        ),
        "cohort_name": export.cohort_name,
        "cohort_query_version": export.cohort_query_version,
        "cohort_cutoff_exclusive": (
            export.cohort_cutoff_exclusive.isoformat()
            if export.cohort_cutoff_exclusive is not None
            else None
        ),
        "snapshot_as_of": export.snapshot_as_of.isoformat(),
        "source_transport_sha256": source_transport_sha256,
        "source_exported_at": export.exported_at.isoformat(),
        "catalog_version": export.catalog_version,
        "catalog_sha256": catalog_sha256,
        "contains_row_level_data": False,
        "approval_status": "review_required_no_candidates_approved",
        "crosswalk_review": {
            "active_catalog_scope_count": len(scopes),
            "active_production_category_property_pair_count": active_production_pairs,
            "candidate_row_count": len(crosswalk_rows),
            "scope_disposition_counts": scope_dispositions,
        },
        "item_review": dict(item_summary),
        "artifacts": {
            "crosswalk_candidate": {
                "schema_columns": list(CROSSWALK_COLUMNS),
                "row_count": len(crosswalk_rows),
                "sha256": sha256_text(crosswalk_csv),
            },
            "item_scope_review_queue": {
                "queue_version": ITEM_REVIEW_QUEUE_VERSION,
                "schema_columns": list(ITEM_REVIEW_COLUMNS),
                "row_count": len(item_rows),
                "sha256": sha256_text(item_review_csv),
            },
        },
        "review_contract": {
            "name_only_candidates_are_approved": False,
            "candidate_rows_change_source_identity": False,
            "required_reviewer_fields": [
                "review_decision",
                "reviewed_scope_id",
                "reviewed_rehab_category_uid",
                "reviewed_rehab_property_uid",
                "reviewed_unit",
                "review_mapping_method",
                "reviewed_by",
                "reviewed_at",
            ],
            "queue_row_key": [
                "rehab_calculation_item_uid",
                "source_record_id",
                "candidate_rank",
            ],
            "later_reviewed_sidecar_item_key": [
                "rehab_calculation_item_uid",
                "source_record_id",
            ],
            "later_reviewed_sidecar_cardinality": (
                "exactly_one_reviewed_decision_per_item_identity"
            ),
            "ambiguous_queue_rule": (
                "candidate_rank distinguishes review rows; select exactly one or "
                "record an explicit unmatched/rejected decision in the later sidecar"
            ),
        },
    }
    summary_json = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    return CandidateArtifacts(
        crosswalk_rows=crosswalk_rows,
        item_review_rows=item_rows,
        crosswalk_csv=crosswalk_csv,
        item_review_csv=item_review_csv,
        summary=summary,
        summary_json=summary_json,
    )


def write_candidate_artifacts(
    artifacts: CandidateArtifacts,
    *,
    crosswalk_output: str | Path,
    item_review_output: str | Path,
    summary_output: str | Path,
) -> None:
    """Publish one no-overwrite private artifact set with rollback on failure.

    All three payloads are fully written and fsynced to owner-only temporary
    files before any destination appears. Hard-link publication is atomic and
    cannot overwrite a racing destination. If publication stops partway, only
    destinations linked by this call are removed, restoring the pre-call set.
    """

    payloads = (
        (Path(crosswalk_output), artifacts.crosswalk_csv),
        (Path(item_review_output), artifacts.item_review_csv),
        (Path(summary_output), artifacts.summary_json),
    )
    resolved = [path.resolve(strict=False) for path, _ in payloads]
    if len(set(resolved)) != len(resolved):
        raise CandidateBuildError("candidate artifact output paths must be distinct")
    for path, _ in payloads:
        path.parent.mkdir(parents=True, exist_ok=True)
    if any(os.path.lexists(path) for path, _ in payloads):
        raise CandidateBuildError(
            "candidate artifact output already exists; refusing to overwrite"
        )

    staged: list[tuple[Path, Path]] = []
    published: list[tuple[Path, Path]] = []
    try:
        for path, payload in payloads:
            staged.append((path, _stage_private_text(path, payload)))
        for path, temporary in staged:
            os.link(temporary, path)
            published.append((path, temporary))
            path.chmod(0o600)
    except BaseException as exc:
        rollback_failed = False
        for path, temporary in reversed(published):
            try:
                if os.path.lexists(path) and os.path.samefile(path, temporary):
                    path.unlink()
                elif os.path.lexists(path):
                    rollback_failed = True
            except OSError:
                rollback_failed = True
        _remove_staged_files(temporary for _, temporary in staged)
        if rollback_failed:
            raise CandidateBuildError(
                "candidate artifact publication failed and rollback was incomplete"
            ) from exc
        raise CandidateBuildError(
            "candidate artifact publication failed; partial outputs were rolled back"
        ) from exc
    _remove_staged_files(temporary for _, temporary in staged)


def _stage_private_text(path: Path, payload: str) -> Path:
    """Write and fsync one owner-only temporary file beside its destination."""

    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            descriptor = -1
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        return temporary
    except BaseException:
        if descriptor >= 0:
            os.close(descriptor)
        if temporary.exists():
            temporary.unlink()
        raise


def _remove_staged_files(paths: Iterable[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # The published destinations are already complete or rolled back.
            # A private 0600 staging file is safer to retain than broad cleanup.
            pass


__all__ = [
    "CandidateArtifacts",
    "CandidateBuildError",
    "CatalogScope",
    "GENERATOR_VERSION",
    "ITEM_REVIEW_COLUMNS",
    "ITEM_REVIEW_QUEUE_VERSION",
    "SUMMARY_SCHEMA_VERSION",
    "build_candidate_artifacts",
    "build_crosswalk_candidates",
    "build_item_review_queue",
    "load_catalog_scopes",
    "normalize_label",
    "production_candidates",
    "render_csv",
    "sha256_file",
    "write_candidate_artifacts",
]

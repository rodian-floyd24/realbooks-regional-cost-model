"""Compile and apply governed RealBooks item-to-scope review decisions.

Candidate discovery and approval deliberately remain separate.  This module
accepts the existing review-queue schema only after a reviewer has supplied an
explicit decision, binds every row to one immutable canonical export and active
scope catalog, and emits deterministic private artifacts.  It never changes a
canonical source row, fills a missing quantity, or changes ``typical_cost`` from
its governed ``system_allowance`` meaning.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from realbooks_cost_model.integration.realbooks_rehab import (
    CROSSWALK_COLUMNS,
    CanonicalRealBooksRehabExport,
    CrosswalkMappingStatus,
    ScopePropertyCrosswalk,
    ScopePropertyCrosswalkEntry,
    SourceIdentity,
    compute_taxonomy_snapshot_sha256,
)
from realbooks_cost_model.integration.realbooks_uid_crosswalk_candidates import (
    ITEM_REVIEW_COLUMNS,
    ITEM_REVIEW_QUEUE_VERSION,
    CatalogScope,
    build_candidate_artifacts,
    load_catalog_scopes,
    render_csv,
    sha256_file,
    sha256_text,
)


COMPILER_VERSION = "realbooks-reviewed-item-sidecar-compiler.v1"
SIDECAR_VERSION = "realbooks-item-scope-reviewed-sidecar.v1"
SUMMARY_VERSION = "realbooks-reviewed-item-mapping-summary.v1"
SIDECAR_COLUMNS = (
    "sidecar_version",
    "queue_version",
    "source_snapshot_sha256",
    "taxonomy_snapshot_sha256",
    "catalog_version",
    "catalog_sha256",
    "rehab_calculation_item_uid",
    "source_record_id",
    "source_row",
    "review_decision",
    "governed_scope_id",
    "rehab_category_uid",
    "rehab_property_uid",
    "reviewed_unit",
    "mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_notes",
)
REVIEW_FIELDS = (
    "reviewed_scope_id",
    "reviewed_rehab_category_uid",
    "reviewed_rehab_property_uid",
    "reviewed_unit",
    "review_mapping_method",
    "reviewed_by",
    "reviewed_at",
    "review_notes",
)


class ReviewedSidecarError(ValueError):
    """Raised when reviewed mapping evidence is incomplete or inconsistent."""


class ReviewDecision(StrEnum):
    """Only decisions a reviewer may enter into the candidate queue."""

    approve = "approve"
    reject = "reject"
    unmatched = "unmatched"


class SidecarDecision(StrEnum):
    """Normalized output state, including compiler-generated pending rows."""

    approve = "approve"
    reject = "reject"
    unmatched = "unmatched"
    pending_review = "pending_review"


class ReviewedItemSidecarRow(BaseModel):
    """One complete item identity and its governed review state."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    sidecar_version: str = Field(pattern=r"^realbooks-item-scope-reviewed-sidecar\.v1$")
    queue_version: str = Field(min_length=1)
    source_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    taxonomy_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    catalog_version: str = Field(min_length=1)
    catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rehab_calculation_item_uid: StrictInt = Field(gt=0)
    source_record_id: str = Field(min_length=1)
    source_row: StrictInt | None = Field(default=None, ge=1)
    review_decision: SidecarDecision
    governed_scope_id: str | None = None
    rehab_category_uid: StrictInt | None = Field(default=None, gt=0)
    rehab_property_uid: StrictInt | None = Field(default=None, gt=0)
    reviewed_unit: str | None = None
    mapping_method: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None

    @field_validator("reviewed_at")
    @classmethod
    def require_aware_review_time(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def enforce_decision_evidence(self) -> "ReviewedItemSidecarRow":
        target = (
            self.governed_scope_id,
            self.rehab_category_uid,
            self.rehab_property_uid,
            self.reviewed_unit,
        )
        review = (self.mapping_method, self.reviewed_by, self.reviewed_at)
        if self.review_decision is SidecarDecision.approve:
            if any(value in {None, ""} for value in (*target, *review)):
                raise ValueError(
                    "approved sidecar rows require complete target and review evidence"
                )
        elif self.review_decision in {SidecarDecision.reject, SidecarDecision.unmatched}:
            if any(value is not None for value in target):
                raise ValueError("non-approved decisions cannot carry a governed target")
            if any(value in {None, ""} for value in review):
                raise ValueError("reviewed non-approvals require method, reviewer, and timestamp")
            if not self.review_notes:
                raise ValueError("reviewed non-approvals require review_notes")
        else:
            if any(value is not None for value in (*target, *review, self.review_notes)):
                raise ValueError("pending review rows cannot carry review evidence")
        if self.mapping_method is not None:
            method = self.mapping_method.casefold().replace("-", "_")
            if "name_only" in method:
                raise ValueError("name-only evidence cannot become a reviewed decision")
            if self.mapping_method.casefold().startswith("automation:"):
                raise ValueError("automation identities cannot supply reviewed mapping methods")
        if self.reviewed_by is not None and self.reviewed_by.casefold().startswith(
            "automation:"
        ):
            raise ValueError("automation identities cannot supply human review")
        return self


@dataclass(frozen=True)
class ReviewedMappingArtifacts:
    """Deterministic reviewed-sidecar, crosswalk, and safe-summary payloads."""

    sidecar_rows: tuple[dict[str, str], ...]
    crosswalk_rows: tuple[dict[str, str], ...]
    sidecar_csv: str
    crosswalk_csv: str
    summary: Mapping[str, Any]
    summary_json: str


def _blank(value: str | None) -> str:
    return (value or "").strip()


def _optional_text(value: str | None) -> str | None:
    text = _blank(value)
    return text or None


def _required_text(row: Mapping[str, str | None], field: str, row_number: int) -> str:
    value = _optional_text(row.get(field))
    if value is None:
        raise ReviewedSidecarError(f"review queue row {row_number} has blank {field}")
    return value


def _parse_positive_int(value: str | None, *, field: str, row_number: int) -> int:
    try:
        parsed = int(_required_text({field: value}, field, row_number))
    except ValueError as exc:
        raise ReviewedSidecarError(
            f"review queue row {row_number} has invalid {field}"
        ) from exc
    if parsed <= 0:
        raise ReviewedSidecarError(
            f"review queue row {row_number} has invalid {field}"
        )
    return parsed


def _parse_optional_positive_int(
    value: str | None, *, field: str, row_number: int
) -> int | None:
    if not _blank(value):
        return None
    return _parse_positive_int(value, field=field, row_number=row_number)


def _parse_reviewed_at(value: str | None, *, row_number: int) -> datetime:
    raw = _required_text({"reviewed_at": value}, "reviewed_at", row_number)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReviewedSidecarError(
            f"review queue row {row_number} reviewed_at is not ISO-8601"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ReviewedSidecarError(
            f"review queue row {row_number} reviewed_at must be timezone-aware"
        )
    return parsed.astimezone(timezone.utc)


def _iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _source_row_text(value: int | None) -> str:
    return "" if value is None else str(value)


def _validate_queue_identity(
    *,
    row: Mapping[str, str | None],
    row_number: int,
    export: CanonicalRealBooksRehabExport,
    identities: Mapping[int, SourceIdentity],
    items: Mapping[int, object],
) -> int:
    if _required_text(row, "queue_version", row_number) != ITEM_REVIEW_QUEUE_VERSION:
        raise ReviewedSidecarError("review queue version is not supported")
    if _required_text(row, "source_snapshot_hash", row_number) != export.source_snapshot_sha256:
        raise ReviewedSidecarError("review queue source snapshot does not match the export")
    if _required_text(row, "catalog_version", row_number) != export.catalog_version:
        raise ReviewedSidecarError("review queue catalog version does not match the export")
    uid = _parse_positive_int(
        row.get("rehab_calculation_item_uid"),
        field="rehab_calculation_item_uid",
        row_number=row_number,
    )
    identity = identities.get(uid)
    item = items.get(uid)
    if identity is None or item is None:
        raise ReviewedSidecarError(f"review queue row {row_number} references an unknown item")
    if _required_text(row, "source_record_id", row_number) != identity.source_record_id:
        raise ReviewedSidecarError(f"review queue row {row_number} source identity mismatch")
    source_row = _parse_optional_positive_int(
        row.get("source_row"), field="source_row", row_number=row_number
    )
    if source_row != identity.source_row:
        raise ReviewedSidecarError(f"review queue row {row_number} source row mismatch")
    raw_fields = (
        ("raw_category_name", getattr(item, "category_name")),
        ("raw_property_name", getattr(item, "property_name")),
        ("raw_property_display_name", getattr(item, "property_display_name")),
    )
    for field, expected in raw_fields:
        if (row.get(field) or "") != (expected or ""):
            raise ReviewedSidecarError(
                f"review queue row {row_number} immutable source label mismatch"
            )
    return uid


def _validate_queue_group(
    rows: Sequence[tuple[int, Mapping[str, str | None]]],
) -> None:
    candidate_count_values: set[int] = set()
    ranks: set[int] = set()
    for row_number, row in rows:
        candidate_count_text = _required_text(row, "candidate_count", row_number)
        try:
            candidate_count = int(candidate_count_text)
            rank = int(_required_text(row, "candidate_rank", row_number))
        except ValueError as exc:
            raise ReviewedSidecarError(
                f"review queue row {row_number} has invalid candidate rank/count"
            ) from exc
        if candidate_count < 0 or rank <= 0:
            raise ReviewedSidecarError(
                f"review queue row {row_number} has invalid candidate rank/count"
            )
        candidate_count_values.add(candidate_count)
        if rank in ranks:
            raise ReviewedSidecarError("review queue has duplicate candidate ranks for an item")
        ranks.add(rank)
    if len(candidate_count_values) != 1:
        raise ReviewedSidecarError("review queue candidate_count conflicts within an item")
    candidate_count = next(iter(candidate_count_values))
    if candidate_count not in {0, len(rows)}:
        raise ReviewedSidecarError("review queue candidate_count does not match its item rows")


def _decision_row(
    rows: Sequence[tuple[int, Mapping[str, str | None]]],
) -> tuple[int, Mapping[str, str | None], ReviewDecision] | None:
    completed: list[tuple[int, Mapping[str, str | None], ReviewDecision]] = []
    for row_number, row in rows:
        raw_decision = _optional_text(row.get("review_decision"))
        other_review_values = [_optional_text(row.get(field)) for field in REVIEW_FIELDS]
        if raw_decision is None:
            if any(value is not None for value in other_review_values):
                raise ReviewedSidecarError(
                    f"review queue row {row_number} has partial review evidence"
                )
            continue
        try:
            decision = ReviewDecision(raw_decision.casefold())
        except ValueError as exc:
            raise ReviewedSidecarError(
                f"review queue row {row_number} has unsupported review_decision"
            ) from exc
        completed.append((row_number, row, decision))
    if len(completed) > 1:
        raise ReviewedSidecarError("an item has more than one explicit review decision")
    return completed[0] if completed else None


def _pending_sidecar_row(
    *,
    identity: SourceIdentity,
    export: CanonicalRealBooksRehabExport,
    taxonomy_sha256: str,
    catalog_sha256: str,
) -> ReviewedItemSidecarRow:
    return ReviewedItemSidecarRow(
        sidecar_version=SIDECAR_VERSION,
        queue_version=ITEM_REVIEW_QUEUE_VERSION,
        source_snapshot_sha256=export.source_snapshot_sha256,
        taxonomy_snapshot_sha256=taxonomy_sha256,
        catalog_version=export.catalog_version,
        catalog_sha256=catalog_sha256,
        rehab_calculation_item_uid=identity.rehab_calculation_item_uid,
        source_record_id=identity.source_record_id,
        source_row=identity.source_row,
        review_decision=SidecarDecision.pending_review,
    )


def _reviewed_sidecar_row(
    *,
    decision: ReviewDecision,
    row: Mapping[str, str | None],
    row_number: int,
    identity: SourceIdentity,
    export: CanonicalRealBooksRehabExport,
    taxonomy_sha256: str,
    catalog_sha256: str,
    scopes: Mapping[str, CatalogScope],
    categories: Mapping[int, object],
    properties: Mapping[int, object],
) -> ReviewedItemSidecarRow:
    method = _required_text(row, "review_mapping_method", row_number)
    if "name_only" in method.casefold().replace("-", "_"):
        raise ReviewedSidecarError("name-only evidence cannot become a reviewed decision")
    reviewed_by = _required_text(row, "reviewed_by", row_number)
    if method.casefold().startswith("automation:") or reviewed_by.casefold().startswith(
        "automation:"
    ):
        raise ReviewedSidecarError(
            "automation identities cannot supply governed human review"
        )
    reviewed_at = _parse_reviewed_at(row.get("reviewed_at"), row_number=row_number)
    notes = _optional_text(row.get("review_notes"))

    common: dict[str, object] = {
        "sidecar_version": SIDECAR_VERSION,
        "queue_version": ITEM_REVIEW_QUEUE_VERSION,
        "source_snapshot_sha256": export.source_snapshot_sha256,
        "taxonomy_snapshot_sha256": taxonomy_sha256,
        "catalog_version": export.catalog_version,
        "catalog_sha256": catalog_sha256,
        "rehab_calculation_item_uid": identity.rehab_calculation_item_uid,
        "source_record_id": identity.source_record_id,
        "source_row": identity.source_row,
        "review_decision": SidecarDecision(decision.value),
        "mapping_method": method,
        "reviewed_by": reviewed_by,
        "reviewed_at": reviewed_at,
        "review_notes": notes,
    }
    if decision is not ReviewDecision.approve:
        if any(_optional_text(row.get(field)) is not None for field in (
            "reviewed_scope_id",
            "reviewed_rehab_category_uid",
            "reviewed_rehab_property_uid",
            "reviewed_unit",
        )):
            raise ReviewedSidecarError("non-approved decisions cannot carry a reviewed target")
        if notes is None:
            raise ReviewedSidecarError("reviewed non-approvals require review_notes")
        return ReviewedItemSidecarRow(**common)

    scope_id = _required_text(row, "reviewed_scope_id", row_number)
    category_uid = _parse_positive_int(
        row.get("reviewed_rehab_category_uid"),
        field="reviewed_rehab_category_uid",
        row_number=row_number,
    )
    property_uid = _parse_positive_int(
        row.get("reviewed_rehab_property_uid"),
        field="reviewed_rehab_property_uid",
        row_number=row_number,
    )
    unit = _required_text(row, "reviewed_unit", row_number)
    scope = scopes.get(scope_id)
    category = categories.get(category_uid)
    rehab_property = properties.get(property_uid)
    if scope is None:
        raise ReviewedSidecarError("approved review references an inactive or unknown scope")
    if category is None or rehab_property is None:
        raise ReviewedSidecarError("approved review references an unknown production UID")
    if not getattr(category, "is_active") or not getattr(rehab_property, "is_active"):
        raise ReviewedSidecarError("approved review references an inactive production UID")
    if getattr(rehab_property, "category_id") != category_uid:
        raise ReviewedSidecarError("approved review property/category relationship mismatch")
    property_unit = getattr(rehab_property, "unit")
    if property_unit is None or unit != property_unit or unit != scope.unit_raw:
        raise ReviewedSidecarError(
            "approved review unit must exactly match production and catalog units"
        )

    candidate_values = {
        "candidate_scope_id": scope_id,
        "candidate_rehab_category_uid": str(category_uid),
        "candidate_rehab_property_uid": str(property_uid),
        "candidate_rehab_property_unit": unit,
    }
    if any(_blank(row.get(field)) != expected for field, expected in candidate_values.items()):
        raise ReviewedSidecarError(
            "approved review must select the production candidate on the reviewed row"
        )
    if _blank(row.get("mapping_status")) == "approved":
        raise ReviewedSidecarError("candidate input cannot arrive pre-approved")

    return ReviewedItemSidecarRow(
        **common,
        governed_scope_id=scope_id,
        rehab_category_uid=category_uid,
        rehab_property_uid=property_uid,
        reviewed_unit=unit,
    )


def _sidecar_csv_row(row: ReviewedItemSidecarRow) -> dict[str, str]:
    return {
        "sidecar_version": row.sidecar_version,
        "queue_version": row.queue_version,
        "source_snapshot_sha256": row.source_snapshot_sha256,
        "taxonomy_snapshot_sha256": row.taxonomy_snapshot_sha256,
        "catalog_version": row.catalog_version,
        "catalog_sha256": row.catalog_sha256,
        "rehab_calculation_item_uid": str(row.rehab_calculation_item_uid),
        "source_record_id": row.source_record_id,
        "source_row": _source_row_text(row.source_row),
        "review_decision": row.review_decision.value,
        "governed_scope_id": row.governed_scope_id or "",
        "rehab_category_uid": str(row.rehab_category_uid or ""),
        "rehab_property_uid": str(row.rehab_property_uid or ""),
        "reviewed_unit": row.reviewed_unit or "",
        "mapping_method": row.mapping_method or "",
        "reviewed_by": row.reviewed_by or "",
        "reviewed_at": _iso_z(row.reviewed_at) if row.reviewed_at else "",
        "review_notes": row.review_notes or "",
    }


def _crosswalk_entry(
    row: ReviewedItemSidecarRow,
    export: CanonicalRealBooksRehabExport,
) -> ScopePropertyCrosswalkEntry:
    categories = {item.uid: item for item in export.rehab_categories}
    properties = {item.uid: item for item in export.rehab_properties}
    category = categories[row.rehab_category_uid]
    rehab_property = properties[row.rehab_property_uid]
    return ScopePropertyCrosswalkEntry(
        catalog_version=row.catalog_version,
        scope_id=row.governed_scope_id,
        rehab_category_uid=category.uid,
        rehab_category_name=category.name,
        rehab_property_uid=rehab_property.uid,
        rehab_property_name=rehab_property.name,
        rehab_property_display_name=rehab_property.display_name,
        rehab_property_unit=rehab_property.unit,
        mapping_status=CrosswalkMappingStatus.approved,
        mapping_confidence=Decimal("1"),
        mapping_method=row.mapping_method,
        manual_review_required=False,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
        effective_from=export.snapshot_as_of.date(),
        effective_to=None,
        source_hash=row.taxonomy_snapshot_sha256,
        notes=row.review_notes,
    )


def _crosswalk_csv_row(entry: ScopePropertyCrosswalkEntry) -> dict[str, str]:
    return {
        "catalog_version": entry.catalog_version,
        "scope_id": entry.scope_id,
        "rehab_category_uid": str(entry.rehab_category_uid or ""),
        "rehab_category_name": entry.rehab_category_name or "",
        "rehab_property_uid": str(entry.rehab_property_uid or ""),
        "rehab_property_name": entry.rehab_property_name or "",
        "rehab_property_display_name": entry.rehab_property_display_name or "",
        "rehab_property_unit": entry.rehab_property_unit or "",
        "mapping_status": entry.mapping_status.value,
        "mapping_confidence": str(entry.mapping_confidence or ""),
        "mapping_method": entry.mapping_method,
        "manual_review_required": "false",
        "reviewed_by": entry.reviewed_by or "",
        "reviewed_at": _iso_z(entry.reviewed_at) if entry.reviewed_at else "",
        "effective_from": entry.effective_from.isoformat(),
        "effective_to": entry.effective_to.isoformat() if entry.effective_to else "",
        "source_hash": entry.source_hash,
        "notes": entry.notes or "",
    }


def compile_reviewed_mapping_artifacts(
    *,
    export: CanonicalRealBooksRehabExport,
    review_queue_path: str | Path,
    catalog_path: str | Path,
) -> ReviewedMappingArtifacts:
    """Compile a filled candidate queue into governed, deterministic artifacts.

    Rows without any review fields remain explicit ``pending_review`` sidecar
    rows.  A partially filled or duplicated decision fails the entire build.
    """

    export.verify_source_snapshot_sha256()
    queue_path = Path(review_queue_path)
    if not queue_path.is_file():
        raise ReviewedSidecarError("filled RealBooks review queue is missing")
    catalog_path = Path(catalog_path)
    scopes = {
        scope.scope_id: scope
        for scope in load_catalog_scopes(
            catalog_path, expected_catalog_version=export.catalog_version
        )
    }
    catalog_sha256 = sha256_file(catalog_path)
    taxonomy_sha256 = compute_taxonomy_snapshot_sha256(export)
    identities = {row.rehab_calculation_item_uid: row for row in export.source_identities}
    items = {row.uid: row for row in export.rehab_calculation_items}
    categories = {row.uid: row for row in export.rehab_categories}
    properties = {row.uid: row for row in export.rehab_properties}
    grouped: dict[int, list[tuple[int, Mapping[str, str | None]]]] = defaultdict(list)
    row_keys: set[tuple[int, str, str]] = set()
    queue_rows: list[dict[str, str]] = []
    with queue_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ReviewedSidecarError("review queue has no header")
        if tuple(reader.fieldnames) != ITEM_REVIEW_COLUMNS:
            raise ReviewedSidecarError("review queue schema does not match the governed queue")
        for row_number, row in enumerate(reader, start=2):
            queue_rows.append(dict(row))
            uid = _validate_queue_identity(
                row=row,
                row_number=row_number,
                export=export,
                identities=identities,
                items=items,
            )
            key = (
                uid,
                _required_text(row, "source_record_id", row_number),
                _required_text(row, "candidate_rank", row_number),
            )
            if key in row_keys:
                raise ReviewedSidecarError("review queue row key is not unique")
            row_keys.add(key)
            grouped[uid].append((row_number, row))
    expected_rows = build_candidate_artifacts(
        export=export,
        catalog_path=catalog_path,
        source_transport_sha256="0" * 64,
    ).item_review_rows
    immutable_columns = tuple(
        column
        for column in ITEM_REVIEW_COLUMNS
        if column not in {"review_decision", *REVIEW_FIELDS}
    )
    if len(queue_rows) != len(expected_rows) or any(
        any(actual[column] != expected[column] for column in immutable_columns)
        for actual, expected in zip(queue_rows, expected_rows, strict=True)
    ):
        raise ReviewedSidecarError(
            "review queue candidate fields do not match deterministic discovery"
        )
    if set(grouped) != set(items):
        raise ReviewedSidecarError("review queue must cover every exported item exactly once")

    sidecar_models: list[ReviewedItemSidecarRow] = []
    for uid in sorted(grouped):
        group = grouped[uid]
        _validate_queue_group(group)
        selected = _decision_row(group)
        identity = identities[uid]
        if selected is None:
            sidecar_models.append(
                _pending_sidecar_row(
                    identity=identity,
                    export=export,
                    taxonomy_sha256=taxonomy_sha256,
                    catalog_sha256=catalog_sha256,
                )
            )
            continue
        row_number, row, decision = selected
        sidecar_models.append(
            _reviewed_sidecar_row(
                decision=decision,
                row=row,
                row_number=row_number,
                identity=identity,
                export=export,
                taxonomy_sha256=taxonomy_sha256,
                catalog_sha256=catalog_sha256,
                scopes=scopes,
                categories=categories,
                properties=properties,
            )
        )

    approved_by_scope: dict[str, ScopePropertyCrosswalkEntry] = {}
    for row in sidecar_models:
        if row.review_decision is not SidecarDecision.approve:
            continue
        entry = _crosswalk_entry(row, export)
        existing = approved_by_scope.get(entry.scope_id)
        if existing is not None and existing != entry:
            raise ReviewedSidecarError(
                "approved item decisions conflict for one governed scope"
            )
        approved_by_scope[entry.scope_id] = entry
    try:
        ScopePropertyCrosswalk(approved_by_scope.values())
    except ValueError as exc:
        raise ReviewedSidecarError("reviewed scope crosswalk is internally inconsistent") from exc

    sidecar_rows = tuple(_sidecar_csv_row(row) for row in sidecar_models)
    crosswalk_rows = tuple(
        _crosswalk_csv_row(approved_by_scope[key]) for key in sorted(approved_by_scope)
    )
    sidecar_csv = render_csv(sidecar_rows, SIDECAR_COLUMNS)
    crosswalk_csv = render_csv(crosswalk_rows, CROSSWALK_COLUMNS)
    decision_counts = Counter(row.review_decision.value for row in sidecar_models)
    summary: dict[str, Any] = {
        "schema_version": SUMMARY_VERSION,
        "compiler_version": COMPILER_VERSION,
        "source_snapshot_sha256": export.source_snapshot_sha256,
        "taxonomy_snapshot_sha256": taxonomy_sha256,
        "catalog_version": export.catalog_version,
        "catalog_sha256": catalog_sha256,
        "input_review_queue_sha256": sha256_file(queue_path),
        "source_item_count": len(items),
        "review_decision_counts": {
            status.value: decision_counts[status.value] for status in SidecarDecision
        },
        "explicit_review_decision_count": sum(
            decision_counts[status.value]
            for status in (
                SidecarDecision.approve,
                SidecarDecision.reject,
                SidecarDecision.unmatched,
            )
        ),
        "approved_scope_count": len(approved_by_scope),
        "approval_status": (
            "reviewed_approvals_present" if approved_by_scope else "no_reviewed_approvals"
        ),
        "financial_semantics": {
            "historical_typical_cost": "system_allowance_only",
            "quantity_policy": "preserve_source_value_never_invent",
        },
        "artifacts": {
            "reviewed_item_sidecar": {
                "schema_version": SIDECAR_VERSION,
                "row_count": len(sidecar_rows),
                "sha256": sha256_text(sidecar_csv),
                "schema_columns": list(SIDECAR_COLUMNS),
            },
            "reviewed_scope_crosswalk": {
                "row_count": len(crosswalk_rows),
                "sha256": sha256_text(crosswalk_csv),
                "schema_columns": list(CROSSWALK_COLUMNS),
            },
        },
    }
    summary_json = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    return ReviewedMappingArtifacts(
        sidecar_rows=sidecar_rows,
        crosswalk_rows=crosswalk_rows,
        sidecar_csv=sidecar_csv,
        crosswalk_csv=crosswalk_csv,
        summary=summary,
        summary_json=summary_json,
    )


def _load_sidecar_row(row: Mapping[str, str | None], row_number: int) -> ReviewedItemSidecarRow:
    try:
        return ReviewedItemSidecarRow(
            sidecar_version=row["sidecar_version"],
            queue_version=row["queue_version"],
            source_snapshot_sha256=row["source_snapshot_sha256"],
            taxonomy_snapshot_sha256=row["taxonomy_snapshot_sha256"],
            catalog_version=row["catalog_version"],
            catalog_sha256=row["catalog_sha256"],
            rehab_calculation_item_uid=int(row["rehab_calculation_item_uid"] or ""),
            source_record_id=row["source_record_id"],
            source_row=(int(row["source_row"]) if _blank(row["source_row"]) else None),
            review_decision=row["review_decision"],
            governed_scope_id=_optional_text(row["governed_scope_id"]),
            rehab_category_uid=(
                int(row["rehab_category_uid"])
                if _blank(row["rehab_category_uid"])
                else None
            ),
            rehab_property_uid=(
                int(row["rehab_property_uid"])
                if _blank(row["rehab_property_uid"])
                else None
            ),
            reviewed_unit=_optional_text(row["reviewed_unit"]),
            mapping_method=_optional_text(row["mapping_method"]),
            reviewed_by=_optional_text(row["reviewed_by"]),
            reviewed_at=_optional_text(row["reviewed_at"]),
            review_notes=_optional_text(row["review_notes"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ReviewedSidecarError(f"invalid reviewed sidecar row {row_number}") from exc


def load_reviewed_item_sidecar(path: str | Path) -> tuple[ReviewedItemSidecarRow, ...]:
    """Load the normalized private sidecar without applying it to an export."""

    source = Path(path)
    if not source.is_file():
        raise ReviewedSidecarError("reviewed RealBooks item sidecar is missing")
    rows: list[ReviewedItemSidecarRow] = []
    with source.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or tuple(reader.fieldnames) != SIDECAR_COLUMNS:
            raise ReviewedSidecarError("reviewed sidecar schema does not match")
        for row_number, row in enumerate(reader, start=2):
            rows.append(_load_sidecar_row(row, row_number))
    return tuple(rows)


def overlay_reviewed_item_sidecar(
    *,
    export: CanonicalRealBooksRehabExport,
    sidecar_rows: Iterable[ReviewedItemSidecarRow],
    crosswalk: ScopePropertyCrosswalk,
    catalog_path: str | Path,
) -> CanonicalRealBooksRehabExport:
    """Return an in-memory export with only validated review evidence overlaid."""

    export.verify_source_snapshot_sha256()
    rows = list(sidecar_rows)
    by_uid = {row.rehab_calculation_item_uid: row for row in rows}
    if len(by_uid) != len(rows):
        raise ReviewedSidecarError("reviewed sidecar contains duplicate item identities")
    identities = {row.rehab_calculation_item_uid: row for row in export.source_identities}
    if set(by_uid) != set(identities):
        raise ReviewedSidecarError("reviewed sidecar must cover the exact exported item set")
    taxonomy_sha256 = compute_taxonomy_snapshot_sha256(export)
    catalog_path = Path(catalog_path)
    catalog_sha256 = sha256_file(catalog_path)
    scopes = {
        scope.scope_id: scope
        for scope in load_catalog_scopes(
            catalog_path, expected_catalog_version=export.catalog_version
        )
    }
    categories = {row.uid: row for row in export.rehab_categories}
    properties = {row.uid: row for row in export.rehab_properties}
    updated: list[SourceIdentity] = []
    for uid in sorted(identities):
        identity = identities[uid]
        row = by_uid[uid]
        if (
            row.source_record_id != identity.source_record_id
            or row.source_row != identity.source_row
            or row.source_snapshot_sha256 != export.source_snapshot_sha256
            or row.taxonomy_snapshot_sha256 != taxonomy_sha256
            or row.catalog_version != export.catalog_version
            or row.catalog_sha256 != catalog_sha256
        ):
            raise ReviewedSidecarError("reviewed sidecar lineage does not match the export")
        if row.review_decision is SidecarDecision.approve:
            scope = scopes.get(row.governed_scope_id or "")
            category = categories.get(row.rehab_category_uid or -1)
            rehab_property = properties.get(row.rehab_property_uid or -1)
            mapping = crosswalk.get_effective(
                catalog_version=row.catalog_version,
                scope_id=row.governed_scope_id or "",
                as_of=export.snapshot_as_of.date(),
            )
            if (
                scope is None
                or category is None
                or rehab_property is None
                or not category.is_active
                or not rehab_property.is_active
                or rehab_property.category_id != category.uid
                or rehab_property.unit != row.reviewed_unit
                or scope.unit_raw != row.reviewed_unit
                or mapping is None
                or mapping.mapping_status is not CrosswalkMappingStatus.approved
                or mapping.rehab_category_uid != row.rehab_category_uid
                or mapping.rehab_property_uid != row.rehab_property_uid
                or mapping.rehab_property_unit != row.reviewed_unit
                or mapping.mapping_method != row.mapping_method
                or mapping.reviewed_by != row.reviewed_by
                or mapping.reviewed_at != row.reviewed_at
                or mapping.source_hash != row.taxonomy_snapshot_sha256
            ):
                raise ReviewedSidecarError(
                    "approved sidecar target does not match the reviewed crosswalk"
                )
            updated.append(
                SourceIdentity(
                    rehab_calculation_item_uid=identity.rehab_calculation_item_uid,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                    governed_scope_id=row.governed_scope_id,
                    scope_mapping_method=row.mapping_method,
                    scope_mapping_reviewed_by=row.reviewed_by,
                    scope_mapping_reviewed_at=row.reviewed_at,
                )
            )
        else:
            updated.append(
                SourceIdentity(
                    rehab_calculation_item_uid=identity.rehab_calculation_item_uid,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                )
            )
    overlaid = export.model_copy(update={"source_identities": updated})
    overlaid.verify_source_snapshot_sha256()
    return overlaid


def validate_review_output_path(
    value: str | Path,
    *,
    repository_root: str | Path,
    required_suffix: str,
) -> Path:
    """Constrain row-level review artifacts to private/processed repository lanes."""

    root = Path(repository_root).resolve()
    candidate = Path(value)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve(
        strict=False
    )
    allowed = (
        (root / "data/private").resolve(strict=False),
        (root / "data/processed").resolve(strict=False),
    )
    if not any(resolved.is_relative_to(parent) for parent in allowed):
        raise ReviewedSidecarError(
            "reviewed mapping outputs must stay under data/private or data/processed"
        )
    if resolved.suffix.casefold() != required_suffix:
        raise ReviewedSidecarError(f"reviewed mapping output must use {required_suffix}")
    return resolved


def _stage_private_text(path: Path, payload: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", text=True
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
        temporary.unlink(missing_ok=True)
        raise


def write_reviewed_mapping_artifacts(
    artifacts: ReviewedMappingArtifacts,
    *,
    sidecar_output: str | Path,
    crosswalk_output: str | Path,
    summary_output: str | Path,
) -> None:
    """Atomically publish three owner-only files without overwriting any target."""

    payloads = (
        (Path(sidecar_output), artifacts.sidecar_csv),
        (Path(crosswalk_output), artifacts.crosswalk_csv),
        (Path(summary_output), artifacts.summary_json),
    )
    resolved = [path.resolve(strict=False) for path, _ in payloads]
    if len(set(resolved)) != len(resolved):
        raise ReviewedSidecarError("reviewed mapping output paths must be distinct")
    if any(os.path.lexists(path) for path, _ in payloads):
        raise ReviewedSidecarError("reviewed mapping output exists; refusing to overwrite")
    staged: list[tuple[Path, Path]] = []
    published: list[tuple[Path, Path]] = []
    try:
        for path, payload in payloads:
            staged.append((path, _stage_private_text(path, payload)))
        for path, temporary in staged:
            os.link(temporary, path)
            path.chmod(0o600)
            published.append((path, temporary))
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
        for _, temporary in staged:
            temporary.unlink(missing_ok=True)
        if rollback_failed:
            raise ReviewedSidecarError(
                "reviewed mapping publication failed and rollback was incomplete"
            ) from exc
        raise ReviewedSidecarError(
            "reviewed mapping publication failed; partial outputs were rolled back"
        ) from exc
    for _, temporary in staged:
        temporary.unlink(missing_ok=True)


__all__ = [
    "COMPILER_VERSION",
    "ReviewedItemSidecarRow",
    "ReviewedMappingArtifacts",
    "ReviewedSidecarError",
    "SIDECAR_COLUMNS",
    "SIDECAR_VERSION",
    "SUMMARY_VERSION",
    "SidecarDecision",
    "compile_reviewed_mapping_artifacts",
    "load_reviewed_item_sidecar",
    "overlay_reviewed_item_sidecar",
    "validate_review_output_path",
    "write_reviewed_mapping_artifacts",
]

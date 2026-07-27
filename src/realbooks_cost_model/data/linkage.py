"""Governed property/project identity registries for the prospective lane.

Addresses, dates, categories, vendors, and derived episodes are never stable
identifiers. This module records explicit mappings and review decisions without
placing identity fields in the production feature contract.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LinkageMethod(StrEnum):
    upstream_canonical = "upstream_canonical"
    deterministic_mapping = "deterministic_mapping"
    operator_entered = "operator_entered"
    reviewed_alias = "reviewed_alias"
    provisional_episode = "provisional_episode"


class LinkageConfidence(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"
    unknown = "unknown"


class ReviewerDecision(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    ambiguous = "ambiguous"


class ProjectStatus(StrEnum):
    proposed = "proposed"
    active = "active"
    completed = "completed"
    canceled = "canceled"
    superseded = "superseded"


class LinkageAction(StrEnum):
    create = "create"
    map_upstream = "map_upstream"
    review = "review"
    merge = "merge"
    split = "split"
    supersede = "supersede"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("linkage timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


class PropertyIdentity(BaseModel):
    """Stable internal property identity; mutable address text is excluded."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    internal_property_id: str = Field(
        default_factory=lambda: f"prop_{uuid.uuid4().hex[:16]}"
    )
    upstream_system: str | None = Field(default=None, max_length=128)
    upstream_identifier: str | None = Field(default=None, max_length=256)
    mapping_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    mapping_method: LinkageMethod
    mapping_confidence: LinkageConfidence
    reviewer_decision: ReviewerDecision = ReviewerDecision.pending
    alias_tokens: tuple[str, ...] = ()
    superseded_property_ids: tuple[str, ...] = ()

    _timestamp = field_validator("mapping_timestamp")(_utc)

    @model_validator(mode="after")
    def validate_mapping(self) -> "PropertyIdentity":
        if bool(self.upstream_system) != bool(self.upstream_identifier):
            raise ValueError(
                "upstream_system and upstream_identifier must be supplied together"
            )
        if (
            self.reviewer_decision == ReviewerDecision.approved
            and self.mapping_confidence == LinkageConfidence.low
        ):
            raise ValueError("low-confidence mappings cannot be approved")
        return self


class ProjectIdentity(BaseModel):
    """Stable governed work-scope identity, distinct from a property."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    internal_project_id: str = Field(
        default_factory=lambda: f"proj_{uuid.uuid4().hex[:16]}"
    )
    internal_property_id: str = Field(min_length=6, max_length=128)
    upstream_system: str | None = Field(default=None, max_length=128)
    upstream_project_id: str | None = Field(default=None, max_length=256)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    project_status: ProjectStatus = ProjectStatus.proposed
    linkage_method: LinkageMethod
    linkage_confidence: LinkageConfidence
    reviewer_decision: ReviewerDecision = ReviewerDecision.pending
    superseded_project_ids: tuple[str, ...] = ()

    _timestamp = field_validator("created_at")(_utc)

    @model_validator(mode="after")
    def validate_mapping(self) -> "ProjectIdentity":
        if bool(self.upstream_system) != bool(self.upstream_project_id):
            raise ValueError(
                "upstream_system and upstream_project_id must be supplied together"
            )
        if (
            self.linkage_method == LinkageMethod.provisional_episode
            and self.reviewer_decision == ReviewerDecision.approved
        ):
            raise ValueError(
                "a provisional date-gap episode cannot be silently approved"
            )
        return self


class LinkageAuditEvent(BaseModel):
    """Append-only merge/split/review history."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    linkage_event_id: str = Field(
        default_factory=lambda: f"le_{uuid.uuid4().hex[:16]}"
    )
    event_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    entity_type: str = Field(pattern=r"^(property|project)$")
    entity_id: str
    action: LinkageAction
    related_ids: tuple[str, ...] = ()
    method: LinkageMethod
    confidence: LinkageConfidence
    reviewer_decision: ReviewerDecision
    reason: str = Field(min_length=3, max_length=1000)

    _timestamp = field_validator("event_timestamp")(_utc)


class LinkageRegistry:
    """Small CSV-backed research registry with append-only audit history."""

    def __init__(self, directory: str | Path) -> None:
        root = Path(directory)
        self.property_path = root / "property_registry.csv"
        self.project_path = root / "project_registry.csv"
        self.audit_path = root / "linkage_audit.csv"

    def register_property(self, identity: PropertyIdentity) -> None:
        frame = self._load(self.property_path)
        self._reject_duplicate(
            frame,
            "internal_property_id",
            identity.internal_property_id,
        )
        if identity.upstream_identifier and not frame.empty:
            duplicate = (
                frame.get("upstream_system", pd.Series(dtype=str))
                .fillna("")
                .eq(identity.upstream_system)
                & frame.get("upstream_identifier", pd.Series(dtype=str))
                .fillna("")
                .eq(identity.upstream_identifier)
            )
            if duplicate.any():
                raise ValueError("upstream property mapping already exists")
        self._append_model(self.property_path, frame, identity)
        self._record_event(
            LinkageAuditEvent(
                entity_type="property",
                entity_id=identity.internal_property_id,
                action=LinkageAction.create,
                method=identity.mapping_method,
                confidence=identity.mapping_confidence,
                reviewer_decision=identity.reviewer_decision,
                reason="property identity registered",
            )
        )

    def register_project(self, identity: ProjectIdentity) -> None:
        properties = self._load(self.property_path)
        if properties.empty or not properties["internal_property_id"].astype(str).eq(
            identity.internal_property_id
        ).any():
            raise ValueError("project must reference a registered property")
        frame = self._load(self.project_path)
        self._reject_duplicate(
            frame, "internal_project_id", identity.internal_project_id
        )
        self._append_model(self.project_path, frame, identity)
        self._record_event(
            LinkageAuditEvent(
                entity_type="project",
                entity_id=identity.internal_project_id,
                action=LinkageAction.create,
                method=identity.linkage_method,
                confidence=identity.linkage_confidence,
                reviewer_decision=identity.reviewer_decision,
                reason="project identity registered",
            )
        )

    def record_merge(
        self,
        *,
        entity_type: str,
        surviving_id: str,
        superseded_ids: tuple[str, ...],
        reason: str,
        reviewer_decision: ReviewerDecision,
    ) -> None:
        if reviewer_decision != ReviewerDecision.approved:
            raise ValueError("identity merges require an approved human decision")
        if not superseded_ids or surviving_id in superseded_ids:
            raise ValueError("merge requires distinct superseded identifiers")
        self._record_event(
            LinkageAuditEvent(
                entity_type=entity_type,
                entity_id=surviving_id,
                action=LinkageAction.merge,
                related_ids=superseded_ids,
                method=LinkageMethod.reviewed_alias,
                confidence=LinkageConfidence.high,
                reviewer_decision=reviewer_decision,
                reason=reason,
            )
        )

    def record_split(
        self,
        *,
        entity_type: str,
        source_id: str,
        replacement_ids: tuple[str, ...],
        reason: str,
        reviewer_decision: ReviewerDecision,
    ) -> None:
        if reviewer_decision != ReviewerDecision.approved:
            raise ValueError("identity splits require an approved human decision")
        if len(set(replacement_ids)) < 2 or source_id in replacement_ids:
            raise ValueError("split requires at least two distinct replacement IDs")
        self._record_event(
            LinkageAuditEvent(
                entity_type=entity_type,
                entity_id=source_id,
                action=LinkageAction.split,
                related_ids=replacement_ids,
                method=LinkageMethod.reviewed_alias,
                confidence=LinkageConfidence.high,
                reviewer_decision=reviewer_decision,
                reason=reason,
            )
        )

    def load_audit(self) -> pd.DataFrame:
        return self._load(self.audit_path)

    def review_queue(self) -> pd.DataFrame:
        """Return mappings that cannot be treated as stable without review."""

        rows: list[pd.DataFrame] = []
        properties = self._load(self.property_path)
        if not properties.empty:
            pending = properties[
                properties["reviewer_decision"].isin(
                    {
                        ReviewerDecision.pending.value,
                        ReviewerDecision.ambiguous.value,
                    }
                )
            ].copy()
            pending["entity_type"] = "property"
            pending["entity_id"] = pending["internal_property_id"]
            rows.append(pending)
        projects = self._load(self.project_path)
        if not projects.empty:
            pending = projects[
                projects["reviewer_decision"].isin(
                    {
                        ReviewerDecision.pending.value,
                        ReviewerDecision.ambiguous.value,
                    }
                )
                | projects["linkage_method"].eq(
                    LinkageMethod.provisional_episode.value
                )
            ].copy()
            pending["entity_type"] = "project"
            pending["entity_id"] = pending["internal_project_id"]
            rows.append(pending)
        if not rows:
            return pd.DataFrame(
                columns=["entity_type", "entity_id", "reviewer_decision"]
            )
        return pd.concat(rows, ignore_index=True, sort=False)

    @staticmethod
    def _load(path: Path) -> pd.DataFrame:
        return pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame()

    @staticmethod
    def _reject_duplicate(frame: pd.DataFrame, column: str, value: str) -> None:
        if not frame.empty and frame[column].astype(str).eq(value).any():
            raise ValueError(f"{column} already exists: {value}")

    def _append_model(
        self,
        path: Path,
        frame: pd.DataFrame,
        model: BaseModel,
    ) -> None:
        row = {
            key: (
                json.dumps(value)
                if isinstance(value, (tuple, list, dict))
                else value.isoformat()
                if isinstance(value, datetime)
                else value.value
                if isinstance(value, StrEnum)
                else value
            )
            for key, value in model.model_dump().items()
        }
        self._atomic_write(pd.concat([frame, pd.DataFrame([row])], ignore_index=True), path)

    def _record_event(self, event: LinkageAuditEvent) -> None:
        self._append_model(self.audit_path, self._load(self.audit_path), event)

    @staticmethod
    def _atomic_write(frame: pd.DataFrame, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            prefix=f".{path.stem}.",
            dir=path.parent,
            delete=False,
            encoding="utf-8",
        ) as stream:
            temporary = Path(stream.name)
            frame.to_csv(stream, index=False)
        temporary.replace(path)

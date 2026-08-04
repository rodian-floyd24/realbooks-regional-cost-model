"""Governed commands around the frozen property estimator.

Streamlit is an adapter to this module. Authorization, freshness, evidence
eligibility, reconciliation, and append-only sequencing are enforced here.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from realbooks_cost_model.evaluation.property_operations import (
    BidMappingStatus,
    CompletionStatus,
    NormalizedBidLine,
    OperationalLearningStore,
    ProspectiveEstimateRecord,
    RecordOrigin,
    VarianceCause,
)
from realbooks_cost_model.pricing.property_estimator import (
    EstimateInputFingerprint,
    PropertyEstimate,
    StaleEstimateError,
    property_estimate_csv,
    property_version_contract,
    require_fresh_estimate,
)
from realbooks_cost_model.pricing.property_exports import property_estimate_pdf_bytes

RECONCILIATION_POLICY_VERSION = "document-total-reconciliation.v1"
RECONCILIATION_TOLERANCE = 0.01


class ApplicationRole(StrEnum):
    estimator = "estimator"
    reviewer = "reviewer"
    administrator = "administrator"


class ActorContext(BaseModel):
    actor_id: str = Field(min_length=1)
    roles: frozenset[ApplicationRole]
    authenticated_at: datetime
    identity_provider: str = Field(min_length=1)
    session_id: str | None = None
    demo: bool = False


class AuthorizationError(PermissionError):
    pass


class DocumentStatus(StrEnum):
    draft = "draft"
    submitted = "submitted"


class DocumentHashBasis(StrEnum):
    file_bytes_sha256 = "file_bytes_sha256"
    utf8_text_sha256 = "utf8_text_sha256"
    external_reference = "external_reference"


class ReconciliationException(BaseModel):
    difference: float
    reason: str = Field(min_length=1)
    actor_id: str
    recorded_at: datetime
    review_status: Literal["pending", "approved", "rejected"] = "pending"
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class ContractorDocument(BaseModel):
    document_id: str = Field(default_factory=lambda: f"doc_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    contractor_identity_token: str = Field(min_length=1)
    original_document_reference: str = Field(min_length=1)
    original_filename: str | None = None
    document_mime_type: str | None = None
    original_document_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    hash_basis: DocumentHashBasis
    original_document_text: str | None = None
    received_date: date
    subtotal: float = Field(ge=0)
    tax: float = Field(default=0, ge=0)
    markup: float = Field(default=0, ge=0)
    permit_amount: float = Field(default=0, ge=0)
    document_total: float = Field(ge=0)
    inclusions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    status: DocumentStatus = DocumentStatus.draft
    lines: list[NormalizedBidLine] = Field(default_factory=list)
    reconciliation_policy_version: str = RECONCILIATION_POLICY_VERSION
    reconciliation_exception: ReconciliationException | None = None
    actor_id: str
    record_origin: RecordOrigin
    version_contract: dict[str, str]
    canonical_input_sha256: str
    created_at: datetime
    submitted_at: datetime | None = None

    @property
    def reconciliation_difference(self) -> float:
        return round(
            self.document_total
            - (sum(line.amount for line in self.lines) + self.tax + self.markup + self.permit_amount),
            2,
        )

    @model_validator(mode="after")
    def validate_submission(self) -> "ContractorDocument":
        if self.status == DocumentStatus.submitted:
            if not self.lines:
                raise ValueError("submitted contractor documents require at least one line")
            exception_approved = (
                self.reconciliation_exception is not None
                and self.reconciliation_exception.review_status == "approved"
            )
            if abs(self.reconciliation_difference) > RECONCILIATION_TOLERANCE and not exception_approved:
                raise ValueError("document total does not reconcile and has no approved exception")
        return self


class AcceptedBidEvent(BaseModel):
    accepted_bid_event_id: str = Field(default_factory=lambda: f"abe_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    document_id: str
    supersedes_event_id: str | None = None
    actor_id: str
    accepted_at: datetime
    rationale: str = Field(min_length=1)
    canonical_input_sha256: str
    version_contract: dict[str, str]


class ChangeOrderEvent(BaseModel):
    change_order_id: str = Field(default_factory=lambda: f"co_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    accepted_bid_event_id: str | None = None
    scope_line_id: str | None = None
    amount: float
    description: str = Field(min_length=1)
    approval_status: Literal["proposed", "approved", "rejected"] = "proposed"
    approval_actor_id: str | None = None
    approval_timestamp: datetime | None = None
    variance_cause: VarianceCause
    quantity_change: float | None = None
    unit: str | None = None
    supporting_document_reference: str | None = None
    supporting_document_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    record_origin: RecordOrigin
    actor_id: str
    recorded_at: datetime
    canonical_input_sha256: str


class ReviewedLineOutcome(BaseModel):
    line_outcome_id: str = Field(default_factory=lambda: f"rlo_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    scope_line_id: str
    controlled_scope_id: str
    final_line_amount: float = Field(gt=0)
    final_quantity: float = Field(gt=0)
    unit: str = Field(min_length=1)
    accounting_ambiguity_resolved: bool
    reviewed_for_median: bool
    mapping_confidence: float = Field(ge=0, le=1)
    variance_cause: VarianceCause
    related_change_order_ids: list[str] = Field(default_factory=list)
    reviewer_id: str
    review_timestamp: datetime
    review_rationale: str = Field(min_length=1)
    median_builder_eligible: bool
    version_contract: dict[str, str]
    record_origin: RecordOrigin
    canonical_input_sha256: str


class FinalOutcomeAggregate(BaseModel):
    outcome_id: str = Field(default_factory=lambda: f"fo_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    accepted_bid_event_id: str
    change_order_ids: list[str]
    reviewed_line_outcome_ids: list[str]
    final_invoice_reference: str = Field(min_length=1)
    final_invoice_amount: float = Field(gt=0)
    final_paid_amount: float = Field(gt=0)
    completion_status: CompletionStatus
    completion_date: date | None = None
    cancellation_or_partial_reason: str | None = None
    variance_causes: list[VarianceCause]
    actor_id: str
    recorded_at: datetime
    record_origin: RecordOrigin
    canonical_input_sha256: str
    version_contract: dict[str, str]

    @model_validator(mode="after")
    def validate_completion(self) -> "FinalOutcomeAggregate":
        if self.completion_status == CompletionStatus.completed and self.completion_date is None:
            raise ValueError("completed outcomes require a completion date")
        if self.completion_status != CompletionStatus.completed and not self.cancellation_or_partial_reason:
            raise ValueError("partial and cancelled outcomes require a reason")
        return self


def document_sha256(*, file_bytes: bytes | None = None, text: str | None = None) -> tuple[str | None, DocumentHashBasis]:
    if file_bytes is not None:
        return hashlib.sha256(file_bytes).hexdigest(), DocumentHashBasis.file_bytes_sha256
    if text is not None:
        return hashlib.sha256(text.encode("utf-8")).hexdigest(), DocumentHashBasis.utf8_text_sha256
    return None, DocumentHashBasis.external_reference


class GovernedPropertyService:
    """Single public command path for estimate and operational evidence writes."""

    def __init__(self, store: OperationalLearningStore) -> None:
        self.store = store
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.store.path)

    def _migrate(self) -> None:
        with self._connect() as connection:
            for table in ("contractor_documents", "accepted_bid_events", "change_order_events", "reviewed_line_outcomes", "final_outcome_aggregates", "operational_audit_log"):
                connection.execute(f"CREATE TABLE IF NOT EXISTS {table}(record_id TEXT PRIMARY KEY, parent_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL)")
            connection.execute(
                "INSERT OR IGNORE INTO operational_schema_migrations(version, applied_at) VALUES (?, ?)",
                (3, datetime.now(timezone.utc).isoformat()),
            )

    @staticmethod
    def _authorize(actor: ActorContext | None, *roles: ApplicationRole) -> ApplicationRole:
        if actor is None:
            raise AuthorizationError("an authenticated actor is required")
        used = next((role for role in roles if role in actor.roles), None)
        if used is None:
            raise AuthorizationError(f"one of these roles is required: {', '.join(role.value for role in roles)}")
        return used

    @staticmethod
    def _fresh(estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint) -> None:
        require_fresh_estimate(estimate, fingerprint)

    def _append(self, table: str, record_id: str, parent_id: str, recorded_at: datetime, payload: dict[str, object], *, actor: ActorContext, role_used: ApplicationRole, rationale: str | None = None) -> None:
        try:
            with self._connect() as connection:
                connection.execute(f"INSERT INTO {table} VALUES (?, ?, ?, ?)", (record_id, parent_id, recorded_at.isoformat(), json.dumps(payload, sort_keys=True)))
                audit_id = f"audit_{uuid.uuid4().hex[:20]}"
                audit = {
                    "audit_id": audit_id,
                    "actor_id": actor.actor_id,
                    "role_used": role_used.value,
                    "action": table,
                    "target_record": record_id,
                    "timestamp": recorded_at.isoformat(),
                    "result": "succeeded",
                    "rationale": rationale,
                }
                connection.execute(
                    "INSERT INTO operational_audit_log VALUES (?, ?, ?, ?)",
                    (audit_id, parent_id, recorded_at.isoformat(), json.dumps(audit, sort_keys=True)),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"duplicate append-only record: {record_id}") from exc

    def _list(self, table: str, parent_id: str) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(f"SELECT payload_json FROM {table} WHERE parent_id=? ORDER BY recorded_at, record_id", (parent_id,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def _audit_only(self, *, actor: ActorContext, role: ApplicationRole, action: str, target: str, parent_id: str, timestamp: datetime) -> None:
        audit_id = f"audit_{uuid.uuid4().hex[:20]}"
        payload = {"audit_id": audit_id, "actor_id": actor.actor_id, "role_used": role.value, "action": action, "target_record": target, "timestamp": timestamp.isoformat(), "result": "succeeded", "rationale": None}
        with self._connect() as connection:
            connection.execute("INSERT INTO operational_audit_log VALUES (?, ?, ?, ?)", (audit_id, parent_id, timestamp.isoformat(), json.dumps(payload, sort_keys=True)))

    def capture_estimate(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, *, origin: RecordOrigin = RecordOrigin.prospective_live) -> ProspectiveEstimateRecord:
        role = self._authorize(actor, ApplicationRole.estimator)
        self._fresh(estimate, fingerprint)
        if actor.demo and origin != RecordOrigin.demo:
            raise AuthorizationError("demo actors may write only demo-origin evidence")
        record = ProspectiveEstimateRecord.from_estimate(estimate).model_copy(update={"record_origin": origin, "eligible_for_prospective_gates": origin == RecordOrigin.prospective_live})
        self.store.append_estimate(record)
        self._audit_only(actor=actor, role=role, action="capture_operational_estimate", target=record.operational_estimate_id, parent_id=record.operational_estimate_id, timestamp=record.recorded_at)
        return record

    def export_csv(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext) -> str:
        self._authorize(actor, ApplicationRole.estimator, ApplicationRole.reviewer, ApplicationRole.administrator)
        self._fresh(estimate, fingerprint)
        return property_estimate_csv(estimate)

    def export_pdf(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext) -> bytes:
        self._authorize(actor, ApplicationRole.estimator, ApplicationRole.reviewer, ApplicationRole.administrator)
        self._fresh(estimate, fingerprint)
        return property_estimate_pdf_bytes(estimate)

    def save_snapshot(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, estimate_store: object) -> str:
        self._authorize(actor, ApplicationRole.estimator)
        self._fresh(estimate, fingerprint)
        return estimate_store.save(estimate)  # type: ignore[attr-defined]

    def create_document(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, document: ContractorDocument) -> None:
        role = self._authorize(actor, ApplicationRole.estimator)
        self._fresh(estimate, fingerprint)
        if document.actor_id != actor.actor_id or document.canonical_input_sha256 != fingerprint.canonical_input_sha256:
            raise ValueError("document audit or estimate binding does not match command context")
        self._append("contractor_documents", document.document_id, document.operational_estimate_id, document.created_at, document.model_dump(mode="json"), actor=actor, role_used=role)

    def submit_document(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, document: ContractorDocument) -> ContractorDocument:
        role = self._authorize(actor, ApplicationRole.estimator)
        self._fresh(estimate, fingerprint)
        submitted = ContractorDocument.model_validate({
            **document.model_dump(),
            "status": DocumentStatus.submitted,
            "submitted_at": datetime.now(timezone.utc),
        })
        duplicate = [item for item in self._list("contractor_documents", document.operational_estimate_id) if item.get("document_id") != document.document_id and item.get("contractor_identity_token") == document.contractor_identity_token and ((document.original_document_sha256 and item.get("original_document_sha256") == document.original_document_sha256) or (not document.original_document_sha256 and item.get("original_document_reference") == document.original_document_reference))]
        if duplicate:
            raise ValueError("this contractor document has already been captured")
        self._append("contractor_documents", f"submission_{document.document_id}", document.operational_estimate_id, submitted.submitted_at or datetime.now(timezone.utc), submitted.model_dump(mode="json"), actor=actor, role_used=role)
        return submitted

    def accept_bid(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, event: AcceptedBidEvent) -> None:
        role = self._authorize(actor, ApplicationRole.reviewer)
        self._fresh(estimate, fingerprint)
        documents = self._list("contractor_documents", event.operational_estimate_id)
        if not any(item.get("document_id") == event.document_id and item.get("status") == "submitted" for item in documents):
            raise ValueError("accepted bid must reference a submitted document from this estimate")
        self._append("accepted_bid_events", event.accepted_bid_event_id, event.operational_estimate_id, event.accepted_at, event.model_dump(mode="json"), actor=actor, role_used=role, rationale=event.rationale)

    def add_change_order(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, event: ChangeOrderEvent) -> None:
        role = self._authorize(actor, ApplicationRole.estimator, ApplicationRole.reviewer)
        self._fresh(estimate, fingerprint)
        if event.scope_line_id and event.scope_line_id not in {line.line_id for line in estimate.scope_lines}:
            raise ValueError("change order references an unknown scope line")
        if event.approval_status == "approved" and ApplicationRole.reviewer not in actor.roles:
            raise AuthorizationError("only a reviewer may approve change orders")
        self._append("change_order_events", event.change_order_id, event.operational_estimate_id, event.recorded_at, event.model_dump(mode="json"), actor=actor, role_used=role)

    def review_line_outcome(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, outcome: ReviewedLineOutcome) -> None:
        role = self._authorize(actor, ApplicationRole.reviewer)
        self._fresh(estimate, fingerprint)
        line = next((item for item in estimate.scope_lines if item.line_id == outcome.scope_line_id), None)
        if line is None or line.scope_id != outcome.controlled_scope_id:
            raise ValueError("reviewed outcome must reference an existing controlled scope line")
        eligible = all((outcome.record_origin == RecordOrigin.prospective_live, outcome.accounting_ambiguity_resolved, outcome.reviewed_for_median, outcome.mapping_confidence >= 0.8, outcome.final_line_amount > 0, outcome.final_quantity > 0))
        if outcome.median_builder_eligible != eligible:
            raise ValueError("median eligibility must equal all governed eligibility conditions")
        self._append("reviewed_line_outcomes", outcome.line_outcome_id, outcome.operational_estimate_id, outcome.review_timestamp, outcome.model_dump(mode="json"), actor=actor, role_used=role, rationale=outcome.review_rationale)

    def capture_final_outcome(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, outcome: FinalOutcomeAggregate) -> None:
        role = self._authorize(actor, ApplicationRole.reviewer)
        self._fresh(estimate, fingerprint)
        accepted = self._list("accepted_bid_events", outcome.operational_estimate_id)
        if not any(item.get("accepted_bid_event_id") == outcome.accepted_bid_event_id for item in accepted):
            raise ValueError("final outcome requires an accepted bid from this estimate")
        existing = [FinalOutcomeAggregate.model_validate(item) for item in self._list("final_outcome_aggregates", outcome.operational_estimate_id)]
        if outcome.completion_status == CompletionStatus.completed and any(item.completion_status == CompletionStatus.completed for item in existing):
            raise ValueError("a completed final outcome already exists")
        self._append("final_outcome_aggregates", outcome.outcome_id, outcome.operational_estimate_id, outcome.recorded_at, outcome.model_dump(mode="json"), actor=actor, role_used=role, rationale=outcome.cancellation_or_partial_reason)

    def operational_projection(self, estimate: PropertyEstimate, fingerprint: EstimateInputFingerprint, actor: ActorContext, operational_estimate_id: str) -> dict[str, object]:
        self._authorize(actor, ApplicationRole.estimator, ApplicationRole.reviewer, ApplicationRole.administrator)
        self._fresh(estimate, fingerprint)
        versions = property_version_contract(estimate)
        tables = ("contractor_documents", "accepted_bid_events", "change_order_events", "reviewed_line_outcomes", "final_outcome_aggregates")
        records = {table: self._list(table, operational_estimate_id) for table in tables}
        for values in records.values():
            for value in values:
                contract = value.get("version_contract")
                if contract is not None and contract != versions:
                    raise ValueError("operational comparison contains incompatible version contracts")
        return {"operational_estimate_id": operational_estimate_id, "estimate_snapshot": estimate.model_dump(mode="json"), **records}

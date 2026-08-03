"""Immutable operational learning records and prospective evaluation policy.

These records surround the frozen property estimator. They never mutate its
scope medians, estimate snapshots, or evidence roles.
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, Field, model_validator

from realbooks_cost_model.governance.property_product_contract import (
    ProductContractVersions,
    versions_for_estimate,
)
from realbooks_cost_model.pricing.property_estimator import PropertyEstimate

DEFAULT_OPERATIONAL_STORE = Path("outputs/property_operations/property_learning.sqlite")
OPERATIONAL_SCHEMA_VERSION = 2
PERFORMANCE_POLICY_VERSION = "prospective-performance.v1"
PROMOTION_POLICY_VERSION = "evidence-promotion.v1"
GATE_POLICY_VERSION = "operational-gates.v1"


class Missingness(StrEnum):
    unknown = "unknown"
    not_collected = "not_collected"
    not_applicable = "not_applicable"


class RecordOrigin(StrEnum):
    prospective_live = "prospective_live"
    demo = "demo"
    fixture = "fixture"
    synthetic = "synthetic"
    backfill = "backfill"


class CompletionStatus(StrEnum):
    completed = "completed"
    partial = "partial"
    cancelled = "cancelled"


class OperationalScopeLine(BaseModel):
    line_id: str
    category: str
    scope_id: str
    construction_subcategory: str | None = None
    job_type: str | None = None
    quantity: float
    unit: str
    finish_level: str
    inspection_completeness: str
    evidence_level: str
    fallback_used: str
    resolved_allowance: float
    effective_allowance: float


class ProspectiveEstimateRecord(BaseModel):
    operational_estimate_id: str = Field(default_factory=lambda: f"oe_{uuid.uuid4().hex[:20]}")
    property_estimate_id: str
    property_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    estimate_timestamp: datetime
    versions: ProductContractVersions
    scope_lines: list[OperationalScopeLine]
    original_estimate_snapshot: dict[str, object]
    record_origin: RecordOrigin = RecordOrigin.prospective_live
    eligible_for_prospective_gates: bool = True
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def govern_origin(self) -> "ProspectiveEstimateRecord":
        if self.record_origin != RecordOrigin.prospective_live and self.eligible_for_prospective_gates:
            raise ValueError("demo, fixture, synthetic, and backfill estimates are gate-ineligible")
        if not self.scope_lines:
            raise ValueError("a complete prospective estimate requires at least one scope line")
        return self

    @classmethod
    def from_estimate(cls, estimate: PropertyEstimate) -> "ProspectiveEstimateRecord":
        if not estimate.property_id or not estimate.project_id:
            raise ValueError("stable property_id and project_id are required for operational capture")
        return cls(
            property_estimate_id=estimate.property_estimate_id,
            property_id=estimate.property_id,
            project_id=estimate.project_id,
            estimate_timestamp=estimate.updated_at,
            versions=versions_for_estimate(estimate),
            scope_lines=[
                OperationalScopeLine(
                    line_id=line.line_id, category=line.category, scope_id=line.scope_id,
                    construction_subcategory=line.construction_subcategory,
                    job_type=line.job_type, quantity=line.quantity, unit=line.unit,
                    finish_level=estimate.finish_level,
                    inspection_completeness=estimate.contingency_policy.inspection_completeness.value,
                    evidence_level=line.evidence.evidence_role.value,
                    fallback_used=line.selected_hierarchy_level,
                    resolved_allowance=line.resolved_median_allowance,
                    effective_allowance=line.effective_scope_allowance,
                ) for line in estimate.scope_lines
            ],
            original_estimate_snapshot=estimate.model_dump(mode="json"),
        )


class BidMappingStatus(StrEnum):
    mapped = "mapped"
    ambiguous_lump_sum = "ambiguous_lump_sum"
    unmapped = "unmapped"


class NormalizedBidLine(BaseModel):
    bid_line_id: str = Field(default_factory=lambda: f"bl_{uuid.uuid4().hex[:16]}")
    original_description: str = Field(min_length=1)
    amount: float = Field(ge=0)
    normalized_scope_id: str | None = None
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = None
    labor_material_inclusion: str = "unknown"
    inclusions: list[str] = Field(default_factory=list)
    tax_amount: float | None = Field(default=None, ge=0)
    markup_amount: float | None = Field(default=None, ge=0)
    permit_amount: float | None = Field(default=None, ge=0)
    exclusions: list[str] = Field(default_factory=list)
    mapping_confidence: float = Field(ge=0, le=1)
    mapping_status: BidMappingStatus

    @model_validator(mode="after")
    def prevent_false_precision(self) -> "NormalizedBidLine":
        if self.mapping_status != BidMappingStatus.mapped and self.normalized_scope_id is not None:
            raise ValueError("ambiguous or unmapped bid lines cannot be forced to a scope")
        if self.mapping_status == BidMappingStatus.mapped and not self.normalized_scope_id:
            raise ValueError("mapped bid lines require a normalized scope")
        if self.mapping_status == BidMappingStatus.mapped and self.amount <= 0:
            raise ValueError("comparable mapped bid lines require a positive amount")
        return self


class ContractorBidRecord(BaseModel):
    bid_id: str = Field(default_factory=lambda: f"bid_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    contractor_identity_token: str = Field(min_length=1)
    original_document_reference: str = Field(min_length=1)
    original_document_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    original_document_text: str | None = None
    received_at: datetime
    lines: list[NormalizedBidLine]
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total(self) -> float:
        return sum(line.amount for line in self.lines)


class VarianceCause(StrEnum):
    pricing_error = "pricing_error"
    scope_growth = "scope_growth"
    quantity_change = "quantity_change"
    mixed = "mixed"
    unresolved = "unresolved"


class ChangeOrderRecord(BaseModel):
    change_order_id: str = Field(default_factory=lambda: f"co_{uuid.uuid4().hex[:16]}")
    scope_line_id: str | None = None
    amount: float
    approved: bool = True
    cause: VarianceCause
    description: str = Field(min_length=1)


class FinalScopeOutcome(BaseModel):
    scope_line_id: str
    final_amount: float = Field(gt=0)
    final_quantity: float = Field(gt=0)
    unit: str = Field(min_length=1)
    accounting_ambiguity_resolved: bool = False
    reviewed_for_median: bool = False
    mapping_confidence: float = Field(default=1.0, ge=0, le=1)


class FinalOutcomeRecord(BaseModel):
    outcome_id: str = Field(default_factory=lambda: f"fo_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    accepted_bid_id: str | None = None
    approved_change_orders: list[ChangeOrderRecord] = Field(default_factory=list)
    final_invoice_amount: float | None = Field(default=None, ge=0)
    final_paid_amount: float | None = Field(default=None, ge=0)
    completion_status: CompletionStatus
    cancellation_or_partial_reason: str | None = None
    final_quantities: dict[str, float] = Field(default_factory=dict)
    scope_outcomes: list[FinalScopeOutcome] = Field(default_factory=list)
    variance_cause: VarianceCause = VarianceCause.unresolved
    completed_at: datetime | None = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def require_finalized_evidence(self) -> "FinalOutcomeRecord":
        if self.completion_status == CompletionStatus.completed:
            if self.final_paid_amount is None or self.final_paid_amount <= 0:
                raise ValueError("completed outcomes require a positive final paid amount")
            if self.completed_at is None:
                raise ValueError("completed outcomes require completed_at")
        elif not self.cancellation_or_partial_reason:
            raise ValueError("partial or cancelled outcomes require a reason")
        return self

    @property
    def approved_scope_growth(self) -> float:
        return sum(
            item.amount for item in self.approved_change_orders
            if item.approved and item.cause in {VarianceCause.scope_growth, VarianceCause.quantity_change}
        )


class OperationalLearningStore:
    """Append-only JSON records with explicit links and no estimate rewriting."""

    _tables = {"estimate": "operational_estimates", "bid": "contractor_bids", "outcome": "final_outcomes"}

    def __init__(self, path: str | Path = DEFAULT_OPERATIONAL_STORE) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            connection.executescript("""
            CREATE TABLE IF NOT EXISTS operational_schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS operational_estimates(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS contractor_bids(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS final_outcomes(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL);
            """)
            connection.execute("INSERT OR IGNORE INTO operational_schema_migrations VALUES (?, ?)", (OPERATIONAL_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()))

    def _estimate(self, operational_estimate_id: str) -> ProspectiveEstimateRecord:
        record = self.get("estimate", operational_estimate_id)
        return ProspectiveEstimateRecord.model_validate(record)

    def append_estimate(self, record: ProspectiveEstimateRecord) -> None:
        if record.eligible_for_prospective_gates:
            existing = [ProspectiveEstimateRecord.model_validate(item) for item in self.list("estimate")]
            if any(
                item.eligible_for_prospective_gates
                and (
                    (item.property_id == record.property_id and item.project_id == record.project_id)
                    or item.property_estimate_id == record.property_estimate_id
                )
                for item in existing
            ):
                raise ValueError("an eligible prospective record already exists for this property/project")
        self._insert("estimate", record.operational_estimate_id, record.property_id, record.project_id, record.recorded_at, record.model_dump(mode="json"))

    def append_bid(self, record: ContractorBidRecord) -> None:
        estimate = self._estimate(record.operational_estimate_id)
        existing = [ContractorBidRecord.model_validate(item) for item in self.list("bid")]
        if any(
            item.operational_estimate_id == record.operational_estimate_id
            and (
                record.original_document_sha256 is not None
                and item.original_document_sha256 == record.original_document_sha256
                or (
                    item.contractor_identity_token == record.contractor_identity_token
                    and item.original_document_reference == record.original_document_reference
                )
            )
            for item in existing
        ):
            raise ValueError("this contractor document lineage is already captured")
        self._insert("bid", record.bid_id, estimate.property_id, estimate.project_id, record.recorded_at, record.model_dump(mode="json"))

    def append_outcome(self, record: FinalOutcomeRecord) -> None:
        estimate = self._estimate(record.operational_estimate_id)
        existing_outcomes = [FinalOutcomeRecord.model_validate(item) for item in self.list("outcome")]
        if any(
            item.operational_estimate_id == record.operational_estimate_id
            and (
                item.outcome_id == record.outcome_id
                or (
                    item.completion_status == CompletionStatus.completed
                    and record.completion_status == CompletionStatus.completed
                )
                or bool(
                    {change.change_order_id for change in item.approved_change_orders}
                    & {change.change_order_id for change in record.approved_change_orders}
                )
            )
            for item in existing_outcomes
        ):
            raise ValueError("duplicate final outcome or change-order lineage")
        if record.accepted_bid_id is not None:
            try:
                bid = ContractorBidRecord.model_validate(self.get("bid", record.accepted_bid_id))
            except KeyError as exc:
                raise ValueError("accepted_bid_id does not exist") from exc
            if bid.operational_estimate_id != record.operational_estimate_id:
                raise ValueError("accepted bid belongs to a different operational estimate")
        self._insert("outcome", record.outcome_id, estimate.property_id, estimate.project_id, record.recorded_at, record.model_dump(mode="json"))

    def _insert(self, kind: str, record_id: str, property_id: str, project_id: str, recorded_at: datetime, payload: dict[str, object]) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(f"INSERT INTO {self._tables[kind]} VALUES (?, ?, ?, ?, ?)", (record_id, project_id, property_id, recorded_at.isoformat(), json.dumps(payload, sort_keys=True)))

    def get(self, kind: str, record_id: str) -> dict[str, object]:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(f"SELECT payload_json FROM {self._tables[kind]} WHERE record_id=?", (record_id,)).fetchone()
        if row is None:
            raise KeyError(record_id)
        return json.loads(row[0])

    def list(self, kind: str) -> list[dict[str, object]]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(f"SELECT payload_json FROM {self._tables[kind]} ORDER BY recorded_at").fetchall()
        return [json.loads(row[0]) for row in rows]


class EvaluationObservation(BaseModel):
    versions: ProductContractVersions
    property_id: str
    project_id: str
    line_id: str | None = None
    category: str | None = None
    scope_id: str | None = None
    construction_subcategory: str | None = None
    evidence_level: str | None = None
    estimate_amount: float = Field(ge=0)
    catalog_amount: float | None = Field(default=None, ge=0)
    hierarchy_unconfirmed_amount: float | None = Field(default=None, ge=0)
    hierarchy_confirmed_amount: float | None = Field(default=None, ge=0)
    override_amount: float | None = Field(default=None, ge=0)
    bid_amount: float | None = Field(default=None, ge=0)
    final_amount: float = Field(ge=0)
    low_amount: float | None = Field(default=None, ge=0)
    high_amount: float | None = Field(default=None, ge=0)
    approved_scope_growth: float = Field(default=0, ge=0)

    @property
    def comparable_final(self) -> float:
        return max(0.0, self.final_amount - self.approved_scope_growth)


class PerformanceSummary(BaseModel):
    policy_version: str = PERFORMANCE_POLICY_VERSION
    count: int
    median_absolute_error: float
    weighted_absolute_percentage_error: float | None
    mean_signed_error: float
    underestimation_rate: float
    p90_absolute_error: float
    p95_absolute_error: float
    low_high_coverage: float | None
    mean_range_width: float | None


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def summarize_performance(rows: Iterable[EvaluationObservation], *, amount_field: str = "estimate_amount", exclude_scope_growth: bool = True) -> PerformanceSummary:
    observations = list(rows)
    if not observations:
        raise ValueError("at least one evaluation observation is required")
    baseline = observations[0].versions
    for row in observations[1:]:
        if row.versions != baseline:
            raise ValueError("performance comparison contains unlike product versions")
    pairs = [(float(getattr(row, amount_field)), row.comparable_final if exclude_scope_growth else row.final_amount) for row in observations if getattr(row, amount_field) is not None]
    if not pairs:
        raise ValueError(f"no values are available for {amount_field}")
    signed = [estimate - actual for estimate, actual in pairs]
    absolute = [abs(value) for value in signed]
    denominator = sum(actual for _, actual in pairs)
    range_rows = [row for row in observations if row.low_amount is not None and row.high_amount is not None]
    return PerformanceSummary(
        count=len(pairs), median_absolute_error=statistics.median(absolute),
        weighted_absolute_percentage_error=sum(absolute) / denominator if denominator else None,
        mean_signed_error=statistics.mean(signed),
        underestimation_rate=sum(estimate < actual for estimate, actual in pairs) / len(pairs),
        p90_absolute_error=_percentile(absolute, .90), p95_absolute_error=_percentile(absolute, .95),
        low_high_coverage=(sum(float(row.low_amount) <= row.comparable_final <= float(row.high_amount) for row in range_rows) / len(range_rows)) if range_rows else None,
        mean_range_width=statistics.mean(float(row.high_amount) - float(row.low_amount) for row in range_rows) if range_rows else None,
    )


def grouped_performance(rows: Iterable[EvaluationObservation], field: str) -> dict[str, PerformanceSummary]:
    groups: dict[str, list[EvaluationObservation]] = defaultdict(list)
    for row in rows:
        groups[str(getattr(row, field) or "missing")].append(row)
    return {key: summarize_performance(value) for key, value in groups.items()}


def benchmark_summaries(rows: Iterable[EvaluationObservation]) -> dict[str, PerformanceSummary]:
    observations = list(rows)
    fields = {
        "faster_freedom_catalog_only": "catalog_amount", "realbooks_hierarchy_without_confirmed_construction": "hierarchy_unconfirmed_amount",
        "realbooks_hierarchy_confirmed_construction": "hierarchy_confirmed_amount", "contractor_bid": "bid_amount", "user_override": "override_amount",
    }
    return {label: summarize_performance(observations, amount_field=field) for label, field in fields.items() if any(getattr(row, field) is not None for row in observations)}


def transition_summaries(
    rows: Iterable[EvaluationObservation],
) -> dict[str, PerformanceSummary]:
    """Compare estimate→bid, bid→final, and estimate→final without conflation."""

    observations = list(rows)
    results = {"estimate_to_final": summarize_performance(observations)}
    bid_rows = [row for row in observations if row.bid_amount is not None]
    if bid_rows:
        estimate_to_bid = [
            row.model_copy(
                update={"final_amount": float(row.bid_amount), "approved_scope_growth": 0}
            )
            for row in bid_rows
        ]
        results["estimate_to_bid"] = summarize_performance(estimate_to_bid)
        results["bid_to_final"] = summarize_performance(
            bid_rows, amount_field="bid_amount"
        )
    return results


class GateStatus(BaseModel):
    gate: str
    requirement: str
    current_count: int
    threshold: int | None
    passed: bool
    result: str


def operational_gates(*, complete_estimates: int, comparable_bid_projects: int, completed_properties: int, market_count: int = 0) -> list[GateStatus]:
    return [
        GateStatus(gate="intake_validation", requirement="25 complete prospective estimates", current_count=complete_estimates, threshold=25, passed=complete_estimates >= 25, result="Evaluate workflow completeness"),
        GateStatus(gate="bid_comparison", requirement="20 projects with comparable bids", current_count=comparable_bid_projects, threshold=20, passed=comparable_bid_projects >= 20, result="Measure estimate-to-bid error"),
        GateStatus(gate="early_outcomes", requirement="15 completed projects", current_count=completed_properties, threshold=15, passed=completed_properties >= 15, result="Diagnostic analysis only"),
        GateStatus(gate="calibration_candidate", requirement="30+ completed independently linked properties", current_count=completed_properties, threshold=30, passed=completed_properties >= 30, result="Test interval calibration"),
        GateStatus(gate="accuracy_claim", requirement="larger multi-market prospective sample with stable results and Ray approval", current_count=completed_properties, threshold=None, passed=False, result=f"Decision required; markets represented: {market_count}"),
    ]


class EligibleGateCounts(BaseModel):
    complete_estimates: int
    comparable_bid_projects: int
    completed_properties: int
    market_count: int


def eligible_gate_counts(
    estimates: Iterable[ProspectiveEstimateRecord],
    bids: Iterable[ContractorBidRecord],
    outcomes: Iterable[FinalOutcomeRecord],
) -> EligibleGateCounts:
    """Count only positive, live, independently linked prospective evidence."""

    eligible = {
        item.operational_estimate_id: item
        for item in estimates
        if item.record_origin == RecordOrigin.prospective_live
        and item.eligible_for_prospective_gates
        and item.property_id
        and item.project_id
        and item.scope_lines
    }
    unique_pairs = {(item.property_id, item.project_id) for item in eligible.values()}
    comparable_projects = {
        eligible[bid.operational_estimate_id].project_id
        for bid in bids
        if bid.operational_estimate_id in eligible
        and any(line.mapping_status == BidMappingStatus.mapped and line.amount > 0 for line in bid.lines)
    }
    completed_properties = {
        eligible[outcome.operational_estimate_id].property_id
        for outcome in outcomes
        if outcome.operational_estimate_id in eligible
        and outcome.completion_status == CompletionStatus.completed
        and outcome.final_paid_amount is not None
        and outcome.final_paid_amount > 0
    }
    markets = {
        str(item.original_estimate_snapshot.get("state", "")).strip()
        for item in eligible.values()
        if str(item.original_estimate_snapshot.get("state", "")).strip()
    }
    return EligibleGateCounts(
        complete_estimates=len(unique_pairs),
        comparable_bid_projects=len(comparable_projects),
        completed_properties=len(completed_properties),
        market_count=len(markets),
    )


class PromotionCandidate(BaseModel):
    comparable_scope_quantity: bool
    real_property_project_link: bool
    temporally_valid: bool
    accounting_ambiguity_resolved: bool
    independent_property_count: int = Field(ge=0)
    minimum_independent_properties: int = Field(default=30, ge=1)
    prospective_improvement_demonstrated: bool


class PromotionDecision(BaseModel):
    policy_version: str = PROMOTION_POLICY_VERSION
    eligible_for_ray_review: bool
    auto_promoted: bool = False
    reasons: list[str]


def evaluate_promotion(candidate: PromotionCandidate) -> PromotionDecision:
    checks = {
        "scope and quantity are comparable": candidate.comparable_scope_quantity,
        "real property and project are linked": candidate.real_property_project_link,
        "evidence is temporally valid": candidate.temporally_valid,
        "accounting ambiguity is resolved": candidate.accounting_ambiguity_resolved,
        f"at least {candidate.minimum_independent_properties} independent properties support it": candidate.independent_property_count >= candidate.minimum_independent_properties,
        "prospective evaluation improves on the current fallback": candidate.prospective_improvement_demonstrated,
    }
    failures = [text for text, passed in checks.items() if not passed]
    return PromotionDecision(eligible_for_ray_review=not failures, reasons=failures or ["All gates passed; Ray must decide whether to promote."])


def estimate_maturity(evidence_level: str, *, comparable_bid_count: int = 0, completed_outcome_count: int = 0, calibrated: bool = False) -> str:
    if calibrated and completed_outcome_count >= 30:
        return "outcome-calibrated"
    if comparable_bid_count:
        return "bid-informed"
    if evidence_level == "observed":
        return "observed"
    if evidence_level in {"benchmark_supported", "synthetic_prior_supported", "mixed"}:
        return "benchmark-supported"
    return "catalog"

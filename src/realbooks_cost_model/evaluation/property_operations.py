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

OPERATIONAL_SCHEMA_VERSION = 5
DEFAULT_OPERATIONAL_STORE = Path(
    f"outputs/property_operations/property_learning.v{OPERATIONAL_SCHEMA_VERSION}.sqlite"
)
PERFORMANCE_POLICY_VERSION = "prospective-performance.v5"
PROMOTION_POLICY_VERSION = "evidence-promotion.v1"
GATE_POLICY_VERSION = "operational-gates.v3"
NO_SCOPE_ALIGNED_OUTCOMES = "NO_SCOPE_ALIGNED_OUTCOMES"
SCOPE_ALIGNED_RESULTS_AVAILABLE = "SCOPE_ALIGNED_RESULTS_AVAILABLE"
MIN_COMPARABLE_BID_MAPPING_CONFIDENCE = 0.8


def _aware_utc(value: datetime, *, field_name: str) -> datetime:
    """Normalize a governed timestamp and reject ambiguous naive datetimes."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone")
    return value.astimezone(timezone.utc)


def _require_not_before(
    later: datetime,
    earlier: datetime,
    *,
    message: str,
) -> None:
    if _aware_utc(later, field_name="later timestamp") < _aware_utc(
        earlier, field_name="earlier timestamp"
    ):
        raise ValueError(message)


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


class FinalPaidEvidenceSource(StrEnum):
    paid_invoice = "paid_invoice"
    payment_ledger = "payment_ledger"
    closing_statement = "closing_statement"
    contractor_final_statement = "contractor_final_statement"


class ScopeAlignmentStatus(StrEnum):
    """Review state for comparison with the immutable original estimate scope."""

    exact_original_scope = "exact_original_scope"
    reviewed_reconciled = "reviewed_reconciled"
    not_comparable = "not_comparable"
    unreviewed = "unreviewed"


class OperationalScopeLine(BaseModel):
    line_id: str
    category: str
    scope_id: str
    construction_subcategory: str | None = None
    job_type: str | None = None
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    finish_level: str
    inspection_completeness: str
    evidence_level: str
    fallback_used: str
    resolved_allowance: float = Field(ge=0, allow_inf_nan=False)
    effective_allowance: float = Field(ge=0, allow_inf_nan=False)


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
        _require_not_before(
            self.recorded_at,
            self.estimate_timestamp,
            message="prospective estimate record predates its estimate",
        )
        if self.record_origin != RecordOrigin.prospective_live and self.eligible_for_prospective_gates:
            raise ValueError("demo, fixture, synthetic, and backfill estimates are gate-ineligible")
        if not self.scope_lines:
            raise ValueError("a complete prospective estimate requires at least one scope line")
        line_ids = [line.line_id for line in self.scope_lines]
        if any(not line_id.strip() for line_id in line_ids) or len(line_ids) != len(
            set(line_ids)
        ):
            raise ValueError("operational scope line IDs must be non-empty and unique")
        try:
            frozen = PropertyEstimate.model_validate(self.original_estimate_snapshot)
        except (ValueError, TypeError) as exc:
            raise ValueError("original estimate snapshot is not a valid property estimate") from exc
        if frozen.property_estimate_id != self.property_estimate_id:
            raise ValueError("snapshot property estimate ID does not match the record")
        if frozen.property_id != self.property_id or frozen.project_id != self.project_id:
            raise ValueError("snapshot property/project lineage does not match the record")
        if frozen.updated_at != self.estimate_timestamp:
            raise ValueError("snapshot timestamp does not match the record")
        if versions_for_estimate(frozen) != self.versions:
            raise ValueError("snapshot versions do not match the frozen version contract")
        expected_lines = [
            OperationalScopeLine(
                line_id=line.line_id,
                category=line.category,
                scope_id=line.scope_id,
                construction_subcategory=line.construction_subcategory,
                job_type=line.job_type,
                quantity=line.quantity,
                unit=line.unit,
                finish_level=frozen.finish_level,
                inspection_completeness=(
                    frozen.contingency_policy.inspection_completeness.value
                ),
                evidence_level=line.evidence.evidence_role.value,
                fallback_used=line.selected_hierarchy_level,
                resolved_allowance=line.resolved_median_allowance,
                effective_allowance=line.effective_scope_allowance,
            )
            for line in frozen.scope_lines
        ]
        if expected_lines != self.scope_lines:
            raise ValueError("operational scope lines do not match the frozen snapshot")
        for line in frozen.scope_lines:
            if line.manual_override is None:
                continue
            _require_not_before(
                self.recorded_at,
                line.manual_override.recorded_at,
                message="manual override was recorded after the prospective freeze",
            )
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


class UserAdjustedBudgetRecord(BaseModel):
    """Immutable user budget captured after, and separately from, the estimate."""

    budget_id: str = Field(default_factory=lambda: f"ub_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str = Field(min_length=1)
    user_adjusted_budget_amount: float = Field(gt=0, allow_inf_nan=False)
    adjusted_at: datetime
    reason: str | None = Field(default=None, max_length=1000)
    based_on_original_scope: bool = True
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_timestamps(self) -> "UserAdjustedBudgetRecord":
        _require_not_before(
            self.recorded_at,
            self.adjusted_at,
            message="user-adjusted budget is recorded before it was adjusted",
        )
        return self


class BidMappingStatus(StrEnum):
    mapped = "mapped"
    ambiguous_lump_sum = "ambiguous_lump_sum"
    unmapped = "unmapped"


class BidCostCoverage(StrEnum):
    """Whether a normalized bid line covers the catalog's installed-cost basis."""

    labor_and_material = "labor_and_material"
    labor_only = "labor_only"
    material_only = "material_only"
    unknown = "unknown"


class BidAmountBasis(StrEnum):
    """Whether line ``amount`` already contains separately captured add-ons."""

    gross_inclusive = "gross_inclusive"
    net_before_addons = "net_before_addons"


class NormalizedBidLine(BaseModel):
    bid_line_id: str = Field(default_factory=lambda: f"bl_{uuid.uuid4().hex[:16]}")
    original_description: str = Field(min_length=1)
    amount: float = Field(ge=0, allow_inf_nan=False)
    amount_basis: BidAmountBasis = BidAmountBasis.gross_inclusive
    normalized_scope_id: str | None = None
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: str | None = None
    labor_material_inclusion: BidCostCoverage = BidCostCoverage.unknown
    inclusions: list[str] = Field(default_factory=list)
    tax_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    markup_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    permit_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    exclusions: list[str] = Field(default_factory=list)
    mapping_confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    mapping_status: BidMappingStatus

    @model_validator(mode="after")
    def prevent_false_precision(self) -> "NormalizedBidLine":
        if self.mapping_status != BidMappingStatus.mapped and self.normalized_scope_id is not None:
            raise ValueError("ambiguous or unmapped bid lines cannot be forced to a scope")
        if self.mapping_status == BidMappingStatus.mapped and not self.normalized_scope_id:
            raise ValueError("mapped bid lines require a normalized scope")
        if self.mapping_status == BidMappingStatus.mapped and self.amount <= 0:
            raise ValueError("comparable mapped bid lines require a positive amount")
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("bid quantity and unit must be supplied together")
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

    @model_validator(mode="after")
    def validate_timestamps(self) -> "ContractorBidRecord":
        _require_not_before(
            self.recorded_at,
            self.received_at,
            message="contractor bid is recorded before receipt",
        )
        if not self.lines:
            raise ValueError("contractor bid requires at least one line")
        if not self.original_document_sha256 and not self.original_document_text:
            raise ValueError(
                "contractor bid requires a document hash or preserved original text"
            )
        return self

    @property
    def total(self) -> float:
        return sum(
            line.amount
            + (
                (line.tax_amount or 0)
                + (line.markup_amount or 0)
                + (line.permit_amount or 0)
                if line.amount_basis == BidAmountBasis.net_before_addons
                else 0
            )
            for line in self.lines
        )


class ApprovedContractRecord(BaseModel):
    """Approved contract total, retained separately from quote and final cost."""

    contract_id: str = Field(default_factory=lambda: f"ct_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str = Field(min_length=1)
    accepted_bid_id: str | None = None
    approved_contract_amount: float = Field(gt=0, allow_inf_nan=False)
    approved_at: datetime
    original_document_reference: str = Field(min_length=1)
    scope_alignment_status: ScopeAlignmentStatus = ScopeAlignmentStatus.unreviewed
    reconciled_original_scope_contract_amount: float | None = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    reconciliation_note: str | None = Field(default=None, max_length=2000)
    reviewed_by_token: str | None = Field(default=None, max_length=200)
    reviewed_at: datetime | None = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_scope_alignment(self) -> "ApprovedContractRecord":
        _require_not_before(
            self.recorded_at,
            self.approved_at,
            message="approved contract is recorded before approval",
        )
        if (
            self.scope_alignment_status == ScopeAlignmentStatus.reviewed_reconciled
            and (
                self.reconciled_original_scope_contract_amount is None
                or not self.reconciliation_note
                or not self.reviewed_by_token
                or self.reviewed_at is None
            )
        ):
            raise ValueError(
                "reviewed reconciled contracts require amount, note, reviewer, and review time"
            )
        if (
            self.scope_alignment_status != ScopeAlignmentStatus.reviewed_reconciled
            and any(
                value is not None
                for value in (
                    self.reconciled_original_scope_contract_amount,
                    self.reconciliation_note,
                    self.reviewed_by_token,
                    self.reviewed_at,
                )
            )
        ):
            raise ValueError(
                "only reviewed reconciled contracts may provide reconciliation lineage"
            )
        if self.reviewed_at is not None:
            _require_not_before(
                self.reviewed_at,
                self.approved_at,
                message="contract scope review predates approval",
            )
            _require_not_before(
                self.recorded_at,
                self.reviewed_at,
                message="contract scope review postdates the recorded contract",
            )
        return self

    @property
    def comparable_contract_amount(self) -> float | None:
        if self.scope_alignment_status == ScopeAlignmentStatus.exact_original_scope:
            return self.approved_contract_amount
        if self.scope_alignment_status == ScopeAlignmentStatus.reviewed_reconciled:
            return self.reconciled_original_scope_contract_amount
        return None


class VarianceCause(StrEnum):
    pricing_error = "pricing_error"
    scope_growth = "scope_growth"
    quantity_change = "quantity_change"
    mixed = "mixed"
    unresolved = "unresolved"


class ChangeOrderRecord(BaseModel):
    change_order_id: str = Field(default_factory=lambda: f"co_{uuid.uuid4().hex[:16]}")
    scope_line_id: str | None = None
    amount: float = Field(allow_inf_nan=False)
    approved: bool = True
    cause: VarianceCause
    description: str = Field(min_length=1)


class FinalScopeOutcome(BaseModel):
    scope_line_id: str
    final_amount: float = Field(gt=0, allow_inf_nan=False)
    final_quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1)
    accounting_ambiguity_resolved: bool = False
    reviewed_for_median: bool = False
    mapping_confidence: float = Field(default=1.0, ge=0, le=1, allow_inf_nan=False)


class ScopeReconciliation(BaseModel):
    """Human-reviewable bridge from paid total to the frozen estimate scope."""

    status: ScopeAlignmentStatus = ScopeAlignmentStatus.unreviewed
    comparable_final_paid_amount: float | None = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    excluded_change_order_ids: list[str] = Field(default_factory=list)
    reconciliation_method: str | None = Field(default=None, max_length=500)
    reviewed_by_token: str | None = Field(default=None, max_length=200)
    reviewed_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_review_lineage(self) -> "ScopeReconciliation":
        if self.status == ScopeAlignmentStatus.reviewed_reconciled:
            if self.comparable_final_paid_amount is None:
                raise ValueError(
                    "reviewed reconciliation requires a comparable final paid amount"
                )
            if not (
                self.reconciliation_method
                and self.reviewed_by_token
                and self.reviewed_at
            ):
                raise ValueError(
                    "reviewed reconciliation requires method, reviewer token, and review time"
                )
        elif any(
            value is not None
            for value in (
                self.comparable_final_paid_amount,
                self.reconciliation_method,
                self.reviewed_by_token,
                self.reviewed_at,
            )
        ) or self.excluded_change_order_ids:
            raise ValueError(
                "only reviewed reconciliations may provide reconciliation lineage"
            )
        return self


class FinalOutcomeRecord(BaseModel):
    outcome_id: str = Field(default_factory=lambda: f"fo_{uuid.uuid4().hex[:20]}")
    operational_estimate_id: str
    accepted_bid_id: str | None = None
    approved_change_orders: list[ChangeOrderRecord] = Field(default_factory=list)
    final_invoice_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    final_paid_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    final_paid_evidence_source: FinalPaidEvidenceSource | None = None
    final_paid_document_reference: str | None = Field(default=None, min_length=1)
    final_paid_document_sha256: str | None = Field(
        default=None, pattern=r"^[a-f0-9]{64}$"
    )
    completion_status: CompletionStatus
    cancellation_or_partial_reason: str | None = None
    final_quantities: dict[str, float] = Field(default_factory=dict)
    scope_outcomes: list[FinalScopeOutcome] = Field(default_factory=list)
    variance_cause: VarianceCause = VarianceCause.unresolved
    scope_reconciliation: ScopeReconciliation = Field(
        default_factory=ScopeReconciliation
    )
    completed_at: datetime | None = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def require_finalized_evidence(self) -> "FinalOutcomeRecord":
        if self.completed_at is not None:
            _require_not_before(
                self.recorded_at,
                self.completed_at,
                message="final outcome is recorded before completion",
            )
        if any(
            not key.strip() or not math.isfinite(value) or value <= 0
            for key, value in self.final_quantities.items()
        ):
            raise ValueError("final quantities require non-empty line IDs and positive values")
        if self.completion_status == CompletionStatus.completed:
            if self.final_paid_amount is None or self.final_paid_amount <= 0:
                raise ValueError("completed outcomes require a positive final paid amount")
            if self.completed_at is None:
                raise ValueError("completed outcomes require completed_at")
            if (
                self.scope_reconciliation.status
                in {
                    ScopeAlignmentStatus.exact_original_scope,
                    ScopeAlignmentStatus.reviewed_reconciled,
                }
                and (
                    self.final_paid_evidence_source is None
                    or not self.final_paid_document_reference
                    or not self.final_paid_document_sha256
                )
            ):
                raise ValueError(
                    "scope-aligned final requires source, document reference, and SHA-256"
                )
        elif not self.cancellation_or_partial_reason:
            raise ValueError("partial or cancelled outcomes require a reason")
        if self.scope_reconciliation.status == ScopeAlignmentStatus.exact_original_scope:
            non_pricing_change = any(
                item.approved
                and item.cause != VarianceCause.pricing_error
                for item in self.approved_change_orders
            )
            if non_pricing_change:
                raise ValueError(
                    "non-pricing change orders require reviewed reconciliation"
                )
            if self.variance_cause != VarianceCause.pricing_error:
                raise ValueError(
                    "exact original scope requires a pricing-error-only variance classification"
                )
        reconciliation = self.scope_reconciliation
        if reconciliation.status == ScopeAlignmentStatus.reviewed_reconciled:
            if self.completed_at is None or reconciliation.reviewed_at is None:
                raise ValueError(
                    "reviewed reconciliation requires completion and review times"
                )
            _require_not_before(
                reconciliation.reviewed_at,
                self.completed_at,
                message="scope reconciliation predates project completion",
            )
            _require_not_before(
                self.recorded_at,
                reconciliation.reviewed_at,
                message="scope reconciliation postdates the recorded outcome",
            )
            if not self.scope_outcomes or not self.final_quantities:
                raise ValueError(
                    "reviewed reconciliation requires line-level amounts and quantities"
                )
            scope_line_ids = [item.scope_line_id for item in self.scope_outcomes]
            if len(scope_line_ids) != len(set(scope_line_ids)):
                raise ValueError("scope outcome line IDs must be unique")
            if set(self.final_quantities) != set(scope_line_ids):
                raise ValueError(
                    "reviewed reconciliation quantities must cover every reconciled line"
                )
            if any(
                not math.isclose(
                    self.final_quantities[item.scope_line_id],
                    item.final_quantity,
                    rel_tol=1e-9,
                    abs_tol=1e-9,
                )
                for item in self.scope_outcomes
            ):
                raise ValueError(
                    "reviewed line quantities must match the reconciled quantity map"
                )
            if any(
                not item.accounting_ambiguity_resolved
                or item.mapping_confidence < MIN_COMPARABLE_BID_MAPPING_CONFIDENCE
                for item in self.scope_outcomes
            ):
                raise ValueError(
                    "reviewed reconciliation requires resolved, high-confidence line mappings"
                )
            if not math.isclose(
                sum(item.final_amount for item in self.scope_outcomes),
                float(reconciliation.comparable_final_paid_amount),
                rel_tol=1e-9,
                abs_tol=0.01,
            ):
                raise ValueError(
                    "reviewed line amounts must reconcile to the comparable paid amount"
                )
        comparable = self.scope_reconciliation.comparable_final_paid_amount
        if (
            comparable is not None
            and self.final_paid_amount is not None
            and comparable > self.final_paid_amount
        ):
            raise ValueError("comparable original-scope amount cannot exceed total paid")
        excluded = self.scope_reconciliation.excluded_change_order_ids
        if len(excluded) != len(set(excluded)):
            raise ValueError("excluded change-order IDs must be unique")
        change_ids = [item.change_order_id for item in self.approved_change_orders]
        if len(change_ids) != len(set(change_ids)):
            raise ValueError("change-order IDs must be unique")
        known_change_ids = set(change_ids)
        if not set(excluded).issubset(known_change_ids):
            raise ValueError("reconciliation references an unknown change-order ID")
        if self.scope_reconciliation.status == ScopeAlignmentStatus.reviewed_reconciled:
            required_exclusions = {
                item.change_order_id
                for item in self.approved_change_orders
                if item.approved
                and item.cause != VarianceCause.pricing_error
            }
            if set(excluded) != required_exclusions:
                raise ValueError(
                    "reviewed reconciliation must exclude every approved non-pricing "
                    "change order and retain pricing-only corrections"
                )
            excluded_amount = sum(
                item.amount
                for item in self.approved_change_orders
                if item.change_order_id in required_exclusions
            )
            if (
                self.final_paid_amount is None
                or comparable is None
                or not math.isclose(
                    self.final_paid_amount - excluded_amount,
                    comparable,
                    rel_tol=1e-9,
                    abs_tol=0.01,
                )
            ):
                raise ValueError(
                    "reviewed comparable amount must equal paid total minus excluded "
                    "non-pricing changes"
                )
        return self

    @property
    def approved_scope_growth(self) -> float:
        return sum(
            item.amount for item in self.approved_change_orders
            if item.approved and item.cause in {VarianceCause.scope_growth, VarianceCause.quantity_change}
        )

    @property
    def scope_aligned_final_amount(self) -> float | None:
        """Return final paid cost only when original-scope comparability is proven."""

        if (
            self.completion_status != CompletionStatus.completed
            or self.final_paid_amount is None
            or self.final_paid_amount <= 0
        ):
            return None
        if self.scope_reconciliation.status == ScopeAlignmentStatus.exact_original_scope:
            return self.final_paid_amount
        if self.scope_reconciliation.status == ScopeAlignmentStatus.reviewed_reconciled:
            return self.scope_reconciliation.comparable_final_paid_amount
        return None


def final_scope_reconciliation_matches(
    estimate: ProspectiveEstimateRecord,
    outcome: FinalOutcomeRecord,
) -> bool:
    """Prove every comparable paid dollar is allocated to frozen scope lines.

    For reviewed outcomes, ``scope_outcomes`` is the reconciled original-scope
    allocation, not an allocation of excluded added work. Its quantity and unit
    therefore remain on the frozen estimate basis even when the paid document
    also contains separately excluded scope or quantity changes.
    """

    if outcome.scope_reconciliation.status not in {
        ScopeAlignmentStatus.exact_original_scope,
        ScopeAlignmentStatus.reviewed_reconciled,
    }:
        return False
    comparable_amount = outcome.scope_aligned_final_amount
    if comparable_amount is None:
        return False
    expected = {
        line.line_id: (line.quantity, line.unit.strip().casefold())
        for line in estimate.scope_lines
    }
    outcomes_by_id = {item.scope_line_id: item for item in outcome.scope_outcomes}
    if len(outcomes_by_id) != len(outcome.scope_outcomes):
        return False
    return (
        math.isclose(
            sum(item.final_amount for item in outcome.scope_outcomes),
            comparable_amount,
            rel_tol=1e-9,
            abs_tol=0.01,
        )
        and set(outcome.final_quantities) == set(expected)
        and set(outcomes_by_id) == set(expected)
        and all(
            math.isclose(
                outcome.final_quantities[line_id],
                quantity_and_unit[0],
                rel_tol=1e-9,
                abs_tol=1e-9,
            )
            and math.isclose(
                outcomes_by_id[line_id].final_quantity,
                quantity_and_unit[0],
                rel_tol=1e-9,
                abs_tol=1e-9,
            )
            and outcomes_by_id[line_id].unit.strip().casefold()
            == quantity_and_unit[1]
            and outcomes_by_id[line_id].accounting_ambiguity_resolved
            and outcomes_by_id[line_id].mapping_confidence
            >= MIN_COMPARABLE_BID_MAPPING_CONFIDENCE
            for line_id, quantity_and_unit in expected.items()
        )
    )


class OperationalLearningStore:
    """Append-only JSON records with explicit links and no estimate rewriting."""

    _tables = {
        "estimate": "operational_estimates",
        "budget": "user_adjusted_budgets",
        "bid": "contractor_bids",
        "contract": "approved_contracts",
        "outcome": "final_outcomes",
    }

    def __init__(self, path: str | Path = DEFAULT_OPERATIONAL_STORE) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            existing_tables = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "operational_schema_migrations" in existing_tables:
                version = connection.execute(
                    "SELECT MAX(version) FROM operational_schema_migrations"
                ).fetchone()[0]
                if version != OPERATIONAL_SCHEMA_VERSION:
                    raise ValueError(
                        f"operational store schema {version!r} cannot be silently "
                        f"upgraded to v{OPERATIONAL_SCHEMA_VERSION}; use a new store "
                        "or an explicit reviewed migration"
                    )
                required = set(self._tables.values()) | {
                    "operational_schema_migrations"
                }
                missing = required - existing_tables
                if missing:
                    raise ValueError(
                        f"operational store is missing v{OPERATIONAL_SCHEMA_VERSION} "
                        f"tables: {sorted(missing)}"
                    )
                return
            if existing_tables:
                raise ValueError(
                    "nonempty operational store has no schema version; use a new "
                    "store or an explicit reviewed migration"
                )
            connection.executescript("""
            CREATE TABLE IF NOT EXISTS operational_schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS operational_estimates(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE(project_id, property_id));
            CREATE TABLE IF NOT EXISTS user_adjusted_budgets(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE(project_id, property_id));
            CREATE TABLE IF NOT EXISTS contractor_bids(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS approved_contracts(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE(project_id, property_id));
            CREATE TABLE IF NOT EXISTS final_outcomes(record_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, property_id TEXT NOT NULL, recorded_at TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE(project_id, property_id));
            """)
            connection.execute(
                "INSERT INTO operational_schema_migrations VALUES (?, ?)",
                (OPERATIONAL_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )

    def _estimate(self, operational_estimate_id: str) -> ProspectiveEstimateRecord:
        record = self.get("estimate", operational_estimate_id)
        return ProspectiveEstimateRecord.model_validate(record)

    def append_estimate(self, record: ProspectiveEstimateRecord) -> None:
        record = ProspectiveEstimateRecord.model_validate(record.model_dump())
        _require_not_before(
            record.recorded_at,
            record.estimate_timestamp,
            message="prospective estimate record predates its estimate",
        )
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

    def append_budget(self, record: UserAdjustedBudgetRecord) -> None:
        record = UserAdjustedBudgetRecord.model_validate(record.model_dump())
        estimate = self._estimate(record.operational_estimate_id)
        _require_not_before(
            record.adjusted_at,
            estimate.recorded_at,
            message="user-adjusted budget predates the frozen estimate",
        )
        _require_not_before(
            record.recorded_at,
            record.adjusted_at,
            message="user-adjusted budget is recorded before it was adjusted",
        )
        existing = [
            UserAdjustedBudgetRecord.model_validate(item)
            for item in self.list("budget")
        ]
        if any(
            item.operational_estimate_id == record.operational_estimate_id
            for item in existing
        ):
            raise ValueError(
                "a user-adjusted budget already exists for this operational estimate"
            )
        if any(
            item.get("operational_estimate_id") == record.operational_estimate_id
            for kind in ("bid", "contract", "outcome")
            for item in self.list(kind)
        ):
            raise ValueError("user-adjusted budget must be captured before later stages")
        self._insert(
            "budget",
            record.budget_id,
            estimate.property_id,
            estimate.project_id,
            record.recorded_at,
            record.model_dump(mode="json"),
        )

    def append_bid(self, record: ContractorBidRecord) -> None:
        record = ContractorBidRecord.model_validate(record.model_dump())
        estimate = self._estimate(record.operational_estimate_id)
        _require_not_before(
            record.received_at,
            estimate.recorded_at,
            message="contractor bid predates the frozen estimate",
        )
        _require_not_before(
            record.recorded_at,
            record.received_at,
            message="contractor bid is recorded before receipt",
        )
        linked_budgets = [
            UserAdjustedBudgetRecord.model_validate(item)
            for item in self.list("budget")
            if item.get("operational_estimate_id")
            == record.operational_estimate_id
        ]
        if linked_budgets:
            _require_not_before(
                record.received_at,
                linked_budgets[0].recorded_at,
                message="contractor bid predates the recorded user-adjusted budget",
            )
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
        if any(
            item.get("operational_estimate_id") == record.operational_estimate_id
            for kind in ("contract", "outcome")
            for item in self.list(kind)
        ):
            raise ValueError("contractor bids must be captured before contract or final")
        self._insert("bid", record.bid_id, estimate.property_id, estimate.project_id, record.recorded_at, record.model_dump(mode="json"))

    def append_contract(self, record: ApprovedContractRecord) -> None:
        record = ApprovedContractRecord.model_validate(record.model_dump())
        estimate = self._estimate(record.operational_estimate_id)
        _require_not_before(
            record.approved_at,
            estimate.recorded_at,
            message="approved contract predates the frozen estimate",
        )
        _require_not_before(
            record.recorded_at,
            record.approved_at,
            message="approved contract is recorded before approval",
        )
        existing = [
            ApprovedContractRecord.model_validate(item)
            for item in self.list("contract")
        ]
        if any(
            item.operational_estimate_id == record.operational_estimate_id
            for item in existing
        ):
            raise ValueError(
                "an approved contract already exists for this operational estimate"
            )
        if any(
            item.get("operational_estimate_id") == record.operational_estimate_id
            for item in self.list("outcome")
        ):
            raise ValueError("approved contract must be captured before final outcome")
        if record.accepted_bid_id is not None:
            try:
                bid = ContractorBidRecord.model_validate(
                    self.get("bid", record.accepted_bid_id)
                )
            except KeyError as exc:
                raise ValueError("accepted_bid_id does not exist") from exc
            if bid.operational_estimate_id != record.operational_estimate_id:
                raise ValueError(
                    "accepted bid belongs to a different operational estimate"
                )
            _require_not_before(
                record.approved_at,
                bid.recorded_at,
                message="approved contract predates its accepted bid",
            )
        linked_budgets = [
            UserAdjustedBudgetRecord.model_validate(item)
            for item in self.list("budget")
            if item.get("operational_estimate_id")
            == record.operational_estimate_id
        ]
        if linked_budgets:
            _require_not_before(
                record.approved_at,
                linked_budgets[0].recorded_at,
                message="approved contract predates the recorded user-adjusted budget",
            )
        self._insert(
            "contract",
            record.contract_id,
            estimate.property_id,
            estimate.project_id,
            record.recorded_at,
            record.model_dump(mode="json"),
        )

    def append_outcome(self, record: FinalOutcomeRecord) -> None:
        record = FinalOutcomeRecord.model_validate(record.model_dump())
        estimate = self._estimate(record.operational_estimate_id)
        if record.completed_at is not None:
            _require_not_before(
                record.completed_at,
                estimate.recorded_at,
                message="final outcome predates the frozen estimate",
            )
            _require_not_before(
                record.recorded_at,
                record.completed_at,
                message="final outcome is recorded before completion",
            )
        if record.completion_status == CompletionStatus.completed and (
            record.scope_reconciliation.status
            in {
                ScopeAlignmentStatus.exact_original_scope,
                ScopeAlignmentStatus.reviewed_reconciled,
            }
        ):
            if not final_scope_reconciliation_matches(estimate, record):
                raise ValueError(
                    "scope-aligned final requires a complete frozen-line reconciliation"
                )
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
            if record.completed_at is not None:
                _require_not_before(
                    record.completed_at,
                    bid.recorded_at,
                    message="final outcome predates its accepted bid",
                )
            _require_not_before(
                record.recorded_at,
                bid.recorded_at,
                message="final outcome is recorded before its accepted bid",
            )
        linked_contracts = [
            ApprovedContractRecord.model_validate(item)
            for item in self.list("contract")
            if item.get("operational_estimate_id")
            == record.operational_estimate_id
        ]
        if linked_contracts:
            contract = linked_contracts[0]
            contract_stage_time = max(
                contract.recorded_at,
                contract.reviewed_at or contract.approved_at,
            )
            if record.completed_at is not None:
                _require_not_before(
                    record.completed_at,
                    contract_stage_time,
                    message="final outcome predates the recorded approved contract",
                )
            _require_not_before(
                record.recorded_at,
                contract_stage_time,
                message="final outcome is recorded before the approved contract",
            )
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


def read_operational_store(
    path: str | Path,
) -> dict[str, list[dict[str, object]]]:
    """Read an existing v5 store without creating tables or migration rows."""

    store_path = Path(path)
    if not store_path.is_file():
        raise FileNotFoundError(store_path)
    uri = f"file:{store_path.resolve()}?mode=ro"
    required_tables = set(OperationalLearningStore._tables.values()) | {
        "operational_schema_migrations"
    }
    with sqlite3.connect(uri, uri=True) as connection:
        actual_tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = required_tables - actual_tables
        if missing:
            raise ValueError(
                f"operational store is missing v{OPERATIONAL_SCHEMA_VERSION} "
                f"tables: {sorted(missing)}"
            )
        version = connection.execute(
            "SELECT MAX(version) FROM operational_schema_migrations"
        ).fetchone()[0]
        if version != OPERATIONAL_SCHEMA_VERSION:
            raise ValueError(
                f"operational store schema {version!r} is not v{OPERATIONAL_SCHEMA_VERSION}"
            )
        result: dict[str, list[dict[str, object]]] = {}
        for kind, table in OperationalLearningStore._tables.items():
            rows = connection.execute(
                f"SELECT payload_json FROM {table} ORDER BY recorded_at"
            ).fetchall()
            result[kind] = [json.loads(row[0]) for row in rows]
    return result


class EvaluationObservation(BaseModel):
    versions: ProductContractVersions
    property_id: str
    project_id: str
    line_id: str | None = None
    category: str | None = None
    scope_id: str | None = None
    construction_subcategory: str | None = None
    finish_level: str | None = None
    evidence_level: str | None = None
    geography_level: str | None = None
    selected_geography: str | None = None
    geography_segment: str | None = None
    estimate_amount: float = Field(ge=0, allow_inf_nan=False)
    catalog_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    hierarchy_unconfirmed_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    hierarchy_confirmed_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    system_before_user_override_amount: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    override_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    override_delta_after_contingency_amount: float | None = Field(
        default=None, allow_inf_nan=False
    )
    user_adjusted_budget_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    bid_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    approved_contract_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    final_amount: float = Field(ge=0, allow_inf_nan=False)
    reported_final_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    low_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    high_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    approved_scope_growth: float = Field(default=0, ge=0, allow_inf_nan=False)
    scope_alignment_status: ScopeAlignmentStatus = (
        ScopeAlignmentStatus.exact_original_scope
    )

    @property
    def comparable_final(self) -> float:
        return max(0.0, self.final_amount - self.approved_scope_growth)


class PerformanceSummary(BaseModel):
    policy_version: str = PERFORMANCE_POLICY_VERSION
    count: int
    mean_absolute_error: float = Field(ge=0, allow_inf_nan=False)
    median_absolute_error: float = Field(ge=0, allow_inf_nan=False)
    weighted_absolute_percentage_error: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    mean_signed_bias_actual_minus_estimate: float = Field(allow_inf_nan=False)
    mean_signed_error: float = Field(allow_inf_nan=False)
    underestimation_rate: float = Field(ge=0, le=1, allow_inf_nan=False)
    p90_absolute_error: float = Field(ge=0, allow_inf_nan=False)
    p95_absolute_error: float = Field(ge=0, allow_inf_nan=False)
    low_high_coverage: float | None = Field(
        default=None, ge=0, le=1, allow_inf_nan=False
    )
    mean_range_width: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )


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
    range_rows = [
        row
        for row in observations
        if amount_field == "estimate_amount"
        and row.low_amount is not None
        and row.high_amount is not None
    ]
    return PerformanceSummary(
        count=len(pairs), mean_absolute_error=statistics.mean(absolute),
        median_absolute_error=statistics.median(absolute),
        weighted_absolute_percentage_error=sum(absolute) / denominator if denominator else None,
        mean_signed_bias_actual_minus_estimate=statistics.mean(
            actual - estimate for estimate, actual in pairs
        ),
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
        "realbooks_hierarchy_confirmed_construction": "hierarchy_confirmed_amount",
        "system_before_user_override": "system_before_user_override_amount",
        "contractor_bid": "bid_amount", "user_override": "override_amount",
        "user_adjusted_budget": "user_adjusted_budget_amount",
        "approved_contract": "approved_contract_amount",
    }
    return {label: summarize_performance(observations, amount_field=field) for label, field in fields.items() if any(getattr(row, field) is not None for row in observations)}


def standard_segmented_performance(
    rows: Iterable[EvaluationObservation],
) -> dict[str, dict[str, PerformanceSummary]]:
    """Return governed scope, category, finish, evidence, and geography cuts."""

    observations = list(rows)
    return {
        "by_scope": grouped_performance(observations, "scope_id"),
        "by_category": grouped_performance(observations, "category"),
        "by_finish_level": grouped_performance(observations, "finish_level"),
        "by_evidence_level": grouped_performance(observations, "evidence_level"),
        "by_geography": grouped_performance(observations, "geography_segment"),
    }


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
                update={
                    "final_amount": float(row.bid_amount),
                    "approved_scope_growth": 0,
                    "low_amount": None,
                    "high_amount": None,
                }
            )
            for row in bid_rows
        ]
        results["estimate_to_bid"] = summarize_performance(estimate_to_bid)
        results["bid_to_final"] = summarize_performance(
            bid_rows, amount_field="bid_amount"
        )
    return results


def _basket_segment(values: Iterable[str], *, label: str) -> str:
    unique = sorted(set(values))
    if len(unique) == 1:
        return unique[0]
    return f"{label}_basket:" + "|".join(unique)


def _bid_covers_original_scope(
    bid: ContractorBidRecord, estimate: ProspectiveEstimateRecord
) -> bool:
    """Require exact scope, quantity, unit, and installed-cost coverage.

    This intentionally rejects aggregated or incomplete bid lines. They remain
    useful evidence, but they cannot enter the project-level comparable-bid
    gate until a reviewer decomposes them against the frozen scope basket.
    """

    if (
        not bid.original_document_sha256
        or not bid.lines
        or len(bid.lines) != len(estimate.scope_lines)
    ):
        return False
    remaining = list(estimate.scope_lines)
    for bid_line in bid.lines:
        if (
            bid_line.mapping_status != BidMappingStatus.mapped
            or bid_line.normalized_scope_id is None
            or bid_line.amount <= 0
            or bid_line.quantity is None
            or bid_line.unit is None
            or bid_line.labor_material_inclusion
            != BidCostCoverage.labor_and_material
            or bid_line.mapping_confidence
            < MIN_COMPARABLE_BID_MAPPING_CONFIDENCE
            or bool(bid_line.exclusions)
        ):
            return False
        match_index = next(
            (
                index
                for index, scope_line in enumerate(remaining)
                if scope_line.scope_id == bid_line.normalized_scope_id
                and scope_line.unit.strip().casefold()
                == bid_line.unit.strip().casefold()
                and math.isclose(
                    scope_line.quantity,
                    bid_line.quantity,
                    rel_tol=1e-9,
                    abs_tol=1e-9,
                )
            ),
            None,
        )
        if match_index is None:
            return False
        remaining.pop(match_index)
    return not remaining


def _primary_stage_exclusion_reason(
    estimate: ProspectiveEstimateRecord,
    outcome: FinalOutcomeRecord,
    *,
    budget: UserAdjustedBudgetRecord | None,
    bid: ContractorBidRecord | None,
    contract: ApprovedContractRecord | None,
) -> str | None:
    """Return the first reason a row cannot enter primary prospective metrics."""

    if budget is None:
        return "missing_user_adjusted_budget"
    if budget.operational_estimate_id != estimate.operational_estimate_id:
        return "budget_estimate_lineage_mismatch"
    if not budget.based_on_original_scope:
        return "budget_not_original_scope"
    if outcome.accepted_bid_id is None:
        return "missing_accepted_bid"
    if bid is None:
        return "accepted_bid_not_found"
    if bid.operational_estimate_id != estimate.operational_estimate_id:
        return "bid_estimate_lineage_mismatch"
    if bid.bid_id != outcome.accepted_bid_id:
        return "accepted_bid_lineage_mismatch"
    if not _bid_covers_original_scope(bid, estimate):
        return "accepted_bid_not_comparable"
    if contract is None:
        return "missing_approved_contract"
    if contract.operational_estimate_id != estimate.operational_estimate_id:
        return "contract_estimate_lineage_mismatch"
    if contract.accepted_bid_id != bid.bid_id:
        return "contract_bid_lineage_mismatch"
    if contract.comparable_contract_amount is None:
        return "contract_scope_not_reconciled"
    if not final_scope_reconciliation_matches(estimate, outcome):
        return "scope_line_reconciliation_incomplete"
    return None


def _primary_precompletion_stage_time(
    estimate: ProspectiveEstimateRecord,
    budget: UserAdjustedBudgetRecord,
    bid: ContractorBidRecord,
    contract: ApprovedContractRecord,
) -> datetime:
    """Validate causal stage order and return the last pre-completion time."""

    _require_not_before(
        budget.adjusted_at,
        estimate.recorded_at,
        message="user-adjusted budget predates the frozen estimate",
    )
    _require_not_before(
        budget.recorded_at,
        budget.adjusted_at,
        message="user-adjusted budget is recorded before it was adjusted",
    )
    _require_not_before(
        bid.received_at,
        budget.recorded_at,
        message="contractor bid predates the recorded user-adjusted budget",
    )
    _require_not_before(
        bid.recorded_at,
        bid.received_at,
        message="contractor bid is recorded before receipt",
    )
    _require_not_before(
        contract.approved_at,
        bid.recorded_at,
        message="approved contract breaks the prospective capture sequence",
    )
    _require_not_before(
        contract.recorded_at,
        contract.reviewed_at or contract.approved_at,
        message="approved contract was recorded before its final governed stage",
    )
    return max(
        contract.approved_at,
        contract.recorded_at,
        contract.reviewed_at or contract.approved_at,
    )


def build_evaluation_observation(
    estimate: ProspectiveEstimateRecord,
    outcome: FinalOutcomeRecord,
    *,
    budget: UserAdjustedBudgetRecord | None = None,
    bid: ContractorBidRecord | None = None,
    contract: ApprovedContractRecord | None = None,
) -> EvaluationObservation | None:
    """Join immutable intake stages into one original-scope evaluation row.

    ``None`` means the record is not yet a complete primary pilot chain:
    prospective estimate, original-scope budget, accepted comparable bid,
    scope-aligned contract, and reconciled final. Linkage inconsistencies raise
    because silently joining records from different projects would corrupt the
    pilot.
    """

    estimate = ProspectiveEstimateRecord.model_validate(estimate.model_dump())
    outcome = FinalOutcomeRecord.model_validate(outcome.model_dump())
    budget = (
        UserAdjustedBudgetRecord.model_validate(budget.model_dump())
        if budget is not None
        else None
    )
    bid = (
        ContractorBidRecord.model_validate(bid.model_dump())
        if bid is not None
        else None
    )
    contract = (
        ApprovedContractRecord.model_validate(contract.model_dump())
        if contract is not None
        else None
    )
    linked_records = [item for item in (budget, bid, contract) if item is not None]
    if any(
        item.operational_estimate_id != estimate.operational_estimate_id
        for item in linked_records
    ):
        raise ValueError("all intake stages must link to the same estimate")
    if outcome.operational_estimate_id != estimate.operational_estimate_id:
        raise ValueError("final outcome belongs to a different estimate")
    if (
        bid is not None
        and outcome.accepted_bid_id is not None
        and bid.bid_id != outcome.accepted_bid_id
    ):
        raise ValueError("provided bid is not the accepted outcome bid")
    if (
        contract is not None
        and contract.accepted_bid_id is not None
        and bid is not None
        and contract.accepted_bid_id != bid.bid_id
    ):
        raise ValueError("contract and bid lineage do not match")
    if (
        estimate.record_origin != RecordOrigin.prospective_live
        or not estimate.eligible_for_prospective_gates
    ):
        return None
    if (
        _primary_stage_exclusion_reason(
            estimate,
            outcome,
            budget=budget,
            bid=bid,
            contract=contract,
        )
        is not None
    ):
        return None
    if budget is None or bid is None or contract is None:
        return None
    contract_stage_time = _primary_precompletion_stage_time(
        estimate, budget, bid, contract
    )
    if outcome.completed_at is not None:
        _require_not_before(
            outcome.completed_at,
            contract_stage_time,
            message="final outcome breaks the prospective capture sequence",
        )
    reconciliation = outcome.scope_reconciliation
    if reconciliation.reviewed_at is not None:
        if outcome.completed_at is None:
            raise ValueError("scope review requires a completed outcome")
        _require_not_before(
            reconciliation.reviewed_at,
            outcome.completed_at,
            message="scope reconciliation predates project completion",
        )
        _require_not_before(
            outcome.recorded_at,
            reconciliation.reviewed_at,
            message="scope reconciliation postdates the recorded outcome",
        )
    comparable_final = outcome.scope_aligned_final_amount
    if comparable_final is None or not final_scope_reconciliation_matches(
        estimate, outcome
    ):
        return None

    snapshot = estimate.original_estimate_snapshot
    frozen_estimate = PropertyEstimate.model_validate(snapshot)
    try:
        estimate_amount = float(snapshot["final_planning_allowance"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "frozen estimate snapshot lacks final_planning_allowance"
        ) from exc

    low_value = snapshot.get("planning_low")
    high_value = snapshot.get("planning_high")
    geography = snapshot.get("geographic_adjustment")
    geography_payload = geography if isinstance(geography, dict) else {}
    geography_level = str(geography_payload.get("geography_level") or "missing")
    selected_geography = str(
        geography_payload.get("selected_geography") or "missing"
    )
    evidence_levels = sorted({line.evidence_level for line in estimate.scope_lines})
    evidence_level = (
        evidence_levels[0] if len(evidence_levels) == 1 else "mixed"
    )
    mapped_bid_amount = bid.total
    scope_segment = _basket_segment(
        (line.scope_id for line in estimate.scope_lines), label="scope"
    )
    category_segment = _basket_segment(
        (line.category for line in estimate.scope_lines), label="category"
    )
    system_before_override = sum(
        (
            line.manual_override.original_resolved_amount
            if line.manual_override is not None
            else line.effective_scope_allowance
        )
        * (1 + line.contingency_rate)
        for line in frozen_estimate.scope_lines
    )
    has_manual_override = any(
        line.manual_override is not None for line in frozen_estimate.scope_lines
    )

    return EvaluationObservation(
        versions=estimate.versions,
        property_id=estimate.property_id,
        project_id=estimate.project_id,
        scope_id=scope_segment,
        category=category_segment,
        finish_level=str(snapshot.get("finish_level") or "missing"),
        evidence_level=evidence_level,
        geography_level=geography_level,
        selected_geography=selected_geography,
        geography_segment=f"{geography_level}:{selected_geography}",
        estimate_amount=estimate_amount,
        system_before_user_override_amount=system_before_override,
        override_amount=estimate_amount if has_manual_override else None,
        override_delta_after_contingency_amount=(
            estimate_amount - system_before_override if has_manual_override else None
        ),
        user_adjusted_budget_amount=(
            budget.user_adjusted_budget_amount
            if budget.based_on_original_scope
            else None
        ),
        bid_amount=mapped_bid_amount,
        approved_contract_amount=(
            contract.comparable_contract_amount
            if (
                contract.scope_alignment_status
                == ScopeAlignmentStatus.reviewed_reconciled
                or (
                    contract.scope_alignment_status
                    == ScopeAlignmentStatus.exact_original_scope
                    and bid is not None
                    and contract.accepted_bid_id == bid.bid_id
                    and _bid_covers_original_scope(bid, estimate)
                )
            )
            else None
        ),
        final_amount=comparable_final,
        reported_final_amount=outcome.final_paid_amount,
        low_amount=float(low_value) if low_value is not None else None,
        high_amount=float(high_value) if high_value is not None else None,
        scope_alignment_status=outcome.scope_reconciliation.status,
    )


def _unique_by_estimate(
    rows: Iterable[UserAdjustedBudgetRecord | ApprovedContractRecord],
) -> dict[str, UserAdjustedBudgetRecord | ApprovedContractRecord]:
    result: dict[str, UserAdjustedBudgetRecord | ApprovedContractRecord] = {}
    for row in rows:
        if row.operational_estimate_id in result:
            raise ValueError(
                f"duplicate {type(row).__name__} for operational estimate "
                f"{row.operational_estimate_id}"
            )
        result[row.operational_estimate_id] = row
    return result


def prospective_property_scorecard(
    estimates: Iterable[ProspectiveEstimateRecord],
    outcomes: Iterable[FinalOutcomeRecord],
    *,
    budgets: Iterable[UserAdjustedBudgetRecord] = (),
    bids: Iterable[ContractorBidRecord] = (),
    contracts: Iterable[ApprovedContractRecord] = (),
) -> dict[str, object]:
    """Build a version-separated scorecard from scope-aligned live outcomes only."""

    estimates_by_id: dict[str, ProspectiveEstimateRecord] = {}
    property_project_pairs: set[tuple[str, str]] = set()
    property_estimate_ids: set[str] = set()
    for raw_item in estimates:
        item = ProspectiveEstimateRecord.model_validate(raw_item.model_dump())
        if item.operational_estimate_id in estimates_by_id:
            raise ValueError(
                f"duplicate operational estimate ID: {item.operational_estimate_id}"
            )
        pair = (item.property_id, item.project_id)
        if pair in property_project_pairs:
            raise ValueError(f"duplicate prospective property/project pair: {pair}")
        if item.property_estimate_id in property_estimate_ids:
            raise ValueError(
                f"duplicate property estimate ID: {item.property_estimate_id}"
            )
        estimates_by_id[item.operational_estimate_id] = item
        property_project_pairs.add(pair)
        property_estimate_ids.add(item.property_estimate_id)
    budgets_by_estimate = _unique_by_estimate(
        UserAdjustedBudgetRecord.model_validate(item.model_dump()) for item in budgets
    )
    contracts_by_estimate = _unique_by_estimate(
        ApprovedContractRecord.model_validate(item.model_dump()) for item in contracts
    )
    bids_by_id: dict[str, ContractorBidRecord] = {}
    for raw_item in bids:
        item = ContractorBidRecord.model_validate(raw_item.model_dump())
        if item.bid_id in bids_by_id:
            raise ValueError(f"duplicate contractor bid ID: {item.bid_id}")
        bids_by_id[item.bid_id] = item
    observations: list[EvaluationObservation] = []
    exclusions: dict[str, int] = defaultdict(int)
    seen_outcome_ids: set[str] = set()
    seen_completed_estimate_ids: set[str] = set()

    for raw_outcome in outcomes:
        outcome = FinalOutcomeRecord.model_validate(raw_outcome.model_dump())
        estimate = estimates_by_id.get(outcome.operational_estimate_id)
        if estimate is None:
            exclusions["missing_estimate"] += 1
            continue
        if outcome.outcome_id in seen_outcome_ids:
            exclusions["duplicate_outcome_id"] += 1
            continue
        if outcome.operational_estimate_id in seen_completed_estimate_ids:
            exclusions["duplicate_completed_estimate"] += 1
            continue
        seen_outcome_ids.add(outcome.outcome_id)
        if outcome.completion_status != CompletionStatus.completed:
            exclusions[f"completion_status:{outcome.completion_status.value}"] += 1
            continue
        if (
            estimate.record_origin != RecordOrigin.prospective_live
            or not estimate.eligible_for_prospective_gates
        ):
            exclusions["ineligible_estimate_origin"] += 1
            continue
        if outcome.scope_aligned_final_amount is None:
            exclusions[
                f"scope_alignment:{outcome.scope_reconciliation.status.value}"
            ] += 1
            continue
        accepted_bid = (
            bids_by_id.get(outcome.accepted_bid_id)
            if outcome.accepted_bid_id is not None
            else None
        )
        budget = budgets_by_estimate.get(estimate.operational_estimate_id)
        contract = contracts_by_estimate.get(estimate.operational_estimate_id)
        stage_exclusion = _primary_stage_exclusion_reason(
            estimate,
            outcome,
            budget=budget,
            bid=accepted_bid,
            contract=contract,
        )
        if stage_exclusion is not None:
            exclusions[stage_exclusion] += 1
            continue
        try:
            observation = build_evaluation_observation(
                estimate,
                outcome,
                budget=budget,
                bid=accepted_bid,
                contract=contract,
            )
        except ValueError:
            exclusions["invalid_stage_chronology"] += 1
            continue
        if observation is None:
            exclusions["ineligible_estimate_origin"] += 1
        else:
            observations.append(observation)
            seen_completed_estimate_ids.add(outcome.operational_estimate_id)

    if not observations:
        return {
            "status": NO_SCOPE_ALIGNED_OUTCOMES,
            "eligible_scope_aligned_outcomes": 0,
            "excluded_outcomes": sum(exclusions.values()),
            "exclusions": dict(sorted(exclusions.items())),
            "version_scorecards": [],
        }

    by_version: dict[str, list[EvaluationObservation]] = defaultdict(list)
    for observation in observations:
        key = json.dumps(
            observation.versions.model_dump(mode="json"), sort_keys=True
        )
        by_version[key].append(observation)

    version_scorecards: list[dict[str, object]] = []
    for key in sorted(by_version):
        rows = by_version[key]
        segments = standard_segmented_performance(rows)
        version_scorecards.append(
            {
                "versions": rows[0].versions.model_dump(mode="json"),
                "overall_metrics": summarize_performance(rows).model_dump(
                    mode="json"
                ),
                "stage_comparisons": {
                    name: result.model_dump(mode="json")
                    for name, result in benchmark_summaries(rows).items()
                },
                "transition_metrics": {
                    name: result.model_dump(mode="json")
                    for name, result in transition_summaries(rows).items()
                },
                **{
                    label: {
                        name: result.model_dump(mode="json")
                        for name, result in values.items()
                    }
                    for label, values in segments.items()
                },
            }
        )
    return {
        "status": SCOPE_ALIGNED_RESULTS_AVAILABLE,
        "eligible_scope_aligned_outcomes": len(observations),
        "excluded_outcomes": sum(exclusions.values()),
        "exclusions": dict(sorted(exclusions.items())),
        "version_scorecards": version_scorecards,
    }


class GateStatus(BaseModel):
    policy_version: str = GATE_POLICY_VERSION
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
    *,
    budgets: Iterable[UserAdjustedBudgetRecord] = (),
    contracts: Iterable[ApprovedContractRecord] = (),
) -> EligibleGateCounts:
    """Count only complete, causal, independently linked prospective evidence."""

    eligible: dict[str, ProspectiveEstimateRecord] = {}
    stable_pairs: set[tuple[str, str]] = set()
    property_estimate_ids: set[str] = set()
    for raw_item in estimates:
        try:
            item = ProspectiveEstimateRecord.model_validate(raw_item.model_dump())
        except ValueError:
            continue
        pair = (item.property_id, item.project_id)
        if (
            item.record_origin != RecordOrigin.prospective_live
            or not item.eligible_for_prospective_gates
            or not item.scope_lines
            or item.operational_estimate_id in eligible
            or pair in stable_pairs
            or item.property_estimate_id in property_estimate_ids
        ):
            continue
        eligible[item.operational_estimate_id] = item
        stable_pairs.add(pair)
        property_estimate_ids.add(item.property_estimate_id)
    unique_pairs = {(item.property_id, item.project_id) for item in eligible.values()}
    budgets_by_estimate: dict[str, UserAdjustedBudgetRecord] = {}
    duplicate_budget_estimates: set[str] = set()
    for raw_budget in budgets:
        try:
            budget = UserAdjustedBudgetRecord.model_validate(raw_budget.model_dump())
        except ValueError:
            continue
        estimate_id = budget.operational_estimate_id
        if estimate_id in budgets_by_estimate:
            duplicate_budget_estimates.add(estimate_id)
        else:
            budgets_by_estimate[estimate_id] = budget
    for estimate_id in duplicate_budget_estimates:
        budgets_by_estimate.pop(estimate_id, None)

    bids_by_id: dict[str, ContractorBidRecord] = {}
    duplicate_bid_ids: set[str] = set()
    for raw_bid in bids:
        try:
            bid = ContractorBidRecord.model_validate(raw_bid.model_dump())
        except ValueError:
            continue
        if bid.bid_id in bids_by_id:
            duplicate_bid_ids.add(bid.bid_id)
        else:
            bids_by_id[bid.bid_id] = bid
    for bid_id in duplicate_bid_ids:
        bids_by_id.pop(bid_id, None)

    contracts_by_estimate: dict[str, ApprovedContractRecord] = {}
    duplicate_contract_estimates: set[str] = set()
    for raw_contract in contracts:
        try:
            contract = ApprovedContractRecord.model_validate(
                raw_contract.model_dump()
            )
        except ValueError:
            continue
        estimate_id = contract.operational_estimate_id
        if estimate_id in contracts_by_estimate:
            duplicate_contract_estimates.add(estimate_id)
        else:
            contracts_by_estimate[estimate_id] = contract
    for estimate_id in duplicate_contract_estimates:
        contracts_by_estimate.pop(estimate_id, None)

    comparable_projects: set[tuple[str, str]] = set()
    for estimate_id, contract in contracts_by_estimate.items():
        estimate = eligible.get(estimate_id)
        budget = budgets_by_estimate.get(estimate_id)
        bid = (
            bids_by_id.get(contract.accepted_bid_id)
            if contract.accepted_bid_id is not None
            else None
        )
        if (
            estimate is None
            or budget is None
            or not budget.based_on_original_scope
            or bid is None
            or bid.operational_estimate_id != estimate_id
            or contract.comparable_contract_amount is None
            or not _bid_covers_original_scope(bid, estimate)
        ):
            continue
        try:
            _primary_precompletion_stage_time(
                estimate, budget, bid, contract
            )
        except ValueError:
            continue
        comparable_projects.add((estimate.property_id, estimate.project_id))

    completed_properties: set[str] = set()
    completed_estimate_ids: set[str] = set()
    for raw_outcome in outcomes:
        try:
            outcome = FinalOutcomeRecord.model_validate(raw_outcome.model_dump())
        except ValueError:
            continue
        estimate = eligible.get(outcome.operational_estimate_id)
        if estimate is None:
            continue
        budget = budgets_by_estimate.get(estimate.operational_estimate_id)
        bid = (
            bids_by_id.get(outcome.accepted_bid_id)
            if outcome.accepted_bid_id is not None
            else None
        )
        contract = contracts_by_estimate.get(estimate.operational_estimate_id)
        try:
            observation = build_evaluation_observation(
                estimate,
                outcome,
                budget=budget,
                bid=bid,
                contract=contract,
            )
        except ValueError:
            continue
        if observation is not None:
            completed_properties.add(estimate.property_id)
            completed_estimate_ids.add(estimate.operational_estimate_id)
    markets = {
        str(item.original_estimate_snapshot.get("state", "")).strip()
        for estimate_id, item in eligible.items()
        if estimate_id in completed_estimate_ids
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

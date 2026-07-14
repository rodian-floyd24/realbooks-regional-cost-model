"""Pydantic schemas for the synthetic scenario-prior lane (ADR 0010).

Epistemic invariants are enforced at the type level, not by convention:

* ``synthetic`` is a ``Literal[True]`` — a row cannot be constructed unlabeled.
* ``observed_transaction`` is ``Literal[False]`` — synthetic rows can never
  claim to be observations.
* ``eligible_as_training_observation`` is ``Literal[False]`` — synthetic rows
  are scenario priors, never training truth; inclusion in a training arm is an
  experiment-time decision (see scripts/evaluate_synthetic_training_arms.py),
  never a property of the row.
* ``model_role`` is ``Literal["synthetic_scenario_prior"]``.
* No receipt-evidence fields exist on these schemas at all, so a synthetic row
  cannot carry fake receipt provenance.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

VerificationStatus = Literal["pending", "approved", "rejected"]


class _SyntheticBase(BaseModel):
    # extra="forbid": receipt-evidence fields (receipt_evidence_status,
    # report_id, ...) are not merely absent — attaching one raises, so a
    # synthetic row can never silently carry fake evidence labels.
    model_config = ConfigDict(extra="forbid")

    synthetic: Literal[True] = True
    synthetic_generator_version: str
    synthetic_generation_method: Literal["parametric_rule_constrained"] = (
        "parametric_rule_constrained"
    )
    source_prior_ids: str = Field(
        description="Semicolon-separated project slugs from the national priors "
        "that produced this row's central cost"
    )
    observed_transaction: Literal[False] = False
    eligible_as_training_observation: Literal[False] = False
    model_role: Literal["synthetic_scenario_prior"] = "synthetic_scenario_prior"
    verification_status: VerificationStatus = "pending"
    synthetic_seed: int


class SyntheticTransactionRecord(_SyntheticBase):
    """One synthetic rehab transaction (mirrors outputs/canonical_expenses/transactions.csv grain)."""

    canonical_transaction_id: str = Field(pattern=r"^SYNTXN-\d{6}$")
    amount: float = Field(gt=0)
    service_category: str
    state: str = Field(pattern=r"^[A-Z]{2}$")
    zip_code: str = Field(pattern=r"^\d{5}$")
    metro_area: str
    transaction_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source_type: Literal["synthetic"] = "synthetic"
    finish_tier: Literal["budget", "standard", "premium"]
    property_complexity: Literal["simple", "typical", "complex"]
    generation_tier: Literal[
        "gap_fill_florida",
        "national_scenario_coverage",
        # v3 Florida vintage (florida_generator.py): metro-level scenarios
        # with external OEWS/PPI/scope-mix factors.
        "florida_metro_scenario",
    ]
    basis_prior_cost: float = Field(gt=0)
    state_multiplier: float = Field(gt=0)

    @field_validator("amount")
    @classmethod
    def _amount_is_cents(cls, v: float) -> float:
        if round(v, 2) != v:
            raise ValueError("amount must be rounded to cents")
        return v


class SyntheticReceiptLineRecord(_SyntheticBase):
    """One synthetic cost line belonging to a synthetic transaction.

    Named 'receipt line' only to mirror the real table's grain; carries no
    receipt evidence and never can (no report_id / source_file / verified
    fields exist on this schema).
    """

    receipt_line_id: str = Field(pattern=r"^SYNLINE-\d{6}-\d$")
    canonical_transaction_id: str = Field(pattern=r"^SYNTXN-\d{6}$")
    line_kind: Literal["materials", "labor", "permit_fee"]
    amount: float = Field(gt=0)
    service_category: str

    @field_validator("amount")
    @classmethod
    def _amount_is_cents(cls, v: float) -> float:
        if round(v, 2) != v:
            raise ValueError("amount must be rounded to cents")
        return v


def validate_reconciliation(
    transactions: list[SyntheticTransactionRecord],
    lines: list[SyntheticReceiptLineRecord],
) -> None:
    """Hard constraint: every transaction's lines sum exactly to its amount."""
    by_txn: dict[str, float] = {}
    for line in lines:
        by_txn[line.canonical_transaction_id] = round(
            by_txn.get(line.canonical_transaction_id, 0.0) + line.amount, 2
        )
    for txn in transactions:
        total = by_txn.get(txn.canonical_transaction_id)
        if total is None:
            raise ValueError(f"{txn.canonical_transaction_id}: no lines")
        if total != txn.amount:
            raise ValueError(
                f"{txn.canonical_transaction_id}: lines sum {total} != amount {txn.amount}"
            )

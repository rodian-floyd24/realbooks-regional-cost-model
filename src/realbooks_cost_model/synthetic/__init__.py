"""Synthetic scenario-prior lane (ADR 0010): labeled, constrained, auditable.

Synthetic rows are scenario priors for coverage and cold-start testing —
never production ground truth, never evaluation data.
"""
from realbooks_cost_model.synthetic.schemas import (
    SyntheticReceiptLineRecord,
    SyntheticTransactionRecord,
    validate_reconciliation,
)

__all__ = [
    "SyntheticReceiptLineRecord",
    "SyntheticTransactionRecord",
    "validate_reconciliation",
]

"""Backward-compatible re-export shim.

The transaction schemas moved to ``realbooks_cost_model.data.transaction_schema``
to remove the ``schema`` / ``schemas`` naming collision (transaction schemas vs
reference/benchmark schemas). Import from ``transaction_schema`` in new code;
this module re-exports the same classes so existing imports keep working.
"""

from realbooks_cost_model.data.transaction_schema import (
    CanonicalTransaction,
    RehabTransaction,
)

__all__ = ["CanonicalTransaction", "RehabTransaction"]

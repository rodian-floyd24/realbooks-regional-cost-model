"""Backward-compatible re-export shim.

The reference/benchmark schemas moved to
``realbooks_cost_model.data.reference_schemas`` to remove the ``schema`` /
``schemas`` naming collision (transaction schemas vs reference/benchmark
schemas). Import from ``reference_schemas`` in new code; this module re-exports
the same classes so existing imports keep working.
"""

from realbooks_cost_model.data.reference_schemas import (
    ExternalBenchmarkCostRecord,
    RehabCostObservation,
    ZipCodeRecord,
)

__all__ = [
    "ExternalBenchmarkCostRecord",
    "RehabCostObservation",
    "ZipCodeRecord",
]

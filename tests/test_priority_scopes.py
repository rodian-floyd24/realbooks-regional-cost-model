from __future__ import annotations

import pandas as pd

from realbooks_cost_model.pricing.priority_scopes import (
    build_priority_registry,
    build_scope_expansion_queue,
)


def test_priority_selection_is_deterministic_and_expansion_never_auto_promotes() -> None:
    catalog = pd.DataFrame(
        [
            {"scope_id": "scope__a", "scope_name": "A", "category": "A", "unit": "sqft", "work_action": "installation", "static_unit_cost": 10, "basis_quantity": 100, "active": True},
            {"scope_id": "scope__b", "scope_name": "B", "category": "B", "unit": "job", "work_action": "replacement", "static_unit_cost": 100, "basis_quantity": 1, "active": True},
        ]
    )
    evidence = pd.DataFrame(
        [{"scope_id": "scope__a", "source_system": "prior", "compatibility_partition": "scope_job_cost"}]
    )
    benchmarks = pd.DataFrame([{"scope_id": "scope__a"}])
    mapping = pd.DataFrame(columns=["target_scope_id", "mapping_status", "reviewed_by"])
    first = build_priority_registry(catalog, evidence, benchmarks, mapping, priority_count=1)
    second = build_priority_registry(catalog, evidence, benchmarks, mapping, priority_count=1)
    pd.testing.assert_frame_equal(first, second)
    assert first.iloc[0]["scope_id"] == "scope__a"
    assert first.iloc[0]["historical_frequency_status"] == "unavailable_no_genuine_outcome_grain"
    queue = build_scope_expansion_queue(first)
    assert queue.iloc[0]["status"] == "NOT_READY"
    assert bool(queue.iloc[0]["automatic_priority_promotion"]) is False


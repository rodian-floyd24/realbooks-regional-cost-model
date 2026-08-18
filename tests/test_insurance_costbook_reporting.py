from __future__ import annotations

from decimal import Decimal

import pandas as pd
import pytest

from realbooks_cost_model.reporting.insurance_costbook import (
    AUTHORIZED_COSTBOOK_AUTHORITY,
    AUTHORIZED_REPORTING_ROLE,
    ReportingRequest,
    ReportingSafetyError,
    calculate_reporting_value,
    serialize_reporting_result,
)


def _table(**updates: object) -> pd.DataFrame:
    row: dict[str, object] = {
        "source_record_id": "insurance-row-2",
        "source_file_sha256": "6" * 64,
        "source_sheet": "Costbook Export",
        "source_excel_row": 2,
        "source_role": "authoritative_costbook_training_truth",
        "reporting_source_role": AUTHORIZED_REPORTING_ROLE,
        "authority": AUTHORIZED_COSTBOOK_AUTHORITY,
        "effective_period": "2026-Q2",
        "costbook_version": "insurance-2026-q2.v1",
        "reporting_eligible": True,
        "category_raw": "Window",
        "description_raw": " replace",
        "scope_id": "windows__replacement",
        "work_action": "replacement",
        "adjustment_semantic": "none",
        "normalized_unit": "each",
        "material_cost_per_unit": "1.00",
        "labor_cost_per_unit": "2.00",
        "equipment_cost_per_unit": "",
        "lump_sum_cost": "2.99",
        "currency": "USD",
        "geography_precision": "unknown",
    }
    row.update(updates)
    return pd.DataFrame([row])


def _request(**updates: object) -> ReportingRequest:
    values: dict[str, object] = {
        "source_record_id": "insurance-row-2",
        "quantity": Decimal("3"),
        "report_period": "2026-Q2",
        "costbook_version": "insurance-2026-q2.v1",
        "expected_unit": "each",
        "expected_scope_id": "windows__replacement",
    }
    values.update(updates)
    return ReportingRequest(**values)  # type: ignore[arg-type]


def test_decimal_components_reconcile_exactly_with_source_adjustment() -> None:
    result = calculate_reporting_value(_table(), _request())
    assert result.reported_amount == Decimal("8.97")
    assert sum((item.extended_amount for item in result.components), Decimal("0")) == (
        result.reported_amount
    )
    adjustment = [
        item
        for item in result.components
        if item.component == "source_component_reconciliation_adjustment"
    ]
    assert len(adjustment) == 1
    assert adjustment[0].extended_amount == Decimal("-0.03")


def test_lump_sum_soft_cost_has_explicit_component_semantic() -> None:
    frame = _table(
        material_cost_per_unit="",
        labor_cost_per_unit="",
        equipment_cost_per_unit="",
        lump_sum_cost="125.555",
    )
    result = calculate_reporting_value(frame, _request(quantity=Decimal("2")))
    assert result.reported_amount == Decimal("251.11")
    assert result.components[0].component == "lump_sum_soft_cost"
    assert result.components[0].extended_amount == Decimal("251.11")


def test_period_version_eligibility_role_and_geography_fail_closed() -> None:
    with pytest.raises(ReportingSafetyError, match="period"):
        calculate_reporting_value(_table(), _request(report_period="2026-Q3"))
    with pytest.raises(ReportingSafetyError, match="version"):
        calculate_reporting_value(
            _table(), _request(costbook_version="insurance-2026-q2.v2")
        )
    with pytest.raises(ReportingSafetyError, match="not reporting eligible"):
        calculate_reporting_value(_table(reporting_eligible=False), _request())
    with pytest.raises(ReportingSafetyError, match="source role"):
        calculate_reporting_value(_table(source_role="final_paid"), _request())
    with pytest.raises(ReportingSafetyError, match="invented geography"):
        calculate_reporting_value(_table(geography_precision="state"), _request())


def test_synthetic_fallback_and_geographic_multiplier_are_forbidden() -> None:
    with pytest.raises(ReportingSafetyError, match="synthetic"):
        calculate_reporting_value(
            _table(source_role="synthetic_scenario_prior"), _request()
        )
    with pytest.raises(ReportingSafetyError, match="geographic multipliers"):
        _request(geographic_multiplier=Decimal("1.00"))


def test_serialization_and_lineage_are_deterministic() -> None:
    first = calculate_reporting_value(_table(), _request())
    second = calculate_reporting_value(_table(), _request())
    assert first.lineage == second.lineage
    assert serialize_reporting_result(first) == serialize_reporting_result(second)
    assert first.lineage["source_excel_row"] == 2
    assert first.lineage["costbook_version"] == "insurance-2026-q2.v1"
    assert "not legal or tax advice" in first.methodology_notice


def test_unit_and_scope_conflicts_are_rejected() -> None:
    with pytest.raises(ReportingSafetyError, match="unit conflicts"):
        calculate_reporting_value(_table(), _request(expected_unit="sqft"))
    with pytest.raises(ReportingSafetyError, match="scope conflicts"):
        calculate_reporting_value(
            _table(), _request(expected_scope_id="roofing__replacement")
        )

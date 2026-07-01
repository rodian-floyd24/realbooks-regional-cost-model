from realbooks_cost_model.external.florida_multi_metro.fhfa_hpi import normalize_hpi_row
from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole


def test_normalize_hpi_row_creates_demand_pressure_index() -> None:
    record = normalize_hpi_row(
        {
            "period": "2025Q2",
            "geographic_grain": "metro",
            "geographic_value": "Orlando-Kissimmee-Sanford, FL",
            "hpi_value": "422.5",
        },
        base_hpi=325,
    )

    assert record.source_id == "fhfa_hpi"
    assert record.cost_role == FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX
    assert record.relative_demand_pressure_index == 1.3

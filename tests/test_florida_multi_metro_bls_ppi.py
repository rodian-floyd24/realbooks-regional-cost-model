from realbooks_cost_model.external.florida_multi_metro.bls_ppi import normalize_ppi_row
from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole


def test_normalize_ppi_row_creates_material_time_index() -> None:
    record = normalize_ppi_row(
        {
            "period": "2025-06",
            "series_id": "PCU44414441",
            "series_name": "Building materials dealers",
            "index_value": "128.0",
        },
        base_index=100,
    )

    assert record.source_id == "bls_ppi"
    assert record.cost_role == FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX
    assert record.relative_material_cost_index == 1.28

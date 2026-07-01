from realbooks_cost_model.external.florida_multi_metro.census_bps import normalize_bps_row
from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole


def test_normalize_bps_row_is_aggregate_market_context() -> None:
    record = normalize_bps_row(
        {
            "year": "2025",
            "month": "6",
            "state": "FL",
            "county": "Orange",
            "units_authorized": "1,250",
            "construction_valuation": "$410000000",
            "structure_type": "residential",
            "geographic_grain": "county",
        }
    )

    assert record.source_id == "census_bps"
    assert record.cost_role == FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT
    assert record.units_authorized == 1250
    assert record.construction_valuation == 410000000

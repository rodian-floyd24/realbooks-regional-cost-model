from realbooks_cost_model.external.florida_multi_metro.fdor_parcels import normalize_parcel_row
from realbooks_cost_model.external.florida_multi_metro.schemas import FloridaMultiMetroCostRole


def test_normalize_parcel_row_is_property_context() -> None:
    record = normalize_parcel_row(
        {
            "parcel_id": "0123450000",
            "county": "Orange",
            "site_address": "100 Example Ave",
            "year_built": "1985",
            "living_area": "1,850",
            "assessed_value": "$250000",
            "geometry": "POINT(-81 28)",
        }
    )

    assert record.source_id == "fdor_parcels"
    assert record.cost_role == FloridaMultiMetroCostRole.PROPERTY_CONTEXT
    assert record.parcel_id == "0123450000"
    assert record.living_area == 1850
    assert record.geometry_available is True

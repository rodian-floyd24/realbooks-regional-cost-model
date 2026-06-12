import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import built_in_k5_zip_crosswalk
from realbooks_cost_model.geo.zone_validation import build_support_count_diagnostics


def test_support_count_diagnostics_cover_zip_county_cbsa_and_service_category():
    transactions = pd.DataFrame(
        [
            {
                "amount": 100,
                "service_category": "painting",
                "zip_code": "34232",
                "county": "Sarasota",
            },
            {
                "amount": 125,
                "service_category": "painting",
                "zip_code": "34232",
                "county": "Sarasota",
            },
            {
                "amount": 300,
                "service_category": "plumbing",
                "zip_code": "34293",
                "county": "Sarasota",
            },
        ]
    )

    diagnostics = build_support_count_diagnostics(transactions, built_in_k5_zip_crosswalk())

    zip_row = diagnostics[
        (diagnostics["diagnostic_level"] == "zip_code_service_category")
        & (diagnostics["geography_value"] == "34232")
        & (diagnostics["service_category"] == "painting")
    ].iloc[0]
    county_row = diagnostics[
        (diagnostics["diagnostic_level"] == "county")
        & (diagnostics["geography_value"] == "Sarasota")
    ].iloc[0]
    cbsa_row = diagnostics[
        (diagnostics["diagnostic_level"] == "cbsa")
        & (diagnostics["geography_value"] == "35840")
    ].iloc[0]
    service_row = diagnostics[
        (diagnostics["diagnostic_level"] == "service_category")
        & (diagnostics["geography_value"] == "painting")
    ].iloc[0]

    assert zip_row["support_count"] == 2
    assert zip_row["support_class"] == "sparse"
    assert county_row["support_count"] == 3
    assert cbsa_row["support_count"] == 3
    assert service_row["support_count"] == 2

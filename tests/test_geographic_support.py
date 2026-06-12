import pandas as pd
import pytest

from realbooks_cost_model.pricing.geographic_support import build_geographic_support_table, get_support_for_geo


def _transactions(n=12, costs=None, **overrides):
    costs = costs or list(range(100, 100 + n))
    rows = []
    for idx, cost in enumerate(costs):
        row = {
            "service_category": "painting",
            "zip_code": "34232",
            "city": "Sarasota",
            "county_fips": "12115",
            "county_name": "Sarasota",
            "cbsa_code": "35840",
            "state": "FL",
            "zone_id": "SRQ",
            "observed_cost": cost,
            "transaction_date": f"2026-01-{(idx % 28) + 1:02d}",
        }
        row.update(overrides)
        rows.append(row)
    return pd.DataFrame(rows)


def test_support_table_builds_for_zip_county_and_baseline():
    table = build_geographic_support_table(_transactions(n=30))

    assert get_support_for_geo(table, "painting", "zip", "34232")["support_count"] == 30
    assert get_support_for_geo(table, "painting", "county", "12115")["support_count"] == 30
    assert get_support_for_geo(table, "painting", "service_category_baseline", "painting")["support_count"] == 30


def test_missing_optional_geography_columns_do_not_crash():
    df = pd.DataFrame({"service_category": ["paint"], "zip_code": ["34232"], "observed_cost": [100]})
    table = build_geographic_support_table(df)

    assert set(table["geo_level"]) == {"zip", "service_category_baseline"}


def test_geo_reference_enriches_zip_only_transactions_before_grouping():
    df = pd.DataFrame(
        [
            {"service_category": "painting", "zip_code": "34232", "observed_cost": 100 + idx}
            for idx in range(20)
        ]
    )
    reference = pd.DataFrame(
        [
            {
                "zip_code": "34232-0001",
                "zone_id": "SRQ",
                "city": "Sarasota",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
            }
        ]
    )

    table = build_geographic_support_table(df, geo_reference=reference)

    assert get_support_for_geo(table, "painting", "zone", "SRQ")["support_count"] == 20
    assert get_support_for_geo(table, "painting", "county", "12115")["support_count"] == 20
    assert get_support_for_geo(table, "painting", "state", "FL")["support_count"] == 20


def test_low_and_sufficient_support_credibility():
    low = build_geographic_support_table(_transactions(n=2))
    high = build_geographic_support_table(_transactions(n=30))

    assert not get_support_for_geo(low, "painting", "zip", "34232")["is_credible"]
    assert get_support_for_geo(high, "painting", "zip", "34232")["is_credible"]


def test_high_variance_can_reduce_credibility_and_stats_are_computed():
    table = build_geographic_support_table(_transactions(costs=[10] * 10 + [10000] * 10))
    support = get_support_for_geo(table, "painting", "zip", "34232")

    assert support["median_cost"] == pytest.approx(5005.0)
    assert support["mean_cost"] == pytest.approx(5005.0)
    assert support["std_cost"] > 0
    assert not support["is_credible"]


def test_invalid_or_missing_observed_cost_rows_are_ignored():
    df = _transactions(n=3)
    df.loc[0, "observed_cost"] = None
    df.loc[1, "observed_cost"] = -5

    table = build_geographic_support_table(df)

    assert get_support_for_geo(table, "painting", "zip", "34232")["support_count"] == 1

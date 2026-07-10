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


def test_numeric_geo_ids_upcast_to_float_still_match_support_lookup():
    """A numeric county_fips/cbsa_code column upcast to float by a left join
    with a missing ZIP must produce the same key as the raw reference row
    ("12115", never "12115.0"), or county/CBSA support silently misses."""
    transactions = pd.DataFrame(
        [
            {"service_category": "painting", "zip_code": "34232", "observed_cost": 100.0 + i}
            for i in range(25)
        ]
        # One transaction whose ZIP is absent from the reference forces the
        # NaN that upcasts numeric joined columns to float.
        + [{"service_category": "painting", "zip_code": "99999", "observed_cost": 150.0}]
    )
    reference = pd.DataFrame(
        [{"zip_code": "34232", "county_fips": 12115, "cbsa_code": 35840, "state": "FL"}]
    )

    table = build_geographic_support_table(transactions, geo_reference=reference)

    county = get_support_for_geo(table, "painting", "county", "12115")
    assert county and county["support_count"] == 25
    # The resolver-side raw value is an int; float-typed lookups must also hit.
    assert get_support_for_geo(table, "painting", "county", 12115.0)["support_count"] == 25
    assert not any(str(g).endswith(".0") for g in table["geo_id"])


def test_multi_county_zip_support_credits_first_reference_row():
    """Support enrichment and the resolver walk must agree on which county a
    multi-county ZIP belongs to: both take the FIRST reference row (the
    crosswalk's primary-county convention)."""
    transactions = pd.DataFrame(
        [
            {"service_category": "painting", "zip_code": "34224", "observed_cost": 100.0 + i}
            for i in range(25)
        ]
    )
    reference = pd.DataFrame(
        [
            {"zip_code": "34224", "county_fips": "12115", "state": "FL"},  # primary (first)
            {"zip_code": "34224", "county_fips": "12015", "state": "FL"},  # secondary
        ]
    )

    table = build_geographic_support_table(transactions, geo_reference=reference)

    assert get_support_for_geo(table, "painting", "county", "12115")["support_count"] == 25
    assert get_support_for_geo(table, "painting", "county", "12015") == {}


def test_exclude_non_observed_sources_catches_label_stripped_frames():
    """Synthetic rows are excluded via ANY surviving ADR 0010 label, not just
    source_type: dropping one column must not launder priors into evidence."""
    from realbooks_cost_model.pricing.geographic_support import exclude_non_observed_sources

    frame = pd.DataFrame(
        [
            {"service_category": "painting", "observed_cost": 100.0,
             "model_role": None, "observed_transaction": True},
            {"service_category": "painting", "observed_cost": 999.0,
             "model_role": "synthetic_scenario_prior", "observed_transaction": False},
        ]
    )
    # No source_type column at all: the model_role label must still exclude.
    filtered = exclude_non_observed_sources(frame)
    assert len(filtered) == 1
    assert float(filtered.iloc[0]["observed_cost"]) == 100.0

    # String-typed CSV booleans are also caught.
    csv_like = pd.DataFrame(
        [
            {"service_category": "painting", "observed_cost": 100.0, "observed_transaction": "True"},
            {"service_category": "painting", "observed_cost": 999.0, "observed_transaction": "False"},
        ]
    )
    assert len(exclude_non_observed_sources(csv_like)) == 1

"""Edge-case coverage for the canonical geographic pricing resolver.

These complement the fallback-hierarchy matrix already covered by
``test_geographic_pricing_resolver.py``,
``test_geographic_pricing_resolution_integration.py``, and
``test_sparse_geography_guardrails.py``. They pin down a few boundaries those
suites do not assert directly: an empty geographic reference, schema-mismatched
transaction frames, and the ``high`` confidence label.
"""

import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    resolve_price_for_location,
)


def _geo_reference():
    return pd.DataFrame(
        [
            {
                "zip_code": "34232",
                "zone_id": "ZONE_A",
                "zone_name": "Central",
                "county_fips": "12115",
                "county_name": "Sarasota County",
                "cbsa_code": "35840",
                "cbsa_name": "North Port-Sarasota",
                "state": "FL",
                "latitude": 27.30,
                "longitude": -82.47,
            }
        ]
    )


def _rows(zip_code="34232", n=12, cost=120.0, service="painting"):
    return [
        {"service_category": service, "zip_code": zip_code, "observed_cost": cost + idx}
        for idx in range(n)
    ]


def test_empty_geo_reference_still_uses_zip_level_support_and_warns():
    """An empty reference cannot enrich geography, but transaction-derived ZIP
    support is still valid, so an exact-ZIP estimate is returned with a warning
    that the ZIP was not found in reference data."""
    result = resolve_price_for_location(
        "painting", "34232", pd.DataFrame(_rows(n=12)), pd.DataFrame()
    )

    assert result["selected_geo_level"] == "zip"
    assert result["support_count"] == 12
    assert "ZIP not found in reference data." in result["warnings"]


def test_transactions_missing_service_category_column_are_unresolved():
    """Schema mismatch: no service_category column means no baseline can be
    formed, so the resolver returns an explicit unresolved result."""
    bad = pd.DataFrame(
        [{"zip_code": "34232", "observed_cost": 100.0 + idx} for idx in range(12)]
    )

    result = resolve_price_for_location("painting", "34232", bad, _geo_reference())

    assert result["selected_geo_level"] == "unresolved"
    assert result["confidence"] == "none"
    assert result["final_estimate"] is None
    assert any("No estimate available" in warning for warning in result["warnings"])


def test_transactions_missing_cost_column_are_unresolved():
    """Schema mismatch: no observed_cost/amount column means no estimate."""
    bad = pd.DataFrame(
        [{"service_category": "painting", "zip_code": "34232"} for _ in range(12)]
    )

    result = resolve_price_for_location("painting", "34232", bad, _geo_reference())

    assert result["selected_geo_level"] == "unresolved"
    assert result["final_estimate"] is None


def test_strong_exact_zip_support_remains_diagnostic_only():
    """Even ample ZIP support cannot restore production geography weight."""
    result = resolve_price_for_location(
        "painting", "34232", pd.DataFrame(_rows(n=40)), _geo_reference()
    )

    assert result["selected_geo_level"] == "zip"
    assert result["support_count"] >= 25
    assert result["credibility_weight"] == 0
    assert result["credibility_breakdown"]["research_credibility_weight"] >= 0.65
    assert result["confidence"] == "low"

"""Regression tests for the additive resolver-hardening payload fields.

These exercise the canonical resolver's new audit/uncertainty metadata:
version fields, structured warning codes, prediction intervals, estimate-use
tiers, the credibility breakdown, and the fixed nearest-ZIP rejection trace.
They are additive: existing payload fields and behavior are unchanged.
"""

import pandas as pd

from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    RESOLVER_VERSION,
    resolve_price_for_location,
    validate_resolver_inputs,
)


def _geo_reference():
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "34233", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.29, "longitude": -82.47},
            {"zip_code": "30301", "zone_id": "ZONE_D", "zone_name": "Atlanta", "county_fips": "13121", "county_name": "Fulton County", "cbsa_code": "12060", "cbsa_name": "Atlanta", "state": "GA", "latitude": 33.75, "longitude": -84.39},
        ]
    )


def _rows(zip_code="34232", n=12, cost=120.0, service="painting", costs=None, date=None):
    values = costs if costs is not None else [cost + idx for idx in range(n)]
    return [
        {"service_category": service, "zip_code": zip_code, "observed_cost": v, **({"transaction_date": date} if date else {})}
        for v in values
    ]


# --- version metadata (task 4) ---
def test_version_metadata_present_and_deterministic():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())
    for field in ("resolver_version", "pricing_schema_version", "geo_taxonomy_version", "support_threshold_version"):
        assert field in result and result[field]
    assert result["resolver_version"] == RESOLVER_VERSION
    # Never invented: the date comes from data/data_snapshot.json (written by
    # scripts/build_data_snapshot.py) or stays None when no manifest exists.
    assert "data_snapshot_date" in result
    snapshot_date = result["data_snapshot_date"]
    if snapshot_date is not None:
        import json
        from pathlib import Path

        manifest = Path(__file__).resolve().parents[1] / "data" / "data_snapshot.json"
        assert manifest.is_file(), "non-None data_snapshot_date requires the manifest"
        assert snapshot_date == json.loads(manifest.read_text())["generated"]


# --- structured warnings (task 3) ---
def test_structured_warning_codes_present():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())
    assert "structured_warnings" in result and "warning_codes" in result
    for item in result["structured_warnings"]:
        assert {"code", "severity", "message"}.issubset(item)


def test_invalid_zip_emits_structured_code():
    result = resolve_price_for_location("painting", "bad", pd.DataFrame(_rows(n=12)), _geo_reference())
    assert "INVALID_ZIP" in result["warning_codes"]


def test_baseline_path_emits_service_baseline_code():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(zip_code="30301", n=3)), _geo_reference())
    assert result["selected_geo_level"] == "service_category_baseline"
    assert "SERVICE_BASELINE_USED" in result["warning_codes"]


# --- prediction intervals (task 5) ---
def test_prediction_interval_present_and_nonnegative():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())
    low = result["prediction_interval_low"]
    high = result["prediction_interval_high"]
    assert low is not None and high is not None
    assert low >= 0 and high >= low
    assert result["prediction_interval_method"]
    assert "not a formal statistical confidence interval" in result["prediction_interval_warning"]


def test_prediction_interval_none_when_unresolved():
    # empty transactions -> no baseline -> unresolved -> no interval
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(columns=["service_category", "zip_code", "observed_cost"]), _geo_reference())
    assert result["selected_geo_level"] == "unresolved"
    assert result["prediction_interval_low"] is None
    assert result["prediction_interval_method"] == "no_estimate"


def test_baseline_interval_is_wider_than_strong_zip_interval():
    strong = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=40)), _geo_reference())
    baseline = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(zip_code="30301", n=3)), _geo_reference())
    strong_width = strong["prediction_interval_high"] - strong["prediction_interval_low"]
    baseline_width = baseline["prediction_interval_high"] - baseline["prediction_interval_low"]
    # baseline relative width should not be tighter than a strong ZIP estimate
    assert baseline_width / max(baseline["final_estimate"], 1) >= strong_width / max(strong["final_estimate"], 1)


# --- estimate-use tier (task 9) ---
def test_estimate_use_tier_values():
    pricing = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=40)), _geo_reference())
    assert pricing["estimate_use_tier"] in {"pricing_grade", "directional"}
    baseline = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(zip_code="30301", n=3)), _geo_reference())
    assert baseline["estimate_use_tier"] == "planning_only"


# --- credibility breakdown (task 6) ---
def test_credibility_breakdown_present_and_consistent():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())
    breakdown = result["credibility_breakdown"]
    assert breakdown is not None
    assert {"support_score", "variance_penalty", "recency_penalty", "final_credibility_weight"}.issubset(breakdown)
    assert breakdown["final_credibility_weight"] == result["credibility_weight"]


# --- audit trace completeness (task 1) ---
def test_failed_nearest_zip_inheritance_is_recorded_in_trace():
    # ZIP 34232 below threshold, no other credible ZIP within range -> nearest rejected
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=2)), _geo_reference())
    assert any(step["geo_level"] == "nearest_zip" and step["decision"] == "rejected" for step in result["fallback_trace"])


# --- input validation (task 7) ---
def test_validate_resolver_inputs_flags_missing_fields():
    bad_tx = pd.DataFrame([{"zip_code": "34232", "observed_cost": 100.0}])  # no service_category
    bad_geo = pd.DataFrame([{"zip_code": "34232"}])  # no state
    warnings = validate_resolver_inputs(bad_tx, bad_geo)
    assert any("service_category" in w for w in warnings)
    assert any("state" in w for w in warnings)


def test_missing_required_field_emits_structured_code():
    bad_tx = pd.DataFrame([{"zip_code": "34232", "observed_cost": 100.0 + i} for i in range(12)])  # no service_category
    result = resolve_price_for_location("painting", "34232", bad_tx, _geo_reference())
    assert "MISSING_REQUIRED_FIELD" in result["warning_codes"]

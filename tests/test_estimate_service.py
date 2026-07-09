"""Stage-2 exit tests: the callable estimator service.

The spec's three required cases: (a) well-supported, (b) low-support,
(c) fallback-to-geography — each must expose the correct fallback_level,
warnings, and manual_review. Plus contract validation and route thinness.
"""

from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.serving.estimate_service import (
    EstimateRequest,
    estimate_route,
    responses_frame_schema,
    serve_estimate,
)


def _tx(zip_code: str, n: int, category: str = "repairs_maintenance",
        sub: str | None = "general_materials", base: float = 100.0) -> pd.DataFrame:
    return pd.DataFrame([
        {"service_category": category, "sub_category": sub, "amount": base + i,
         "zip_code": zip_code, "source_type": "live_transaction"} for i in range(n)
    ])


def _geo() -> pd.DataFrame:
    return pd.DataFrame([
        {"zip_code": "34293", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.02, "longitude": -82.24},
        {"zip_code": "34240", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.34, "longitude": -82.35},
    ])


def _request(**overrides) -> EstimateRequest:
    base = {"location": "34293", "service_category": "repairs_maintenance",
            "sub_category": "general_materials"}
    base.update(overrides)
    return EstimateRequest(**base)


def test_case_a_well_supported() -> None:
    response = serve_estimate(
        _request(purchase_channel="retail_materials"), _tx("34293", 40), _geo())
    assert response.fallback_level == "zip"
    assert response.predicted_cost is not None
    assert response.range.low is not None and response.range.low < response.range.high
    assert response.support.real_rows == 40
    assert not response.manual_review
    assert response.provenance.source_type_counts == {"live_transaction": 40}
    assert response.provenance.baseline_taxonomy_level == "refined_service_category"


def test_case_b_low_support() -> None:
    response = serve_estimate(_request(), _tx("34293", 6), _geo())
    assert response.manual_review
    assert any("support below threshold" in w or "low" in w.lower() for w in response.warnings)
    assert response.support.real_rows == 6
    # support too small for any geo tier: baseline tier serves it
    assert response.fallback_level in {"service_category", "refined_service_category"}


def test_case_c_geography_fallback() -> None:
    # data lives in 34293; request 34240 (same county) with enough rows for
    # a broader tier but none at the requested ZIP
    tx = _tx("34293", 40, sub=None)
    response = serve_estimate(_request(location="34240", sub_category=None), tx, _geo())
    assert response.fallback_level in {"nearest_zip", "zone", "county", "cbsa", "state"}
    assert any("geography fallback" in w for w in response.warnings)
    assert response.provenance.selected_geo_level == response.fallback_level


def test_request_contract_rejects_bad_location_and_extras() -> None:
    with pytest.raises(ValidationError):
        EstimateRequest(location="9021", service_category="plumbing")
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293; DROP TABLE", service_category="plumbing")
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293", service_category="plumbing", extra_field=1)
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293", service_category="plumbing",
                        purchase_channel="guessed")


def test_city_location_served_honestly_without_geo_support() -> None:
    response = serve_estimate(
        _request(location="Sarasota"), _tx("34293", 40), _geo())
    assert any("city-level resolution not supported" in w for w in response.warnings)
    assert response.predicted_cost is not None  # category baseline still serves


def test_route_is_transport_plus_validation_only() -> None:
    out = estimate_route(
        {"location": "34293", "service_category": "repairs_maintenance",
         "sub_category": "general_materials"},
        _tx("34293", 40), _geo())
    assert isinstance(out, dict) and out["fallback_level"] == "zip"
    with pytest.raises(ValidationError):
        estimate_route({"location": "!!", "service_category": "x" * 100},
                       _tx("34293", 5), _geo())


def test_responses_frame_schema_validates_batch() -> None:
    rows = []
    for n, loc in ((40, "34293"), (6, "34293")):
        r = serve_estimate(_request(location=loc), _tx("34293", n), _geo())
        rows.append({
            "predicted_cost": r.predicted_cost, "fallback_level": r.fallback_level,
            "manual_review": r.manual_review, "confidence_level": r.confidence.level,
            "support_real_rows": r.support.real_rows,
        })
    responses_frame_schema().validate(pd.DataFrame(rows))

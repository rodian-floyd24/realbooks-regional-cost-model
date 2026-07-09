"""Phase-7 guardrails: estimate-request capture loop."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.estimate_requests import (
    EstimateRequestRecord,
    EstimateRequestStore,
    estimate_requests_frame_schema,
    record_from_product_estimate,
)
from realbooks_cost_model.evaluation import provenance_split as ps
from realbooks_cost_model.pricing import product_contract as pc


def _scope_json() -> str:
    return json.dumps({"service_category": "plumbing", "zip_code": "34293",
                       "purchase_channel": "contracted_service"})


def test_record_validates_and_defaults() -> None:
    rec = EstimateRequestRecord(request_date=date(2026, 7, 9), input_scope_fields=_scope_json())
    assert rec.estimate_request_id.startswith("er_")
    assert rec.purchase_channel_source.value == "operator_entered"
    assert rec.confidence == "none"


def test_malformed_scope_or_confidence_rejected() -> None:
    with pytest.raises(ValidationError):
        EstimateRequestRecord(request_date=date(2026, 7, 9), input_scope_fields="not json")
    with pytest.raises(ValidationError):
        EstimateRequestRecord(request_date=date(2026, 7, 9), input_scope_fields=_scope_json(),
                              confidence="certain")


def test_capture_from_product_payload_roundtrip(tmp_path) -> None:
    tx = pd.DataFrame([
        {"service_category": "plumbing", "sub_category": None, "amount": 100.0 + i,
         "zip_code": "34293", "source_type": "live_transaction"} for i in range(30)
    ])
    geo = pd.DataFrame([{"zip_code": "34293", "county": "Sarasota",
                         "cbsa": "North Port-Sarasota-Bradenton", "state": "FL",
                         "latitude": 27.0, "longitude": -82.2}])
    payload = pc.product_estimate("plumbing", "34293", tx, geo,
                                  purchase_channel="contracted_service")
    record = record_from_product_estimate(payload, date(2026, 7, 9))
    store = EstimateRequestStore(tmp_path / "requests.csv")
    store.append(record)
    loaded = store.load()
    assert len(loaded) == 1
    row = loaded.iloc[0]
    assert row["purchase_channel"] == "contracted_service"
    assert row["purchase_channel_source"] == "operator_entered"
    assert json.loads(row["input_scope_fields"])["service_category"] == "plumbing"
    assert row["estimate_low"] < row["estimate_high"]


def test_store_rejects_duplicate_request_ids(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    rec = EstimateRequestRecord(request_date=date(2026, 7, 9), input_scope_fields=_scope_json())
    store.append(rec)
    import pandera.pandas as pa
    with pytest.raises(pa.errors.SchemaError):
        store.append(rec)  # same id appended twice


def test_captured_actuals_feed_provenance_split(tmp_path) -> None:
    """The capture table keeps purchase_channel_source, so Phase 5 stays
    computable on captured actuals as they accumulate."""
    store = EstimateRequestStore(tmp_path / "requests.csv")
    for i in range(30):
        store.append(EstimateRequestRecord(
            request_date=date(2026, 7, 9), input_scope_fields=_scope_json(),
            purchase_channel="contracted_service",  # answered — unanswered rows don't count
            actual_invoice_amount=100.0 + i))
    frame = store.load()
    actuals = frame[frame["actual_invoice_amount"].notna()].rename(
        columns={"actual_invoice_amount": "amount"})
    report = ps.provenance_split_report(actuals)
    assert report[ps.OPERATOR]["n"] == 30
    assert report["comparison"] == ps.UNDERPOWERED  # backfill stratum empty: gate closed


def test_serve_and_capture_one_record_with_event_time_and_payload(tmp_path) -> None:
    """Stage-4 exit: every served request -> exactly one validated record,
    carrying the true event time, the full response payload, and serve-time
    provenance; the location is logged exactly as supplied (G2)."""
    from datetime import datetime, timezone

    from realbooks_cost_model.serving.estimate_service import (
        EstimateRequest, serve_and_capture)

    tx = pd.DataFrame([
        {"service_category": "plumbing", "sub_category": None, "amount": 100.0 + i,
         "zip_code": "34293", "source_type": "live_transaction"} for i in range(30)
    ])
    geo = pd.DataFrame([{"zip_code": "34293", "county_name": "Sarasota",
                         "state": "FL"}])
    store = EstimateRequestStore(tmp_path / "requests.csv")
    ts = datetime(2026, 7, 9, 14, 30, tzinfo=timezone.utc)
    request = EstimateRequest(location="34293", service_category="plumbing",
                              purchase_channel="contracted_service")
    response = serve_and_capture(request, tx, geo, store=store, ts_request=ts)

    frame = store.load()
    assert len(frame) == 1
    row = frame.iloc[0]
    assert pd.Timestamp(row["ts_request"]).tz_localize(None) == pd.Timestamp(ts).tz_localize(None)
    inputs = json.loads(row["input_scope_fields"])
    assert inputs["location"] == "34293"  # logged as supplied, no expansion
    output = json.loads(row["output_payload"])
    assert output["fallback_level"] == response.fallback_level
    provenance = json.loads(row["provenance"])
    assert provenance["source_type_counts"] == {"live_transaction": 30}
    assert row["fallback_level"] == response.fallback_level

    # a second serve appends a second, distinct record — exactly one each
    serve_and_capture(request, tx, geo, store=store, ts_request=ts)
    frame2 = store.load()
    assert len(frame2) == 2
    assert frame2["estimate_request_id"].is_unique


def test_frame_schema_rejects_uncontrolled_channel() -> None:
    frame = pd.DataFrame([{
        "estimate_request_id": "er_x", "request_date": "2026-07-09",
        "input_scope_fields": _scope_json(), "estimate_returned": 100.0,
        "estimate_low": 50.0, "estimate_high": 200.0, "confidence": "low",
        "manual_review_recommended": False, "human_override": None,
        "actual_invoice_amount": None, "purchase_channel": "guessed_retail",
        "purchase_channel_source": "operator_entered",
    }])
    import pandera.pandas as pa
    with pytest.raises(pa.errors.SchemaError):
        estimate_requests_frame_schema().validate(frame)

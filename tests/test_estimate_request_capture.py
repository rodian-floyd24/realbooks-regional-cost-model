"""Phase-7 guardrails: estimate-request capture loop."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.estimate_requests import (
    DecisionStatus,
    EstimateOutcomeUpdate,
    EstimateRequestRecord,
    EstimateRequestStore,
    estimate_requests_frame_schema,
    record_from_product_estimate,
)
from realbooks_cost_model.data import estimate_requests as request_store_module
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
    assert response.estimate_request_id == row["estimate_request_id"]
    assert output["estimate_request_id"] == row["estimate_request_id"]
    provenance = json.loads(row["provenance"])
    assert provenance["source_type_counts"] == {"live_transaction": 30}
    assert row["fallback_level"] == response.fallback_level
    assert row["model_version"] == response.model_version
    assert row["calibration_version"] == response.calibration_version
    assert row["validation_version"] == response.validation_version
    assert row["decision_status"] == "unknown"
    assert row["estimate_use_tier"] == response.estimate_use_tier.value
    assert row["outcome_status"] == "open"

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


def test_outcome_update_enriches_original_request_without_append(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    first = EstimateRequestRecord(
        request_date=date(2026, 7, 9), input_scope_fields=_scope_json()
    )
    second = EstimateRequestRecord(
        request_date=date(2026, 7, 10), input_scope_fields=_scope_json()
    )
    store.append(first)
    store.append(second)

    updated = store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=first.estimate_request_id,
            actual_invoice_amount=825.50,
            actual_source="invoice",
            receipt_link="receipts/invoice-101.pdf",
            final_outcome_date=date(2026, 7, 21),
        )
    )

    frame = store.load()
    assert len(frame) == 2
    assert frame["estimate_request_id"].is_unique
    first_row = frame[frame["estimate_request_id"] == first.estimate_request_id].iloc[0]
    second_row = frame[frame["estimate_request_id"] == second.estimate_request_id].iloc[0]
    assert first_row["actual_invoice_amount"] == 825.50
    assert first_row["actual_amount"] == 825.50
    assert first_row["actual_source"] == "invoice"
    assert first_row["actual_amount_type"] == "invoice"
    assert first_row["receipt_link"] == "receipts/invoice-101.pdf"
    assert first_row["outcome_status"] == "completed"
    assert pd.notna(first_row["outcome_updated_at"])
    assert pd.isna(second_row["actual_invoice_amount"])
    assert updated["estimate_request_id"] == first.estimate_request_id


def test_outcome_update_validates_id_source_and_payload(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    record = EstimateRequestRecord(
        request_date=date(2026, 7, 9), input_scope_fields=_scope_json()
    )
    store.append(record)
    with pytest.raises(KeyError, match="unknown estimate_request_id"):
        store.update_outcome(
            EstimateOutcomeUpdate(
                estimate_request_id="er_missing",
                actual_invoice_amount=100.0,
                actual_source="receipt",
            )
        )
    with pytest.raises(ValidationError):
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            actual_invoice_amount=100.0,
        )
    with pytest.raises(ValidationError):
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            actual_invoice_amount=100.0,
            actual_source="spreadsheet_guess",
        )


def test_repeated_updates_preserve_original_prediction_and_created_time(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    record = EstimateRequestRecord(
        request_date=date(2026, 7, 9),
        input_scope_fields=_scope_json(),
        estimate_returned=500.0,
        estimate_low=100.0,
        estimate_high=900.0,
        model_version="model.v1",
    )
    store.append(record)
    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            actual_amount=625.0,
            actual_source="final_paid_amount",
            decision_status="approved",
        )
    )
    first = store.load().iloc[0]
    created = first["outcome_created_at"]
    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            correction_reason="Confirmed against final statement.",
            linked_job_id="job_fixture_1",
        )
    )
    second = store.load().iloc[0]
    assert second["estimate_returned"] == 500.0
    assert second["estimate_low"] == 100.0
    assert second["model_version"] == "model.v1"
    assert second["outcome_created_at"] == created
    assert second["linked_job_id"] == "job_fixture_1"


def test_original_prediction_fields_cannot_be_mutated_by_outcome_contract() -> None:
    with pytest.raises(ValidationError, match="extra"):
        EstimateOutcomeUpdate(
            estimate_request_id="er_fixture",
            outcome_status="open",
            estimate_returned=1.0,
        )


def test_open_and_canceled_statuses_do_not_fabricate_actuals(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    open_record = EstimateRequestRecord(
        request_date=date(2026, 7, 9), input_scope_fields=_scope_json()
    )
    canceled_record = EstimateRequestRecord(
        request_date=date(2026, 7, 10), input_scope_fields=_scope_json()
    )
    store.append(open_record)
    store.append(canceled_record)
    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=open_record.estimate_request_id,
            outcome_status="open",
            decision_status="pending",
        )
    )
    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=canceled_record.estimate_request_id,
            outcome_status="canceled",
            decision_status="declined",
            correction_reason="Fixture cancellation; no cost observed.",
        )
    )
    summary = store.outcome_status_summary()
    assert summary == {
        "total_requests": 2,
        "requests_with_actuals": 0,
        "requests_awaiting_outcomes": 2,
        "open_requests": 1,
        "completed_requests": 0,
        "canceled_requests": 1,
        "unknown_status_requests": 0,
        "outcome_completion_rate": 0.0,
    }
    assert store.load()["actual_amount"].isna().all()


def test_quote_remains_pre_completion_and_is_not_counted_as_actual(tmp_path) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    record = EstimateRequestRecord(
        request_date=date(2026, 7, 9), input_scope_fields=_scope_json()
    )
    store.append(record)
    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            actual_amount=700.0,
            actual_source="contractor_quote",
            outcome_status="open",
        )
    )
    row = store.load().iloc[0]
    assert row["actual_amount_type"] == "contractor_quote"
    assert row["outcome_status"] == "open"
    assert store.outcome_status_summary()["requests_with_actuals"] == 0


def test_final_actual_cannot_be_attached_to_an_open_job() -> None:
    with pytest.raises(ValidationError, match="outcome_status=completed"):
        EstimateOutcomeUpdate(
            estimate_request_id="er_fixture",
            actual_amount=700.0,
            actual_source="final_paid_amount",
            outcome_status="open",
        )


def test_abstained_request_is_logged_and_later_actual_does_not_create_prediction(
    tmp_path,
) -> None:
    from datetime import datetime, timezone

    from realbooks_cost_model.pricing.positive_billing_estimator import load_estimator
    from realbooks_cost_model.serving.estimate_service import (
        EstimateRequest,
        serve_and_capture,
    )

    transactions = pd.DataFrame(
        [
            {
                "service_category": "contractor_labor",
                "sub_category": "general_contractor",
                "amount": 100.0,
                "zip_code": "34293",
                "source_type": "live_transaction",
            }
        ]
    )
    store = EstimateRequestStore(tmp_path / "requests.csv")
    response = serve_and_capture(
        EstimateRequest(
            location="34293",
            service_category="unseen_category",
            sub_category="unseen_subcategory",
        ),
        transactions,
        pd.DataFrame(),
        store,
        datetime(2026, 7, 23, tzinfo=timezone.utc),
        positive_billing_estimator=load_estimator(
            "artifacts/positive_billing_estimator.json"
        ),
    )
    before = store.load().iloc[0]
    assert not bool(before["estimate_available"])
    assert before["product_status"] == "ABSTAIN_INSUFFICIENT_EVIDENCE"
    assert before["evidence_tier"] == "global_fallback"
    assert pd.isna(before["estimate_returned"])
    assert pd.isna(before["estimate_low"])
    assert pd.isna(before["estimate_high"])

    store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=str(response.estimate_request_id),
            actual_amount=725.0,
            actual_source="invoice",
            final_outcome_date=date(2026, 8, 1),
        )
    )
    after = store.load()
    assert len(after) == 1
    row = after.iloc[0]
    assert row["actual_amount"] == 725.0
    assert pd.isna(row["estimate_returned"])
    assert row["product_status"] == "ABSTAIN_INSUFFICIENT_EVIDENCE"


def test_amount_type_cannot_contradict_provenance() -> None:
    with pytest.raises(ValidationError, match="must match"):
        EstimateOutcomeUpdate(
            estimate_request_id="er_fixture",
            actual_amount=700.0,
            actual_source="receipt",
            actual_amount_type="contractor_quote",
            outcome_status="completed",
        )


def test_invalid_update_rolls_back_atomically(tmp_path, monkeypatch) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    record = EstimateRequestRecord(
        request_date=date(2026, 7, 9), input_scope_fields=_scope_json()
    )
    store.append(record)
    before = store.path.read_bytes()

    class BrokenSchema:
        def validate(self, frame):
            raise RuntimeError("fixture validation failure")

    monkeypatch.setattr(
        request_store_module, "estimate_requests_frame_schema", lambda: BrokenSchema()
    )
    with pytest.raises(RuntimeError, match="fixture validation failure"):
        store.update_outcome(
            EstimateOutcomeUpdate(
                estimate_request_id=record.estimate_request_id,
                outcome_status="canceled",
            )
        )
    assert store.path.read_bytes() == before


def test_backward_compatible_legacy_request_frame_loads(tmp_path) -> None:
    path = tmp_path / "legacy.csv"
    pd.DataFrame(
        [
            {
                "estimate_request_id": "er_legacy",
                "request_date": "2026-01-01",
                "input_scope_fields": _scope_json(),
                "estimate_returned": 100.0,
                "estimate_low": 50.0,
                "estimate_high": 200.0,
                "confidence": "low",
                "manual_review_recommended": True,
                "human_override": None,
                "actual_invoice_amount": None,
                "purchase_channel": "unknown",
                "purchase_channel_source": "operator_entered",
            }
        ]
    ).to_csv(path, index=False)
    loaded = EstimateRequestStore(path).load()
    assert len(loaded) == 1
    assert "outcome_status" not in loaded.columns


@pytest.mark.parametrize("amount", [-1.0, -0.01])
def test_negative_actual_is_rejected(amount) -> None:
    with pytest.raises(ValidationError):
        EstimateOutcomeUpdate(
            estimate_request_id="er_fixture",
            actual_amount=amount,
            actual_source="receipt",
        )

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from realbooks_cost_model.evaluation.prospective_pilot import (
    NO_PROSPECTIVE_OUTCOMES_AVAILABLE,
    PROSPECTIVE_RESULTS_AVAILABLE,
    build_outcome_backlog,
    evaluate_prospective_pilot,
    prospective_eligibility,
)
from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID


def _row(index: int = 0, **overrides) -> dict[str, object]:
    request_date = date(2026, 1, 1) + timedelta(days=index % 10)
    row: dict[str, object] = {
        "estimate_request_id": f"er_{index:04d}",
        "request_date": request_date.isoformat(),
        "service_category": "contractor_labor",
        "sub_category": "general_contractor",
        "input_scope_fields": '{"service_category": "contractor_labor"}',
        "estimate_returned": 100.0,
        "estimate_low": 50.0,
        "estimate_high": 200.0,
        "estimate_available": True,
        "product_status": "PLANNING_ESTIMATE_AVAILABLE",
        "evidence_tier": "supported_subcategory",
        "interval_severity": "BROAD",
        "model_version": "positive-billing-partial-pool.v2",
        "calibration_version": "positive-billing-log-split-conformal.v2",
        "validation_version": "positive-billing-hard-holdout.v2",
        "serving_policy_version": "positive-billing-serving-policy.v1",
        "evidence_policy_version": "artifact-support-routing.v1",
        "interval_policy_version": "relative-width-severity-provisional.v2",
        "pilot_baseline_id": PILOT_BASELINE_ID,
        "outcome_status": "completed",
        "censoring_status": "completed",
        "decision_status": "approved",
        "actual_amount": 120.0,
        "actual_invoice_amount": 120.0,
        "actual_source": "final_paid_amount",
        "actual_amount_type": "final_paid_amount",
        "final_outcome_date": (request_date + timedelta(days=100)).isoformat(),
        "property_id": f"property_{index % 20}",
        "project_id": f"project_{index}",
    }
    row.update(overrides)
    return row


def test_zero_outcomes_render_honestly() -> None:
    result = evaluate_prospective_pilot(pd.DataFrame())
    assert result["status"] == NO_PROSPECTIVE_OUTCOMES_AVAILABLE
    assert result["eligible_completed_outcomes"] == 0
    assert result["overall_metrics"] is None
    assert result["primary_outcome_hierarchy"][:2] == [
        "final_paid_amount",
        "invoice",
    ]
    assert not result["review_gates"]["data_integrity_checkpoint"]["ready"]


def test_open_canceled_quote_and_invalid_provenance_are_not_eligible() -> None:
    frame = pd.DataFrame(
        [
            _row(
                1,
                outcome_status="open",
                censoring_status="open",
                actual_amount=None,
                actual_invoice_amount=None,
                actual_source=None,
                actual_amount_type=None,
                final_outcome_date=None,
            ),
            _row(
                2,
                outcome_status="canceled",
                censoring_status="canceled",
                actual_amount=None,
                actual_invoice_amount=None,
                actual_source=None,
                actual_amount_type=None,
                final_outcome_date=None,
            ),
            _row(
                3,
                outcome_status="open",
                censoring_status="open",
                actual_source="contractor_quote",
                actual_amount_type="contractor_quote",
            ),
            _row(
                5,
                outcome_status="open",
                censoring_status="open",
                actual_source="approved_estimate",
                actual_amount_type="approved_estimate",
            ),
            _row(4, actual_source="fabricated_source"),
        ]
    )
    assert not prospective_eligibility(frame).any()
    result = evaluate_prospective_pilot(frame)
    assert result["status"] == NO_PROSPECTIVE_OUTCOMES_AVAILABLE
    assert result["eligible_completed_outcomes"] == 0
    assert result["outcome_completion_rate"] == 0.0


@pytest.mark.parametrize(
    ("source", "amount_type"),
    [
        ("invoice", "invoice"),
        ("final_paid_amount", "final_paid_amount"),
        ("receipt", "receipt"),
        ("user_entered_actual", "user_entered_actual"),
    ],
)
def test_finalized_outcome_types_are_eligible(source, amount_type) -> None:
    frame = pd.DataFrame([_row(actual_source=source, actual_amount_type=amount_type)])
    result = evaluate_prospective_pilot(frame)
    assert result["status"] == PROSPECTIVE_RESULTS_AVAILABLE
    assert result["eligible_completed_outcomes"] == 1
    assert result["overall_metrics"]["mae"] == 20.0
    assert result["overall_metrics"]["interval_coverage"] == 1.0


def test_legacy_invoice_amount_alias_is_scored_when_versions_are_complete() -> None:
    frame = pd.DataFrame(
        [_row(actual_amount=None, actual_invoice_amount=130.0)]
    )
    result = evaluate_prospective_pilot(frame)
    assert result["eligible_completed_outcomes"] == 1
    assert result["overall_metrics"]["mae"] == 30.0


def test_historical_record_without_versions_is_excluded() -> None:
    historical = _row()
    for field in (
        "model_version",
        "calibration_version",
        "validation_version",
        "serving_policy_version",
        "evidence_policy_version",
        "interval_policy_version",
        "pilot_baseline_id",
    ):
        historical[field] = None
    result = evaluate_prospective_pilot(pd.DataFrame([historical]))
    assert result["eligible_completed_outcomes"] == 0
    assert result["status"] == NO_PROSPECTIVE_OUTCOMES_AVAILABLE


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("estimate_request_id", ""),
        ("censoring_status", ""),
        ("censoring_status", "open"),
    ],
)
def test_missing_linkage_or_explicit_censoring_is_excluded(field, value) -> None:
    candidate = _row()
    candidate[field] = value
    assert not prospective_eligibility(pd.DataFrame([candidate])).iloc[0]


def test_abstained_request_can_receive_actual_without_becoming_prediction() -> None:
    abstained = _row(
        estimate_returned=None,
        estimate_low=None,
        estimate_high=None,
        estimate_available=False,
        product_status="ABSTAIN_INSUFFICIENT_EVIDENCE",
        evidence_tier="global_fallback",
        interval_severity="NOT_AVAILABLE",
    )
    frame = pd.DataFrame([abstained])
    result = evaluate_prospective_pilot(frame)
    assert result["finalized_outcomes_all_requests"] == 1
    assert result["eligible_completed_outcomes"] == 0
    assert result["abstention_rate"] == 1.0


def test_multiple_model_versions_and_required_groupings_are_separate() -> None:
    frame = pd.DataFrame(
        [
            _row(1, model_version="model.v1"),
            _row(2, model_version="model.v2", evidence_tier="parent_category_fallback"),
        ]
    )
    result = evaluate_prospective_pilot(frame)
    assert set(result["by_model_version"]) == {"model.v1", "model.v2"}
    assert set(result["by_evidence_tier"]) == {
        "supported_subcategory",
        "parent_category_fallback",
    }
    assert set(result["by_pilot_baseline"]) == {PILOT_BASELINE_ID}
    assert len(result["by_property"]) == 2
    assert len(result["by_project"]) == 2
    assert set(result["by_completion_status"]) == {"completed"}


def test_review_gate_boundaries_are_minimums_not_automatic_promotion() -> None:
    below = evaluate_prospective_pilot(pd.DataFrame([_row(i) for i in range(29)]))
    assert not below["review_gates"]["data_integrity_checkpoint"]["ready"]

    integrity = evaluate_prospective_pilot(pd.DataFrame([_row(i) for i in range(30)]))
    integrity_gate = integrity["review_gates"]["data_integrity_checkpoint"]
    assert integrity_gate["ready"]
    assert integrity_gate["automatic_promotion"] is False

    preliminary_rows = []
    for i in range(100):
        request_date = date(2026, 1, 1) + timedelta(days=i % 20)
        preliminary_rows.append(
            _row(
                i,
                request_date=request_date.isoformat(),
                final_outcome_date=(request_date + timedelta(days=100)).isoformat(),
            )
        )
    preliminary = evaluate_prospective_pilot(pd.DataFrame(preliminary_rows))
    gate = preliminary["review_gates"]["preliminary_prospective_review"]
    assert gate["ready"]
    assert gate["automatic_promotion"] is False
    assert gate["independently_reviewable_tiers"] == ["supported_subcategory"]


def test_outcome_backlog_tracks_days_follow_up_and_abstention() -> None:
    frame = pd.DataFrame(
        [
            _row(
                1,
                request_date="2026-01-01",
                outcome_status="open",
                censoring_status="open",
                actual_amount=None,
                actual_invoice_amount=None,
                actual_source=None,
                actual_amount_type=None,
                final_outcome_date=None,
            ),
            _row(
                2,
                request_date="2026-01-02",
                estimate_returned=None,
                estimate_low=None,
                estimate_high=None,
                estimate_available=False,
                evidence_tier="global_fallback",
                product_status="ABSTAIN_INSUFFICIENT_EVIDENCE",
                interval_severity="NOT_AVAILABLE",
                actual_amount=None,
                actual_invoice_amount=None,
                actual_source=None,
                actual_amount_type=None,
                outcome_status="open",
                censoring_status="open",
                final_outcome_date=None,
            ),
        ]
    )
    backlog = build_outcome_backlog(frame, as_of=date(2026, 1, 11))
    assert backlog["follow_up_needed"].all()
    assert set(backlog["days_awaiting_outcome"]) == {9, 10}
    abstained = backlog.loc[
        backlog["evidence_tier"].eq("global_fallback")
    ].iloc[0]
    assert not bool(abstained["estimate_available"])

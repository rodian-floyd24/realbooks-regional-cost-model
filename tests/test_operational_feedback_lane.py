from __future__ import annotations

import json
from datetime import date, datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.estimate_requests import (
    EstimateOutcomeUpdate,
    EstimateRequestRecord,
    EstimateRequestStore,
)
from realbooks_cost_model.data import estimate_requests as request_store_module
from realbooks_cost_model.evaluation.operational_readiness import (
    challenger_readiness_report,
    property_project_linkage_audit,
    scope_intake_coverage,
)
from realbooks_cost_model.evaluation.operational_feedback import (
    ReadOnlyOperationalFeedbackAdapter,
)
from realbooks_cost_model.evaluation.prospective_pilot import (
    FROZEN_TRAINING_P90_AMOUNT,
    build_outcome_backlog,
    build_prospective_evaluation_table,
    evaluate_prospective_pilot,
    feedback_lane_audit,
    prospective_eligibility,
)
from realbooks_cost_model.governance.pilot_baseline import PILOT_BASELINE_ID
from realbooks_cost_model.serving.estimate_service import JobContext

_REPORT_SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts/report_operational_feedback_lane.py"
)
_REPORT_SPEC = spec_from_file_location("report_operational_feedback_lane", _REPORT_SCRIPT)
assert _REPORT_SPEC is not None and _REPORT_SPEC.loader is not None
_REPORT_MODULE = module_from_spec(_REPORT_SPEC)
_REPORT_SPEC.loader.exec_module(_REPORT_MODULE)
generate_reports = _REPORT_MODULE.generate_reports


UTC = timezone.utc


def _record(**overrides) -> EstimateRequestRecord:
    values = {
        "request_date": date(2026, 1, 1),
        "ts_request": datetime(2026, 1, 1, tzinfo=UTC),
        "input_scope_fields": json.dumps(
            {"location": "34293", "service_category": "plumbing"}
        ),
        "estimate_returned": 1000.0,
        "estimate_low": 500.0,
        "estimate_high": 1800.0,
        "estimate_available": True,
        "model_version": "positive-billing-partial-pool.v2",
        "calibration_version": "positive-billing-log-split-conformal.v2",
        "validation_version": "positive-billing-hard-holdout.v2",
        "serving_policy_version": "positive-billing-serving-policy.v1",
        "evidence_policy_version": "artifact-support-routing.v1",
        "interval_policy_version": "relative-width-severity-provisional.v2",
        "pilot_baseline_id": PILOT_BASELINE_ID,
        "service_category": "plumbing",
        "sub_category": "repair",
        "evidence_tier": "supported_subcategory",
        "interval_severity": "BROAD",
        "quantity": 2.0,
        "unit": "fixture",
        "work_action": "repair",
        "cost_composition": "labor_and_material",
        "property_id": "prop_fixture",
        "project_id": "proj_fixture",
    }
    values.update(overrides)
    return EstimateRequestRecord(**values)


def test_quantity_unit_pair_and_explicit_missingness() -> None:
    known = JobContext(quantity="10.0", unit=" SQFT ")
    assert known.quantity_status.value == "known"
    assert known.quantity_raw == "10.0"
    assert known.unit_raw == "SQFT"
    assert known.quantity_conversion_method == "identity"
    assert JobContext().quantity_status.value == "unknown"
    assert JobContext().unit == "unknown"
    assert JobContext(unit="not_applicable").quantity_status.value == "not_applicable"
    with pytest.raises(ValidationError, match="requires a controlled"):
        JobContext(quantity=10)
    with pytest.raises(ValidationError, match="quantity is required"):
        JobContext(unit="fixture")
    with pytest.raises(ValidationError):
        JobContext(quantity=float("inf"), unit="each")


def test_controlled_work_action_and_composition_vocabularies() -> None:
    context = JobContext(
        work_action="partial_replacement",
        cost_composition="subcontracted_full_scope",
    )
    assert context.work_action == "partial_replacement"
    assert context.cost_composition.value == "subcontracted_full_scope"
    with pytest.raises(ValidationError):
        JobContext(work_action="maybe_replace")
    with pytest.raises(ValidationError):
        JobContext(cost_composition="materials_probably")


def test_outcome_update_is_idempotent_audited_and_preserves_request_scope(
    tmp_path,
) -> None:
    store = EstimateRequestStore(tmp_path / "requests.csv")
    record = _record()
    store.append(record)
    update = EstimateOutcomeUpdate(
        estimate_request_id=record.estimate_request_id,
        outcome_update_id="update_fixture_001",
        actual_amount=2100.0,
        actual_source="final_paid_amount",
        final_outcome_date=date(2026, 2, 1),
        quantity=3,
        unit="fixture",
        work_action="full_replacement",
        cost_composition="subcontracted_full_scope",
        recorded_by="operator_fixture",
    )
    first = store.update_outcome(update)
    second = store.update_outcome(update)

    assert first["outcome_update_version"] == 1
    assert second["outcome_update_version"] == 1
    assert len(store.load_outcome_audit()) == 1
    row = store.load().iloc[0]
    assert row["quantity"] == 2.0
    assert row["unit"] == "fixture"
    assert row["work_action"] == "repair"
    assert row["outcome_quantity"] == 3.0
    assert row["reviewed_work_action"] == "full_replacement"
    assert row["outcome_provenance"] == "final_paid"
    assert row["outcome_status"] == "completed"
    assert row["censoring_reason"] == "completed"
    assert row["production_geography_weight"] == 0.0

    conflicting = update.model_copy(update={"actual_amount": 2200.0})
    with pytest.raises(ValueError, match="different payload"):
        store.update_outcome(conflicting)
    corrected = store.update_outcome(
        EstimateOutcomeUpdate(
            estimate_request_id=record.estimate_request_id,
            outcome_update_id="update_fixture_002",
            correction_reason="reviewed fixture correction",
        )
    )
    assert corrected["outcome_update_version"] == 2
    assert len(store.load_outcome_audit()) == 2
    assert store.load().iloc[0]["estimate_returned"] == 1000.0


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("canceled", "canceled"),
        ("not_performed", "not_performed"),
        ("lost_to_follow_up", "lost_to_follow_up"),
    ],
)
def test_terminal_censoring_states_remain_distinct(status: str, reason: str) -> None:
    update = EstimateOutcomeUpdate(
        estimate_request_id="er_fixture",
        outcome_status=status,
    )
    assert update.censoring_status.value == status
    assert update.censoring_reason.value == reason
    with pytest.raises(ValidationError):
        EstimateOutcomeUpdate(
            estimate_request_id="er_fixture",
            outcome_status=status,
            actual_amount=500,
            actual_source="invoice",
        )


def test_follow_up_queue_priority_is_transparent() -> None:
    frame = pd.DataFrame(
        [
            _record(
                estimate_request_id="er_completed_gap",
                outcome_status="completed",
                censoring_status="completed",
                interval_warning_status=True,
                property_id=None,
                project_id=None,
            ).model_dump(mode="json"),
            _record(
                estimate_request_id="er_closed",
                outcome_status="canceled",
                censoring_status="canceled",
                censoring_reason="canceled",
            ).model_dump(mode="json"),
        ]
    )
    queue = build_outcome_backlog(frame, as_of=date(2026, 3, 1))
    gap = queue[queue["estimate_request_id"].eq("er_completed_gap")].iloc[0]
    closed = queue[queue["estimate_request_id"].eq("er_closed")].iloc[0]
    assert gap["follow_up_type"] == "final_amount_follow_up"
    assert gap["priority"] == "urgent"
    assert "property linkage review" in gap["follow_up_reasons"]
    assert closed["follow_up_type"] == "none"
    assert not bool(closed["follow_up_needed"])


def test_prospective_table_metrics_and_tail_analyses_are_separate() -> None:
    frame = pd.DataFrame(
        [
            _record(
                estimate_request_id="er_scored",
                actual_amount=2200.0,
                actual_invoice_amount=2200.0,
                actual_source="final_paid_amount",
                actual_amount_type="final_paid_amount",
                outcome_status="completed",
                censoring_status="completed",
                censoring_reason="completed",
                final_outcome_date=date(2026, 2, 1),
                finalized_at=datetime(2026, 2, 1, tzinfo=UTC),
                outcome_id="out_scored",
                outcome_update_version=1,
            ).model_dump(mode="json")
        ]
    )
    scored = build_prospective_evaluation_table(frame)
    row = scored.iloc[0]
    assert row["signed_error"] == -1200.0
    assert row["absolute_error"] == 1200.0
    assert bool(row["underestimation"])
    assert bool(row["upper_interval_miss"])
    assert bool(row["fixed_training_upper_tail"])
    report = evaluate_prospective_pilot(frame)
    metrics = report["overall_metrics"]
    assert metrics["fixed_training_upper_tail_threshold"] == (
        FROZEN_TRAINING_P90_AMOUNT
    )
    assert metrics["fixed_training_upper_tail_underestimation_count"] == 1
    assert metrics["retrospective_realized_p90_n"] == 1
    assert metrics["mae_bootstrap_95"] is None
    assert report["prospective_results_are_descriptive"]
    assert "estimate_request_id" not in report["privacy_safe_case_audit"][0]


@pytest.mark.parametrize(
    "marker",
    [
        {"record_origin": "fixture"},
        {"is_fixture": True},
        {"is_synthetic": True},
        {"is_backfilled_prediction": True},
    ],
)
def test_fixture_synthetic_and_backfilled_predictions_never_satisfy_gate(
    marker,
) -> None:
    row = _record(
        actual_amount=1200.0,
        actual_invoice_amount=1200.0,
        actual_source="invoice",
        actual_amount_type="invoice",
        outcome_status="completed",
        censoring_status="completed",
        censoring_reason="completed",
        final_outcome_date=date(2026, 2, 1),
        **marker,
    ).model_dump(mode="json")
    assert not prospective_eligibility(pd.DataFrame([row])).iloc[0]


def test_fixture_cannot_enter_configured_real_store(tmp_path, monkeypatch) -> None:
    real_store = tmp_path / "real_requests.csv"
    monkeypatch.setattr(request_store_module, "DEFAULT_STORE_PATH", real_store)
    store = EstimateRequestStore(real_store)
    with pytest.raises(ValueError, match="cannot enter"):
        store.append(_record(is_fixture=True))
    assert not real_store.exists()


def test_aggregate_audits_and_readiness_reuse_adr_0014_gates() -> None:
    frame = pd.DataFrame([_record().model_dump(mode="json")])
    audit = feedback_lane_audit(frame)
    assert audit["total_estimate_requests"] == 1
    assert audit["eligible_prospective_outcomes"] == 0
    coverage = scope_intake_coverage(frame)
    assert coverage["overall"]["quantity_and_unit"]["coverage"] == 1.0
    linkage = property_project_linkage_audit(frame)
    assert linkage["identity_fields_used_by_production_model"] is False
    readiness = challenger_readiness_report(frame)
    assert readiness["status"] == "NOT_READY"
    assert readiness["outcome_completion"]["integrity_min_outcomes"] == 30
    assert readiness["outcome_completion"]["preliminary_min_outcomes"] == 100
    assert readiness["moratorium_lifted"] is False


def test_tracked_report_companions_suppress_identity_group_keys(tmp_path) -> None:
    row = _record(
        property_id="prop_private_fixture",
        project_id="proj_private_fixture",
        actual_amount=1200.0,
        actual_invoice_amount=1200.0,
        actual_source="invoice",
        actual_amount_type="invoice",
        outcome_status="completed",
        censoring_status="completed",
        censoring_reason="completed",
        final_outcome_date=date(2026, 2, 1),
    ).model_dump(mode="json")
    report_dir = tmp_path / "reports"
    generate_reports(
        pd.DataFrame([row]),
        report_dir=report_dir,
        as_of=date(2026, 3, 1),
    )
    combined = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(report_dir.iterdir())
    )
    assert "prop_private_fixture" not in combined
    assert "proj_private_fixture" not in combined
    prospective = json.loads(
        (report_dir / "prospective_performance.json").read_text(encoding="utf-8")
    )
    assert prospective["by_property"] == {"groups_suppressed": 1}
    assert prospective["by_project"] == {"groups_suppressed": 1}
    lifecycle = json.loads(
        (report_dir / "operational_feedback_lifecycle.json").read_text(
            encoding="utf-8"
        )
    )
    assert lifecycle["status"] == "NOT_READY"
    assert lifecycle["eligible_reviewed_final_paid"] == 0
    assert lifecycle["automatic_training_or_promotion"] is False
    assert lifecycle["private_identifiers_included"] is False
    audit = json.loads(
        (report_dir / "operational_feedback_lane_audit.json").read_text(
            encoding="utf-8"
        )
    )
    assert audit["governed_lifecycle_eligible_reviewed_final_paid"] == 0
    readiness = json.loads(
        (report_dir / "challenger_reevaluation_readiness.json").read_text(
            encoding="utf-8"
        )
    )
    assert readiness["governed_operational_feedback"]["status"] == "NOT_READY"


def test_governed_lifecycle_counts_flow_into_existing_aggregate_reports(
    tmp_path,
) -> None:
    as_of = date(2026, 8, 24)
    lifecycle = ReadOnlyOperationalFeedbackAdapter().aggregate_report(as_of=as_of)
    lifecycle["by_truth_stage"] = {
        "final_paid": 2,
        "invoice": 3,
        "project_outcome": 2,
    }
    lifecycle["by_censoring_state"] = {"open": 1, "completed": 2}
    lifecycle["by_compatibility"] = {"compatible": 0, "incompatible": 2}
    lifecycle["by_review_state"] = {"unreviewed": 2}
    lifecycle["by_anomaly_disposition"] = {"unreviewed": 2}
    report_dir = tmp_path / "reports"
    generate_reports(
        pd.DataFrame(),
        report_dir=report_dir,
        as_of=as_of,
        lifecycle_aggregate=lifecycle,
    )
    audit = json.loads(
        (report_dir / "operational_feedback_lane_audit.json").read_text(
            encoding="utf-8"
        )
    )
    queue = json.loads(
        (report_dir / "outcome_followup_queue.json").read_text(encoding="utf-8")
    )
    readiness = json.loads(
        (report_dir / "challenger_reevaluation_readiness.json").read_text(
            encoding="utf-8"
        )
    )
    assert audit["governed_lifecycle_final_paid_events"] == 2
    assert queue["governed_lifecycle_requests_awaiting_follow_up"] == 1
    assert readiness["governed_operational_feedback"]["status"] == "NOT_READY"

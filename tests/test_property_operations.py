from __future__ import annotations

from datetime import datetime, timezone

import pytest

from realbooks_cost_model.evaluation.property_operations import (
    BidMappingStatus,
    CompletionStatus,
    ContractorBidRecord,
    EvaluationObservation,
    FinalOutcomeRecord,
    NormalizedBidLine,
    OperationalLearningStore,
    PromotionCandidate,
    ProspectiveEstimateRecord,
    RecordOrigin,
    VarianceCause,
    benchmark_summaries,
    estimate_maturity,
    eligible_gate_counts,
    evaluate_promotion,
    grouped_performance,
    operational_gates,
    summarize_performance,
    transition_summaries,
)
from realbooks_cost_model.governance.property_product_contract import (
    version_differences,
    versions_for_estimate,
)
from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog


def _estimate():
    return calculate_property_estimate(
        PropertyEstimateInput(
            name="Prospective rehab", property_id="property-001", project_id="project-001",
            property_zip="34293", state="FL", finish_level="standard",
            inspection_completeness="partial", selected_contingency_rate=.15,
            scope_lines=[ScopeLineInput(
                scope_id="exterior__roof_tear_off", construction_subcategory=None,
                construction_confirmed=False, job_type="full_replacement", quantity=20,
                unit="sqft",
            )],
        ), catalog=load_scope_catalog(), median_price_table=None,
        now=datetime(2026, 8, 3, tzinfo=timezone.utc),
    )


def test_frozen_contract_is_carried_by_estimate_and_operational_record() -> None:
    estimate = _estimate()
    versions = versions_for_estimate(estimate)
    assert versions.calculation_policy_version == "scope-basket-calculation.v1"
    assert versions.taxonomy_version == "construction-taxonomy.v1.1"
    assert versions.catalog_version == estimate.catalog_version
    assert versions.median_artifact_version == "catalog-fallback.no-median-artifact"
    assert versions.contingency_policy_version == "transparent-contingency.v1"
    assert versions.application_version == "realbooks-property-estimator.v1.1"
    assert not version_differences(versions, versions.model_copy())
    record = ProspectiveEstimateRecord.from_estimate(estimate)
    assert record.scope_lines[0].construction_subcategory is None
    assert record.scope_lines[0].fallback_used == "static_catalog_prior"
    assert record.original_estimate_snapshot["final_planning_allowance"] == estimate.final_planning_allowance


def test_operational_capture_requires_stable_ids() -> None:
    estimate = _estimate().model_copy(update={"project_id": None})
    with pytest.raises(ValueError, match="property_id and project_id"):
        ProspectiveEstimateRecord.from_estimate(estimate)


def test_ambiguous_bid_remains_unmapped_and_store_is_append_only(tmp_path) -> None:
    estimate_record = ProspectiveEstimateRecord.from_estimate(_estimate())
    ambiguous = NormalizedBidLine(
        original_description="Roof plus unknown decking", amount=12000,
        mapping_confidence=0, mapping_status=BidMappingStatus.ambiguous_lump_sum,
    )
    with pytest.raises(ValueError, match="cannot be forced"):
        ambiguous.model_copy(update={"normalized_scope_id": "exterior__roof_tear_off"}).model_validate(
            {**ambiguous.model_dump(), "normalized_scope_id": "exterior__roof_tear_off"}
        )
    bid = ContractorBidRecord(
        operational_estimate_id=estimate_record.operational_estimate_id,
        contractor_identity_token="contractor-token-7", original_document_reference="bid-document-7",
        received_at=datetime.now(timezone.utc), lines=[ambiguous],
    )
    outcome = FinalOutcomeRecord(
        operational_estimate_id=estimate_record.operational_estimate_id,
        accepted_bid_id=bid.bid_id, final_invoice_amount=14000, final_paid_amount=14000,
        completion_status="completed", variance_cause=VarianceCause.scope_growth,
        completed_at=datetime.now(timezone.utc),
    )
    store = OperationalLearningStore(tmp_path / "operations.sqlite")
    store.append_estimate(estimate_record)
    store.append_bid(bid)
    store.append_outcome(outcome)
    assert store.get("estimate", estimate_record.operational_estimate_id)["original_estimate_snapshot"] == estimate_record.original_estimate_snapshot
    assert store.list("bid")[0]["lines"][0]["normalized_scope_id"] is None
    assert store.list("outcome")[0]["final_paid_amount"] == 14000
    with pytest.raises(Exception):
        store.append_estimate(estimate_record)


def test_performance_separates_scope_growth_and_computes_required_metrics() -> None:
    versions = versions_for_estimate(_estimate())
    rows = [
        EvaluationObservation(versions=versions, property_id="p1", project_id="j1", category="Roof", scope_id="roof", evidence_level="catalog_only", estimate_amount=100, catalog_amount=90, hierarchy_unconfirmed_amount=95, hierarchy_confirmed_amount=100, override_amount=105, bid_amount=110, final_amount=130, approved_scope_growth=20, low_amount=90, high_amount=120),
        EvaluationObservation(versions=versions, property_id="p2", project_id="j2", category="Roof", scope_id="roof", evidence_level="observed", estimate_amount=200, catalog_amount=180, hierarchy_unconfirmed_amount=190, hierarchy_confirmed_amount=200, override_amount=210, bid_amount=205, final_amount=200, low_amount=180, high_amount=220),
    ]
    result = summarize_performance(rows)
    assert result.median_absolute_error == 5
    assert result.weighted_absolute_percentage_error == pytest.approx(10 / 310)
    assert result.underestimation_rate == .5
    assert result.low_high_coverage == 1
    assert result.p95_absolute_error >= result.p90_absolute_error
    assert grouped_performance(rows, "evidence_level")["observed"].count == 1
    assert set(benchmark_summaries(rows)) == {
        "faster_freedom_catalog_only", "realbooks_hierarchy_without_confirmed_construction",
        "realbooks_hierarchy_confirmed_construction", "contractor_bid", "user_override",
    }
    transitions = transition_summaries(rows)
    assert set(transitions) == {"estimate_to_bid", "bid_to_final", "estimate_to_final"}
    assert transitions["estimate_to_bid"].count == 2
    unlike = rows[1].model_copy(update={
        "versions": versions.model_copy(update={"application_version": "other"})
    })
    with pytest.raises(ValueError, match="unlike product versions"):
        summarize_performance([rows[0], unlike])


def test_governance_gates_never_auto_promote_or_make_accuracy_claim() -> None:
    gates = {item.gate: item for item in operational_gates(complete_estimates=25, comparable_bid_projects=20, completed_properties=30, market_count=3)}
    assert gates["intake_validation"].passed
    assert gates["calibration_candidate"].passed
    assert not gates["accuracy_claim"].passed
    candidate = PromotionCandidate(
        comparable_scope_quantity=True, real_property_project_link=True,
        temporally_valid=True, accounting_ambiguity_resolved=True,
        independent_property_count=30, prospective_improvement_demonstrated=True,
    )
    decision = evaluate_promotion(candidate)
    assert decision.eligible_for_ray_review
    assert not decision.auto_promoted
    assert estimate_maturity("observed") == "observed"
    assert estimate_maturity("catalog_only", comparable_bid_count=1) == "bid-informed"
    assert estimate_maturity("observed", completed_outcome_count=30, calibrated=True) == "outcome-calibrated"


def test_gate_counts_exclude_demo_duplicates_zero_and_count_independent_ids() -> None:
    live = ProspectiveEstimateRecord.from_estimate(_estimate())
    demo = live.model_copy(update={
        "operational_estimate_id": "oe_demo", "property_id": "demo-property",
        "project_id": "demo-project", "record_origin": RecordOrigin.demo,
        "eligible_for_prospective_gates": False,
    })
    bid = ContractorBidRecord(
        operational_estimate_id=live.operational_estimate_id,
        contractor_identity_token="c1", original_document_reference="doc1",
        received_at=datetime.now(timezone.utc),
        lines=[NormalizedBidLine(original_description="Roof", amount=100,
            normalized_scope_id="exterior__roof_tear_off", mapping_confidence=1,
            mapping_status=BidMappingStatus.mapped)],
    )
    outcome = FinalOutcomeRecord(
        operational_estimate_id=live.operational_estimate_id,
        final_paid_amount=120, completion_status=CompletionStatus.completed,
        completed_at=datetime.now(timezone.utc), variance_cause=VarianceCause.pricing_error,
    )
    counts = eligible_gate_counts([live, demo], [bid], [outcome])
    assert counts.complete_estimates == 1
    assert counts.comparable_bid_projects == 1
    assert counts.completed_properties == 1


def test_store_rejects_duplicate_live_pair_and_cross_estimate_bid(tmp_path) -> None:
    store = OperationalLearningStore(tmp_path / "ops.sqlite")
    first = ProspectiveEstimateRecord.from_estimate(_estimate())
    store.append_estimate(first)
    duplicate = first.model_copy(update={"operational_estimate_id": "oe_duplicate"})
    with pytest.raises(ValueError, match="already exists"):
        store.append_estimate(duplicate)
    second = first.model_copy(update={
        "operational_estimate_id": "oe_second", "property_id": "property-002",
        "project_id": "project-002", "property_estimate_id": "pe_second",
    })
    store.append_estimate(second)
    bid = ContractorBidRecord(
        operational_estimate_id=first.operational_estimate_id,
        contractor_identity_token="c", original_document_reference="doc",
        received_at=datetime.now(timezone.utc),
        lines=[NormalizedBidLine(original_description="Roof", amount=100,
            normalized_scope_id="exterior__roof_tear_off", mapping_confidence=1,
            mapping_status=BidMappingStatus.mapped)],
    )
    store.append_bid(bid)
    with pytest.raises(ValueError, match="document lineage"):
        store.append_bid(bid.model_copy(update={"bid_id": "bid_duplicate"}))
    outcome = FinalOutcomeRecord(
        operational_estimate_id=second.operational_estimate_id,
        accepted_bid_id=bid.bid_id, final_paid_amount=100,
        completion_status=CompletionStatus.completed,
        completed_at=datetime.now(timezone.utc), variance_cause=VarianceCause.pricing_error,
    )
    with pytest.raises(ValueError, match="different"):
        store.append_outcome(outcome)

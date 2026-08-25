from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from realbooks_cost_model.evaluation.property_operations import (
    NO_SCOPE_ALIGNED_OUTCOMES,
    ApprovedContractRecord,
    BidCostCoverage,
    BidMappingStatus,
    ChangeOrderRecord,
    CompletionStatus,
    ContractorBidRecord,
    EvaluationObservation,
    FinalPaidEvidenceSource,
    FinalOutcomeRecord,
    FinalScopeOutcome,
    NormalizedBidLine,
    OperationalLearningStore,
    PromotionCandidate,
    ProspectiveEstimateRecord,
    RecordOrigin,
    ScopeAlignmentStatus,
    ScopeReconciliation,
    UserAdjustedBudgetRecord,
    VarianceCause,
    benchmark_summaries,
    build_evaluation_observation,
    estimate_maturity,
    eligible_gate_counts,
    evaluate_promotion,
    grouped_performance,
    operational_gates,
    prospective_property_scorecard,
    read_operational_store,
    standard_segmented_performance,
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


def _comparable_bid_line(estimate, *, amount: float = 100) -> NormalizedBidLine:
    line = estimate.scope_lines[0]
    return NormalizedBidLine(
        original_description=line.scope_id,
        amount=amount,
        normalized_scope_id=line.scope_id,
        quantity=line.quantity,
        unit=line.unit,
        labor_material_inclusion=BidCostCoverage.labor_and_material,
        mapping_confidence=1,
        mapping_status=BidMappingStatus.mapped,
    )


def _exact_outcome(
    estimate,
    *,
    final_paid: float,
    accepted_bid_id: str | None = None,
    completed_at: datetime | None = None,
    recorded_at: datetime | None = None,
) -> FinalOutcomeRecord:
    allocations = [
        final_paid * line.effective_allowance
        / sum(item.effective_allowance for item in estimate.scope_lines)
        for line in estimate.scope_lines
    ]
    completed_time = completed_at or datetime.now(timezone.utc)
    recorded_time = recorded_at or datetime.now(timezone.utc)
    return FinalOutcomeRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        accepted_bid_id=accepted_bid_id,
        final_paid_amount=final_paid,
        completion_status=CompletionStatus.completed,
        completed_at=completed_time,
        recorded_at=recorded_time,
        variance_cause=VarianceCause.pricing_error,
        final_paid_evidence_source=FinalPaidEvidenceSource.paid_invoice,
        final_paid_document_reference="paid-invoice-test",
        final_paid_document_sha256="a" * 64,
        final_quantities={line.line_id: line.quantity for line in estimate.scope_lines},
        scope_outcomes=[
            FinalScopeOutcome(
                scope_line_id=line.line_id,
                final_amount=allocation,
                final_quantity=line.quantity,
                unit=line.unit,
                accounting_ambiguity_resolved=True,
            )
            for line, allocation in zip(estimate.scope_lines, allocations, strict=True)
        ],
        scope_reconciliation=ScopeReconciliation(
            status=ScopeAlignmentStatus.exact_original_scope
        ),
    )


def _complete_primary_chain(
    estimate: ProspectiveEstimateRecord,
    *,
    budget_amount: float = 105,
    bid_amount: float = 110,
    contract_amount: float = 115,
    final_paid: float = 120,
) -> tuple[
    UserAdjustedBudgetRecord,
    ContractorBidRecord,
    ApprovedContractRecord,
    FinalOutcomeRecord,
]:
    """Build a deterministic, fully linked stage chain after estimate capture."""

    frozen = estimate.recorded_at
    budget = UserAdjustedBudgetRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        user_adjusted_budget_amount=budget_amount,
        adjusted_at=frozen + timedelta(minutes=1),
        recorded_at=frozen + timedelta(minutes=2),
    )
    bid = ContractorBidRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        contractor_identity_token="contractor-complete-chain",
        original_document_reference="bid-complete-chain",
        original_document_text="Recorded complete bid document",
        original_document_sha256="f" * 64,
        received_at=frozen + timedelta(minutes=3),
        recorded_at=frozen + timedelta(minutes=4),
        lines=[_comparable_bid_line(estimate, amount=bid_amount)],
    )
    contract = ApprovedContractRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        accepted_bid_id=bid.bid_id,
        approved_contract_amount=contract_amount,
        approved_at=frozen + timedelta(minutes=5),
        recorded_at=frozen + timedelta(minutes=6),
        original_document_reference="contract-complete-chain",
        scope_alignment_status=ScopeAlignmentStatus.exact_original_scope,
    )
    outcome = _exact_outcome(
        estimate,
        final_paid=final_paid,
        accepted_bid_id=bid.bid_id,
        completed_at=frozen + timedelta(minutes=7),
        recorded_at=frozen + timedelta(minutes=8),
    )
    return budget, bid, contract, outcome


def test_frozen_contract_is_carried_by_estimate_and_operational_record() -> None:
    estimate = _estimate()
    versions = versions_for_estimate(estimate)
    assert versions.calculation_policy_version == "scope-basket-calculation.v2"
    assert versions.taxonomy_version == "construction-taxonomy.v1.1"
    assert versions.catalog_version == estimate.catalog_version
    assert versions.median_artifact_version == "catalog-fallback.no-median-artifact"
    assert versions.contingency_policy_version == "transparent-contingency.v1"
    assert versions.application_version == "realbooks-property-estimator.v1.3"
    assert versions.schema_version == "property-estimate.v4"
    assert versions.pricing_policy_version == (
        "investor-prior-finish-and-market-guardrail.v1"
    )
    assert versions.finish_adjustment_policy_version == (
        "material-share-finish-adjustment.v1"
    )
    assert versions.geographic_policy_version == "geographic-precedence.v1"
    assert versions.market_benchmark_version == "rehab-scope-market-benchmarks.v1"
    assert not version_differences(versions, versions.model_copy())
    changed = versions.model_copy(update={"catalog_version": "changed-catalog"})
    assert version_differences(versions, changed) == {
        "catalog_version": (versions.catalog_version, "changed-catalog")
    }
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
        original_document_text="Recorded ambiguous bid document",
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
    assert result.mean_absolute_error == 5
    assert result.median_absolute_error == 5
    assert result.weighted_absolute_percentage_error == pytest.approx(10 / 310)
    assert result.mean_signed_bias_actual_minus_estimate == 5
    assert result.mean_signed_error == -5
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
    budget, bid, contract, outcome = _complete_primary_chain(live)
    counts = eligible_gate_counts(
        [live, demo],
        [bid],
        [outcome],
        budgets=[budget],
        contracts=[contract],
    )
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
    second_estimate = _estimate().model_copy(
        update={
            "property_estimate_id": "pe_second",
            "property_id": "property-002",
            "project_id": "project-002",
        }
    )
    second = ProspectiveEstimateRecord.from_estimate(second_estimate)
    store.append_estimate(second)
    bid = ContractorBidRecord(
        operational_estimate_id=first.operational_estimate_id,
        contractor_identity_token="c", original_document_reference="doc",
        original_document_text="Recorded bid document",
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


def test_budget_and_contract_stages_are_typed_and_append_only(tmp_path) -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    budget = UserAdjustedBudgetRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        user_adjusted_budget_amount=12_500,
        adjusted_at=datetime.now(timezone.utc),
        reason="Owner selected a round planning cap",
    )
    bid = ContractorBidRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        contractor_identity_token="contractor-8",
        original_document_reference="bid-8",
        original_document_text="Recorded bid document",
        received_at=datetime.now(timezone.utc),
        lines=[
            NormalizedBidLine(
                original_description="Roof",
                amount=13_000,
                normalized_scope_id="exterior__roof_tear_off",
                mapping_confidence=1,
                mapping_status=BidMappingStatus.mapped,
            )
        ],
    )
    contract = ApprovedContractRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        accepted_bid_id=bid.bid_id,
        approved_contract_amount=13_000,
        approved_at=datetime.now(timezone.utc),
        original_document_reference="contract-8",
        scope_alignment_status=ScopeAlignmentStatus.exact_original_scope,
    )
    store = OperationalLearningStore(tmp_path / "stages.sqlite")
    store.append_estimate(estimate)
    store.append_budget(budget)
    store.append_bid(bid)
    store.append_contract(contract)

    assert store.list("budget")[0]["user_adjusted_budget_amount"] == 12_500
    assert store.list("contract")[0]["approved_contract_amount"] == 13_000
    with pytest.raises(ValueError, match="budget already exists"):
        store.append_budget(budget.model_copy(update={"budget_id": "ub_duplicate"}))
    with pytest.raises(ValueError, match="contract already exists"):
        store.append_contract(
            contract.model_copy(update={"contract_id": "ct_duplicate"})
        )


def test_scope_alignment_requires_explicit_reconciliation_for_scope_growth() -> None:
    completed_time = datetime(2026, 8, 4, 12, tzinfo=timezone.utc)
    change = ChangeOrderRecord(
        amount=50,
        cause=VarianceCause.scope_growth,
        description="Added damaged decking outside original scope",
    )
    common = {
        "operational_estimate_id": "oe_scope",
        "final_paid_amount": 170,
        "completion_status": CompletionStatus.completed,
        "completed_at": completed_time,
        "recorded_at": completed_time + timedelta(minutes=2),
        "approved_change_orders": [change],
        "final_paid_evidence_source": FinalPaidEvidenceSource.paid_invoice,
        "final_paid_document_reference": "paid-invoice-scope",
        "final_paid_document_sha256": "b" * 64,
    }
    with pytest.raises(ValueError, match="require reviewed reconciliation"):
        FinalOutcomeRecord(
            **common,
            scope_reconciliation=ScopeReconciliation(
                status=ScopeAlignmentStatus.exact_original_scope
            ),
        )

    reconciled = FinalOutcomeRecord(
        **common,
        final_quantities={"line-roof": 20},
        scope_outcomes=[
            FinalScopeOutcome(
                scope_line_id="line-roof",
                final_amount=120,
                final_quantity=20,
                unit="sqft",
                accounting_ambiguity_resolved=True,
            )
        ],
        scope_reconciliation=ScopeReconciliation(
            status=ScopeAlignmentStatus.reviewed_reconciled,
            comparable_final_paid_amount=120,
            excluded_change_order_ids=[change.change_order_id],
            reconciliation_method="invoice line review against frozen scope IDs",
            reviewed_by_token="reviewer-1",
            reviewed_at=completed_time + timedelta(minutes=1),
        ),
    )
    assert reconciled.scope_aligned_final_amount == 120

    unreviewed = FinalOutcomeRecord(
        operational_estimate_id="oe_unreviewed",
        final_paid_amount=120,
        completion_status=CompletionStatus.completed,
        completed_at=datetime.now(timezone.utc),
    )
    assert unreviewed.scope_aligned_final_amount is None


def test_end_to_end_observation_and_scorecard_keep_stages_and_segments() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    original = float(estimate.original_estimate_snapshot["final_planning_allowance"])
    budget, bid, contract, outcome = _complete_primary_chain(
        estimate,
        budget_amount=original + 5,
        bid_amount=original + 10,
        contract_amount=original + 15,
        final_paid=original + 20,
    )
    observation = build_evaluation_observation(
        estimate, outcome, budget=budget, bid=bid, contract=contract
    )
    assert observation is not None
    assert observation.estimate_amount == original
    assert observation.user_adjusted_budget_amount == original + 5
    assert observation.bid_amount == original + 10
    assert observation.approved_contract_amount == original + 15
    assert observation.final_amount == original + 20
    assert observation.finish_level == "standard"
    assert observation.geography_segment.startswith("florida_county_zone:")
    assert set(standard_segmented_performance([observation])) == {
        "by_scope",
        "by_category",
        "by_finish_level",
        "by_evidence_level",
        "by_geography",
    }

    scorecard = prospective_property_scorecard(
        [estimate], [outcome], budgets=[budget], bids=[bid], contracts=[contract]
    )
    assert scorecard["eligible_scope_aligned_outcomes"] == 1
    metrics = scorecard["version_scorecards"][0]["overall_metrics"]
    assert metrics["mean_absolute_error"] == 20
    assert metrics["mean_signed_bias_actual_minus_estimate"] == 20
    assert set(scorecard["version_scorecards"][0]["stage_comparisons"]) >= {
        "user_adjusted_budget",
        "contractor_bid",
        "approved_contract",
    }
    transitions = scorecard["version_scorecards"][0]["transition_metrics"]
    assert set(transitions) == {
        "estimate_to_bid",
        "bid_to_final",
        "estimate_to_final",
    }
    assert transitions["estimate_to_bid"]["low_high_coverage"] is None


def test_primary_metrics_and_gates_require_every_prospective_stage() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    budget, bid, contract, outcome = _complete_primary_chain(estimate)

    missing_budget = prospective_property_scorecard(
        [estimate], [outcome], bids=[bid], contracts=[contract]
    )
    assert missing_budget["eligible_scope_aligned_outcomes"] == 0
    assert missing_budget["exclusions"] == {"missing_user_adjusted_budget": 1}

    missing_bid = prospective_property_scorecard(
        [estimate], [outcome], budgets=[budget], contracts=[contract]
    )
    assert missing_bid["exclusions"] == {"accepted_bid_not_found": 1}

    missing_contract = prospective_property_scorecard(
        [estimate], [outcome], budgets=[budget], bids=[bid]
    )
    assert missing_contract["exclusions"] == {"missing_approved_contract": 1}

    incomplete_counts = eligible_gate_counts(
        [estimate], [bid], [outcome]
    )
    assert incomplete_counts.comparable_bid_projects == 0
    assert incomplete_counts.completed_properties == 0

    complete_counts = eligible_gate_counts(
        [estimate],
        [bid],
        [outcome],
        budgets=[budget],
        contracts=[contract],
    )
    assert complete_counts.comparable_bid_projects == 1
    assert complete_counts.completed_properties == 1


@pytest.mark.parametrize("cause", [VarianceCause.mixed, VarianceCause.unresolved])
def test_reviewed_final_excludes_uncertain_changes_and_reconciles_each_line(
    cause,
) -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    budget, bid, contract, outcome = _complete_primary_chain(estimate)
    line = estimate.scope_lines[0]
    frozen = estimate.recorded_at
    change = ChangeOrderRecord(
        amount=50,
        cause=cause,
        description="Change cannot be proven to be original-scope pricing",
    )
    common = {
        "operational_estimate_id": estimate.operational_estimate_id,
        "accepted_bid_id": bid.bid_id,
        "approved_change_orders": [change],
        "final_paid_amount": 170,
        "completion_status": CompletionStatus.completed,
        "completed_at": frozen + timedelta(minutes=7),
        "recorded_at": frozen + timedelta(minutes=9),
        "variance_cause": cause,
        "final_paid_evidence_source": FinalPaidEvidenceSource.paid_invoice,
        "final_paid_document_reference": "paid-reviewed-final",
        "final_paid_document_sha256": "b" * 64,
        "final_quantities": {line.line_id: line.quantity},
        "scope_outcomes": [
            FinalScopeOutcome(
                scope_line_id=line.line_id,
                final_amount=120,
                final_quantity=line.quantity,
                unit=line.unit,
                accounting_ambiguity_resolved=True,
                mapping_confidence=1,
            )
        ],
    }
    reconciliation = {
        "status": ScopeAlignmentStatus.reviewed_reconciled,
        "comparable_final_paid_amount": 120,
        "reconciliation_method": "line allocation against the frozen scope",
        "reviewed_by_token": "reviewer-reviewed-final",
        "reviewed_at": frozen + timedelta(minutes=8),
    }
    with pytest.raises(ValueError, match="exclude every approved non-pricing"):
        FinalOutcomeRecord(
            **common,
            scope_reconciliation=ScopeReconciliation(**reconciliation),
        )

    with pytest.raises(ValueError, match="paid total minus excluded"):
        FinalOutcomeRecord(
            **{
                **common,
                "scope_outcomes": [
                    common["scope_outcomes"][0].model_copy(
                        update={"final_amount": 119}
                    )
                ],
            },
            scope_reconciliation=ScopeReconciliation(
                **{
                    **reconciliation,
                    "comparable_final_paid_amount": 119,
                },
                excluded_change_order_ids=[change.change_order_id],
            ),
        )

    outcome = FinalOutcomeRecord(
        **common,
        scope_reconciliation=ScopeReconciliation(
            **reconciliation,
            excluded_change_order_ids=[change.change_order_id],
        ),
    )
    observation = build_evaluation_observation(
        estimate,
        outcome,
        budget=budget,
        bid=bid,
        contract=contract,
    )
    assert observation is not None
    assert observation.final_amount == 120

    quantity_mismatch = outcome.model_copy(
        update={
            "final_quantities": {line.line_id: line.quantity + 1},
            "scope_outcomes": [
                outcome.scope_outcomes[0].model_copy(
                    update={"final_quantity": line.quantity + 1}
                )
            ],
        }
    )
    assert build_evaluation_observation(
        estimate,
        quantity_mismatch,
        budget=budget,
        bid=bid,
        contract=contract,
    ) is None


def test_scorecard_is_version_separated_and_empty_state_is_honest() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    unreviewed = FinalOutcomeRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        final_paid_amount=100,
        completion_status=CompletionStatus.completed,
        completed_at=datetime.now(timezone.utc),
    )
    empty = prospective_property_scorecard([estimate], [unreviewed])
    assert empty["status"] == NO_SCOPE_ALIGNED_OUTCOMES
    assert empty["version_scorecards"] == []
    assert empty["exclusions"] == {"scope_alignment:unreviewed": 1}

    second_base = _estimate().model_copy(
        update={
            "property_estimate_id": "pe_second_version",
            "property_id": "property-second-version",
            "project_id": "project-second-version",
            "application_version": "candidate.v2",
        }
    )
    second = ProspectiveEstimateRecord.from_estimate(second_base)
    chains = [_complete_primary_chain(item, final_paid=100) for item in (estimate, second)]
    report = prospective_property_scorecard(
        [estimate, second],
        [chain[3] for chain in chains],
        budgets=[chain[0] for chain in chains],
        bids=[chain[1] for chain in chains],
        contracts=[chain[2] for chain in chains],
    )
    assert len(report["version_scorecards"]) == 2


def test_contract_reconciliation_and_bid_scope_coverage_are_conservative() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    with pytest.raises(ValueError, match="only reviewed reconciled"):
        ApprovedContractRecord(
            operational_estimate_id=estimate.operational_estimate_id,
            approved_contract_amount=120,
            approved_at=datetime.now(timezone.utc),
            original_document_reference="contract-invalid",
            scope_alignment_status=ScopeAlignmentStatus.exact_original_scope,
            reconciled_original_scope_contract_amount=110,
        )

    multi_base = calculate_property_estimate(
        PropertyEstimateInput(
            name="Multi-scope prospective rehab",
            property_id="property-multi",
            project_id="project-multi",
            property_zip="34293",
            state="FL",
            finish_level="standard",
            inspection_completeness="partial",
            selected_contingency_rate=.15,
            scope_lines=[
                ScopeLineInput(
                    scope_id="exterior__roof_tear_off",
                    job_type="full_replacement",
                    quantity=20,
                    unit="sqft",
                ),
                ScopeLineInput(
                    scope_id="paint__ceilings_walls_doors_trim",
                    job_type="maintenance",
                    quantity=100,
                    unit="sqft",
                ),
            ],
        ),
        catalog=load_scope_catalog(),
        median_price_table=None,
        now=datetime(2026, 8, 3, tzinfo=timezone.utc),
    )
    multi_scope = ProspectiveEstimateRecord.from_estimate(multi_base)
    frozen = multi_scope.recorded_at
    budget = UserAdjustedBudgetRecord(
        operational_estimate_id=multi_scope.operational_estimate_id,
        user_adjusted_budget_amount=100,
        adjusted_at=frozen + timedelta(minutes=1),
        recorded_at=frozen + timedelta(minutes=2),
    )
    partial_bid = ContractorBidRecord(
        operational_estimate_id=multi_scope.operational_estimate_id,
        contractor_identity_token="partial-bidder",
        original_document_reference="partial-bid",
        original_document_text="Recorded bid document",
        received_at=frozen + timedelta(minutes=3),
        recorded_at=frozen + timedelta(minutes=4),
        lines=[
            NormalizedBidLine(
                original_description="Roof only",
                amount=100,
                normalized_scope_id=estimate.scope_lines[0].scope_id,
                mapping_confidence=1,
                mapping_status=BidMappingStatus.mapped,
            )
        ],
    )
    contract = ApprovedContractRecord(
        operational_estimate_id=multi_scope.operational_estimate_id,
        accepted_bid_id=partial_bid.bid_id,
        approved_contract_amount=110,
        approved_at=frozen + timedelta(minutes=5),
        recorded_at=frozen + timedelta(minutes=6),
        original_document_reference="partial-contract",
        scope_alignment_status=ScopeAlignmentStatus.exact_original_scope,
    )
    outcome = _exact_outcome(
        multi_scope,
        final_paid=120,
        accepted_bid_id=partial_bid.bid_id,
        completed_at=frozen + timedelta(minutes=7),
        recorded_at=frozen + timedelta(minutes=8),
    )
    observation = build_evaluation_observation(
        multi_scope,
        outcome,
        budget=budget,
        bid=partial_bid,
        contract=contract,
    )
    assert observation is None
    counts = eligible_gate_counts(
        [multi_scope],
        [partial_bid],
        [outcome],
        budgets=[budget],
        contracts=[contract],
    )
    assert counts.comparable_bid_projects == 0


@pytest.mark.parametrize("cause", [VarianceCause.mixed, VarianceCause.unresolved])
def test_exact_scope_rejects_change_orders_that_can_conceal_growth(cause) -> None:
    with pytest.raises(ValueError, match="non-pricing change orders"):
        FinalOutcomeRecord(
            operational_estimate_id="oe_mixed_change",
            final_paid_amount=150,
            completion_status=CompletionStatus.completed,
            completed_at=datetime.now(timezone.utc),
            final_paid_evidence_source=FinalPaidEvidenceSource.paid_invoice,
            final_paid_document_reference="paid-invoice-change",
            final_paid_document_sha256="c" * 64,
            approved_change_orders=[
                ChangeOrderRecord(
                    amount=50,
                    cause=cause,
                    description="Change not proven to be original-scope pricing only",
                )
            ],
            scope_reconciliation=ScopeReconciliation(
                status=ScopeAlignmentStatus.exact_original_scope
            ),
        )


def test_exact_scope_requires_line_amount_quantity_and_unit_proof() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    budget, bid, contract, exact = _complete_primary_chain(estimate)
    frozen = estimate.recorded_at
    incomplete = FinalOutcomeRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        accepted_bid_id=bid.bid_id,
        final_paid_amount=120,
        completion_status=CompletionStatus.completed,
        completed_at=frozen + timedelta(minutes=7),
        recorded_at=frozen + timedelta(minutes=8),
        variance_cause=VarianceCause.pricing_error,
        final_paid_evidence_source=FinalPaidEvidenceSource.paid_invoice,
        final_paid_document_reference="paid-invoice-incomplete",
        final_paid_document_sha256="d" * 64,
        scope_reconciliation=ScopeReconciliation(
            status=ScopeAlignmentStatus.exact_original_scope
        ),
    )
    assert build_evaluation_observation(
        estimate,
        incomplete,
        budget=budget,
        bid=bid,
        contract=contract,
    ) is None
    counts = eligible_gate_counts(
        [estimate],
        [bid],
        [incomplete],
        budgets=[budget],
        contracts=[contract],
    )
    assert counts.completed_properties == 0

    mismatched = exact.model_copy(
        update={
            "final_quantities": {
                estimate.scope_lines[0].line_id: estimate.scope_lines[0].quantity + 1
            }
        }
    )
    assert build_evaluation_observation(
        estimate,
        mismatched,
        budget=budget,
        bid=bid,
        contract=contract,
    ) is None


def test_store_rejects_retrospective_events_and_copy_bypass(tmp_path) -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    store = OperationalLearningStore(tmp_path / "temporal.sqlite")
    store.append_estimate(estimate)
    before_freeze = estimate.recorded_at - timedelta(seconds=1)
    with pytest.raises(ValueError, match="predates the frozen estimate"):
        store.append_budget(
            UserAdjustedBudgetRecord(
                operational_estimate_id=estimate.operational_estimate_id,
                user_adjusted_budget_amount=100,
                adjusted_at=before_freeze,
                recorded_at=estimate.recorded_at,
            )
        )
    corrupt = estimate.model_copy(update={"property_id": "other-property"})
    with pytest.raises(ValueError, match="snapshot property/project lineage"):
        OperationalLearningStore(tmp_path / "copy.sqlite").append_estimate(corrupt)


def test_stage_chronology_uses_recorded_and_reviewed_times(tmp_path) -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    budget, bid, contract, outcome = _complete_primary_chain(estimate)
    retroactive_bid = bid.model_copy(
        update={
            "received_at": budget.recorded_at - timedelta(seconds=1),
            "recorded_at": budget.recorded_at + timedelta(seconds=1),
        }
    )
    with pytest.raises(ValueError, match="predates the recorded user-adjusted budget"):
        build_evaluation_observation(
            estimate,
            outcome,
            budget=budget,
            bid=retroactive_bid,
            contract=contract,
        )

    completed_at = estimate.recorded_at + timedelta(minutes=7)
    with pytest.raises(ValueError, match="predates project completion"):
        FinalOutcomeRecord(
            operational_estimate_id=estimate.operational_estimate_id,
            accepted_bid_id=bid.bid_id,
            final_paid_amount=120,
            completion_status=CompletionStatus.completed,
            completed_at=completed_at,
            recorded_at=completed_at + timedelta(minutes=2),
            variance_cause=VarianceCause.scope_growth,
            final_paid_evidence_source=FinalPaidEvidenceSource.paid_invoice,
            final_paid_document_reference="paid-chronology",
            final_paid_document_sha256="c" * 64,
            final_quantities={estimate.scope_lines[0].line_id: 20},
            scope_outcomes=[
                FinalScopeOutcome(
                    scope_line_id=estimate.scope_lines[0].line_id,
                    final_amount=120,
                    final_quantity=20,
                    unit="sqft",
                    accounting_ambiguity_resolved=True,
                )
            ],
            scope_reconciliation=ScopeReconciliation(
                status=ScopeAlignmentStatus.reviewed_reconciled,
                comparable_final_paid_amount=120,
                reconciliation_method="frozen-line review",
                reviewed_by_token="reviewer-chronology",
                reviewed_at=completed_at - timedelta(seconds=1),
            ),
        )

    store = OperationalLearningStore(tmp_path / "stage-order.sqlite")
    store.append_estimate(estimate)
    store.append_budget(budget)
    store.append_bid(bid)
    early_contract = contract.model_copy(
        update={
            "approved_at": bid.recorded_at - timedelta(seconds=1),
            "recorded_at": bid.recorded_at + timedelta(seconds=1),
        }
    )
    with pytest.raises(ValueError, match="predates its accepted bid"):
        store.append_contract(early_contract)


def test_stage_interval_coverage_is_only_reported_for_estimator() -> None:
    versions = versions_for_estimate(_estimate())
    row = EvaluationObservation(
        versions=versions,
        property_id="p",
        project_id="j",
        estimate_amount=100,
        bid_amount=110,
        final_amount=120,
        low_amount=90,
        high_amount=130,
    )
    assert summarize_performance([row]).low_high_coverage == 1
    assert summarize_performance([row], amount_field="bid_amount").low_high_coverage is None


def test_scorecard_separates_system_amount_from_manual_override() -> None:
    base = calculate_property_estimate(
        PropertyEstimateInput(
            name="Overridden prospective rehab",
            property_id="property-override",
            project_id="project-override",
            property_zip="34293",
            state="FL",
            inspection_completeness="partial",
            selected_contingency_rate=0.10,
            scope_lines=[
                ScopeLineInput(
                    scope_id="kitchen__full_replacement",
                    quantity=1,
                    unit="job",
                    manual_override_amount=9000,
                    manual_override_reason="local underwriting review",
                )
            ],
        ),
        catalog=load_scope_catalog(),
        median_price_table=None,
        now=datetime(2026, 8, 13, tzinfo=timezone.utc),
    )
    estimate = ProspectiveEstimateRecord.from_estimate(base)
    budget, bid, contract, outcome = _complete_primary_chain(
        estimate,
        budget_amount=9900,
        bid_amount=10_000,
        contract_amount=10_000,
        final_paid=10_000,
    )

    observation = build_evaluation_observation(
        estimate,
        outcome,
        budget=budget,
        bid=bid,
        contract=contract,
    )

    assert observation is not None
    assert observation.system_before_user_override_amount == 8800
    assert observation.override_amount == 9900
    assert observation.override_delta_after_contingency_amount == 1100
    summaries = benchmark_summaries([observation])
    assert summaries["system_before_user_override"].mean_absolute_error == 1200
    assert summaries["user_override"].mean_absolute_error == 100


def test_system_before_override_metric_covers_mixed_cohort() -> None:
    versions = versions_for_estimate(_estimate())
    rows = [
        EvaluationObservation(
            versions=versions,
            property_id="plain",
            project_id="plain-project",
            estimate_amount=100,
            system_before_user_override_amount=100,
            final_amount=110,
        ),
        EvaluationObservation(
            versions=versions,
            property_id="overridden",
            project_id="overridden-project",
            estimate_amount=120,
            system_before_user_override_amount=90,
            override_amount=120,
            override_delta_after_contingency_amount=30,
            final_amount=125,
        ),
    ]

    summaries = benchmark_summaries(rows)

    assert summaries["system_before_user_override"].count == 2
    assert summaries["user_override"].count == 1


def test_prospective_capture_rejects_override_recorded_after_freeze() -> None:
    estimate = _estimate()
    line = estimate.scope_lines[0]
    line.manual_override = line.manual_override or None
    line.manual_override_amount = line.effective_scope_allowance
    from realbooks_cost_model.pricing.property_estimator import ManualOverride

    line.manual_override = ManualOverride(
        original_resolved_amount=line.resolved_median_allowance,
        override_amount=line.effective_scope_allowance,
        reason="retrospective edit",
        recorded_at=estimate.updated_at + timedelta(days=30),
    )
    with pytest.raises(ValueError, match="recorded after the prospective freeze"):
        ProspectiveEstimateRecord.from_estimate(estimate)


def test_read_only_store_reader_does_not_stamp_or_mutate(tmp_path) -> None:
    path = tmp_path / "read-only.sqlite"
    store = OperationalLearningStore(path)
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    store.append_estimate(estimate)
    before = path.read_bytes()
    rows = read_operational_store(path)
    after = path.read_bytes()
    assert rows["estimate"][0]["operational_estimate_id"] == estimate.operational_estimate_id
    assert before == after


@pytest.mark.parametrize("legacy_version", [3, 4])
def test_legacy_operational_store_is_not_silently_stamped(
    tmp_path, legacy_version
) -> None:
    path = tmp_path / f"legacy-v{legacy_version}.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE operational_schema_migrations("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO operational_schema_migrations VALUES (?, '2026-08-12')",
            (legacy_version,),
        )
    before = path.read_bytes()
    with pytest.raises(ValueError, match="cannot be silently upgraded"):
        OperationalLearningStore(path)
    assert path.read_bytes() == before


def test_unversioned_nonempty_operational_store_is_not_silently_stamped(
    tmp_path,
) -> None:
    path = tmp_path / "legacy-unversioned.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE operational_estimates(record_id TEXT PRIMARY KEY)"
        )
        connection.execute("INSERT INTO operational_estimates VALUES ('legacy')")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="nonempty operational store has no schema"):
        OperationalLearningStore(path)
    assert path.read_bytes() == before


def test_store_has_database_level_property_project_uniqueness(tmp_path) -> None:
    path = tmp_path / "unique-project.sqlite"
    store = OperationalLearningStore(path)
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    store.append_estimate(estimate)

    with sqlite3.connect(path) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO operational_estimates "
            "(record_id, project_id, property_id, recorded_at, payload_json) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "concurrent_duplicate",
                estimate.project_id,
                estimate.property_id,
                estimate.recorded_at.isoformat(),
                "{}",
            ),
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"original_description": "bad", "amount": float("inf"),
         "mapping_confidence": 1, "mapping_status": BidMappingStatus.unmapped},
        {"original_description": "bad", "amount": 1,
         "mapping_confidence": float("nan"), "mapping_status": BidMappingStatus.unmapped},
    ],
)
def test_nonfinite_bid_values_are_rejected(payload) -> None:
    with pytest.raises(ValueError):
        NormalizedBidLine.model_validate(payload)


def test_comparable_bid_requires_immutable_document_hash() -> None:
    estimate = ProspectiveEstimateRecord.from_estimate(_estimate())
    bid = ContractorBidRecord(
        operational_estimate_id=estimate.operational_estimate_id,
        contractor_identity_token="contractor-no-hash",
        original_document_reference="bid-no-hash",
        original_document_text="preserved but not yet hash-stamped",
        received_at=datetime.now(timezone.utc),
        lines=[_comparable_bid_line(estimate)],
    )
    counts = eligible_gate_counts([estimate], [bid], [])
    assert counts.comparable_bid_projects == 0

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from realbooks_cost_model.evaluation.operational_feedback import (
    AdapterMode,
    AnomalyReviewDecision,
    EvidenceReview,
    FeedbackAmountBasis,
    FeedbackEvent,
    FeedbackLineAllocation,
    FeedbackOutcomeStatus,
    FeedbackScopeBinding,
    FinancialComponent,
    ImmutableEstimateBinding,
    LocalPrivateOperationalFeedbackAdapter,
    ReadOnlyOperationalFeedbackAdapter,
    ReviewDisposition,
    read_operational_feedback_aggregate,
    frozen_request_inputs,
    load_operational_feedback_authority,
    select_operational_feedback_adapter,
    validate_privacy_safe_aggregate,
)
from realbooks_cost_model.evaluation.property_operations import (
    ProspectiveEstimateRecord,
)
from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimate,
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog


UTC = timezone.utc
STAMP = datetime(2026, 8, 23, 12, tzinfo=UTC)
HASHES = {
    name: sha256(name.encode("utf-8")).hexdigest()
    for name in (
        "model",
        "policy",
        "release",
        "evaluation",
        "mapping",
        "normalization",
        "geography",
        "output",
        "source",
    )
}


def _estimate_record(
    *, request_override: bool = False, multi_line: bool = False
) -> ProspectiveEstimateRecord:
    scope_lines = [
        ScopeLineInput(
            line_id="line-roof-001",
            scope_id="exterior__roof_tear_off",
            job_type="full_replacement",
            quantity=20,
            unit="sqft",
            manual_override_amount=(120 if request_override else None),
            manual_override_reason=(
                "Request-time operator adjustment."
                if request_override
                else None
            ),
        )
    ]
    if multi_line:
        scope_lines.append(
            ScopeLineInput(
                line_id="line-paint-001",
                scope_id="paint__ceilings_walls",
                quantity=100,
                unit="sqft",
            )
        )
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            name="Feedback lifecycle fixture",
            property_id="property-private-001",
            project_id="project-private-001",
            property_zip="34293",
            state="FL",
            finish_level="standard",
            inspection_completeness="partial",
            selected_contingency_rate=0.15,
            scope_lines=scope_lines,
        ),
        catalog=load_scope_catalog(),
        median_price_table=None,
        now=STAMP,
    )
    return ProspectiveEstimateRecord.from_estimate(estimate).model_copy(
        update={"recorded_at": STAMP}
    )


def _binding(
    *,
    tenant_id: str = "tenant-private-001",
    estimate: ProspectiveEstimateRecord | None = None,
    user_entered_amount: float | None = None,
) -> ImmutableEstimateBinding:
    estimate = estimate or _estimate_record()
    frozen = PropertyEstimate.model_validate(estimate.original_estimate_snapshot)
    model_amount = sum(
        (
            line.manual_override.original_resolved_amount
            if line.manual_override is not None
            else line.effective_scope_allowance
        )
        * (1 + line.contingency_rate)
        for line in frozen.scope_lines
    )
    catalog = load_scope_catalog()
    authority = load_operational_feedback_authority()
    return ImmutableEstimateBinding.capture(
        tenant_id=tenant_id,
        account_id="account-private-001",
        request_id="request-001",
        calculation_id="calculation-001",
        estimate=estimate,
        request_inputs=frozen_request_inputs(estimate),
        serving_mode="governed_recommendation",
        result_status="candidate_only",
        model_amount=model_amount,
        served_amount=frozen.final_planning_allowance,
        user_entered_amount=user_entered_amount,
        scopes=[
            FeedbackScopeBinding(
                line_id=line.line_id,
                scope_id=line.scope_id,
                variant=catalog.get(line.scope_id).operation,
                action=catalog.get(line.scope_id).work_action,
                quantity=line.quantity,
                unit=line.unit,
                grain="scope_line",
                component=FinancialComponent(
                    catalog.get(line.scope_id).cost_composition
                ),
                amount_basis=FeedbackAmountBasis.original_scope_line,
            )
            for line in estimate.scope_lines
        ],
        artifact_bindings=authority.artifact_bindings,
        market_basis_id="FL:state",
        time_normalization_basis="nominal_at_estimate_time",
        currency="USD",
        trust_label="candidate",
        head_role="candidate",
        head_class="descriptive",
        head_decision="not_promoted",
        head_blockers=["NO_ELIGIBLE_PRODUCTION_HEAD"],
        component_eligible=False,
        assumptions=["research fixture"],
        privacy_classification="private_operational",
        created_at=STAMP,
    )


def _adapter(
    path: Path,
    *,
    tenant_id: str = "tenant-private-001",
    account_id: str | None = "account-private-001",
) -> LocalPrivateOperationalFeedbackAdapter:
    return LocalPrivateOperationalFeedbackAdapter(
        path,
        tenant_id=tenant_id,
        account_id=account_id,
        authority=load_operational_feedback_authority(),
    )


def _event(
    event_id: str,
    event_type: str,
    stream_version: int,
    effective_at: datetime,
    *,
    amount: float | None,
    amount_basis: FeedbackAmountBasis,
    related_event_id: str | None = None,
    document_id: str | None = None,
    document_hash: str | None = None,
    supersedes_event_id: str | None = None,
    outcome_status: FeedbackOutcomeStatus | None = None,
    original_scope_price_change_amount: float = 0,
    scope_growth_amount: float = 0,
    quantity_growth_amount: float = 0,
    original_scope_allocations: list[FeedbackLineAllocation] | None = None,
    quantity: float | None = None,
    binding: ImmutableEstimateBinding | None = None,
    is_synthetic: bool = False,
) -> FeedbackEvent:
    binding = binding or _binding()
    scope = binding.scopes[0]
    return FeedbackEvent(
        event_id=event_id,
        event_type=event_type,
        stream_version=stream_version,
        estimate_id=binding.estimate.operational_estimate_id,
        estimate_snapshot_version=binding.snapshot_version,
        estimate_fingerprint=binding.fingerprint_sha256,
        tenant_id=binding.tenant_id,
        account_id=binding.account_id,
        property_id=binding.estimate.property_id,
        project_id=binding.estimate.project_id,
        calculation_id=binding.calculation_id,
        line_id=scope.line_id,
        scope_id=scope.scope_id,
        variant=scope.variant,
        action=scope.action,
        grain=scope.grain,
        component=scope.component,
        amount=amount,
        currency="USD",
        amount_basis=amount_basis,
        original_scope_allocations=original_scope_allocations or [],
        quantity=scope.quantity if quantity is None else quantity,
        unit=scope.unit,
        market_basis_id=binding.market_basis_id,
        time_normalization_basis=binding.time_normalization_basis,
        effective_at=effective_at,
        recorded_at=effective_at + timedelta(minutes=1),
        related_event_id=related_event_id,
        document_id=document_id,
        document_reference=(f"private://{document_id}" if document_id else None),
        document_sha256=document_hash,
        supersedes_event_id=supersedes_event_id,
        outcome_status=outcome_status,
        rationale=("Operator preference." if event_type == "user_override" else None),
        original_scope_price_change_amount=original_scope_price_change_amount,
        scope_growth_amount=scope_growth_amount,
        quantity_growth_amount=quantity_growth_amount,
        is_synthetic=is_synthetic,
    )


def _append_full_chain(
    adapter: LocalPrivateOperationalFeedbackAdapter,
    *,
    final_paid: float = 1700,
    binding: ImmutableEstimateBinding | None = None,
    is_synthetic: bool = False,
    change_basis: FeedbackAmountBasis = (
        FeedbackAmountBasis.original_scope_price_change
    ),
    change_quantity: float | None = None,
    include_outcome: bool = True,
) -> list[FeedbackEvent]:
    binding = binding or _binding()
    adapter.append_estimate(binding, expected_version=0)
    change_amount = 300.0
    contract_amount = final_paid - change_amount
    if contract_amount <= 0:
        raise ValueError("fixture final must exceed its change order")
    has_growth = change_basis in {
        FeedbackAmountBasis.scope_growth,
        FeedbackAmountBasis.quantity_growth,
    }
    multi_line = len(binding.scopes) > 1

    def allocate(total: float) -> list[FeedbackLineAllocation]:
        share = total / len(binding.scopes)
        amounts = [share for _ in binding.scopes]
        amounts[-1] = total - sum(amounts[:-1])
        return [
            FeedbackLineAllocation(
                line_id=scope.line_id,
                scope_id=scope.scope_id,
                variant=scope.variant,
                action=scope.action,
                grain="scope_line",
                component=scope.component,
                quantity=scope.quantity,
                unit=scope.unit,
                original_scope_amount=amount,
            )
            for scope, amount in zip(binding.scopes, amounts, strict=True)
        ]

    quote_allocations = allocate(1250)
    contract_allocations = allocate(contract_amount)
    final_allocations = [
        item.model_copy(
            update={
                "original_scope_amount": (
                    item.original_scope_amount
                    + (
                        change_amount
                        if index == 0
                        and change_basis
                        == FeedbackAmountBasis.original_scope_price_change
                        else 0
                    )
                )
            }
        )
        for index, item in enumerate(contract_allocations)
    ]
    line_or_total_basis = (
        FeedbackAmountBasis.original_scope_total
        if multi_line
        else FeedbackAmountBasis.original_scope_line
    )
    specs = [
        (
            "ev-override",
            "user_override",
            1,
            1100,
            FeedbackAmountBasis.original_scope_line,
            None,
            None,
        ),
        (
            "ev-quote",
            "contractor_quote",
            2,
            1250,
            line_or_total_basis,
            None,
            "doc-quote",
        ),
        (
            "ev-bid",
            "accepted_bid",
            3,
            1250,
            line_or_total_basis,
            "ev-quote",
            "doc-quote",
        ),
        (
            "ev-contract",
            "approved_contract",
            4,
            contract_amount,
            line_or_total_basis,
            "ev-bid",
            "doc-contract",
        ),
        (
            "ev-change",
            "approved_change_order",
            5,
            change_amount,
            change_basis,
            "ev-contract",
            "doc-change",
        ),
        (
            "ev-invoice",
            "invoice",
            6,
            final_paid,
            (
                FeedbackAmountBasis.reconciled_total
                if has_growth
                else line_or_total_basis
            ),
            "ev-contract",
            "doc-invoice",
        ),
        (
            "ev-payment",
            "receipt_payment",
            7,
            final_paid,
            FeedbackAmountBasis.incremental_payment,
            "ev-invoice",
            "doc-payment",
        ),
        (
            "ev-final",
            "final_paid",
            8,
            final_paid,
            (
                FeedbackAmountBasis.reconciled_total
                if has_growth
                else line_or_total_basis
            ),
            "ev-invoice",
            "doc-final",
        ),
        (
            "ev-completed",
            "project_outcome",
            9,
            None,
            FeedbackAmountBasis.status_only,
            None,
            None,
        ),
    ]
    if not include_outcome:
        specs.pop()
    events: list[FeedbackEvent] = []
    for event_id, event_type, version, amount, basis, related, document in specs:
        event = _event(
            event_id,
            event_type,
            version,
            STAMP + timedelta(hours=version),
            amount=amount,
            amount_basis=basis,
            related_event_id=related,
            document_id=document,
            document_hash=(sha256(document.encode()).hexdigest() if document else None),
            scope_growth_amount=(
                change_amount
                if event_type == "approved_change_order"
                and change_basis == FeedbackAmountBasis.scope_growth
                else 0
            ),
            quantity_growth_amount=(
                change_amount
                if event_type == "approved_change_order"
                and change_basis == FeedbackAmountBasis.quantity_growth
                else 0
            ),
            original_scope_price_change_amount=(
                change_amount
                if event_type == "approved_change_order"
                and change_basis
                == FeedbackAmountBasis.original_scope_price_change
                else 0
            ),
            original_scope_allocations=(
                quote_allocations
                if multi_line and event_type in {"contractor_quote", "accepted_bid"}
                else contract_allocations
                if multi_line and event_type == "approved_contract"
                else (
                    contract_allocations if has_growth else final_allocations
                )
                if event_type in {"invoice", "final_paid"}
                and (multi_line or has_growth)
                else None
            ),
            outcome_status=(
                FeedbackOutcomeStatus.completed
                if event_type == "project_outcome"
                else None
            ),
            quantity=(change_quantity if event_type == "approved_change_order" else None),
            binding=binding,
            is_synthetic=is_synthetic,
        )
        adapter.append_event(event, expected_version=version - 1)
        events.append(event)
    return events


def _review(
    event: FeedbackEvent,
    *,
    decision_id: str = "decision-final-001",
    reviewed_at: datetime | None = None,
    recorded_at: datetime | None = None,
) -> EvidenceReview:
    authority = load_operational_feedback_authority()
    return EvidenceReview(
        decision_id=decision_id,
        event_id=event.event_id,
        estimate_id=event.estimate_id,
        tenant_id=event.tenant_id,
        account_id=event.account_id,
        decision_version=1,
        disposition=ReviewDisposition.verified,
        reviewer_identity_token="reviewer-private-001",
        reviewed_at=reviewed_at or event.recorded_at + timedelta(hours=1),
        recorded_at=recorded_at
        or event.recorded_at + timedelta(hours=1, minutes=1),
        rationale="Documentary final payment verified against original scope.",
        event_payload_sha256=event.payload_sha256,
        evidence_sha256s=[str(event.document_sha256)],
        anomaly_decision=AnomalyReviewDecision.verify,
        authority_manifest_sha256=authority.manifest_sha256,
        anomaly_policy_version=authority.anomaly_policy_version,
        scope_catalog_version=authority.scope_catalog_version,
        scope_catalog_sha256=authority.scope_catalog_sha256,
        mapping_version=authority.artifact_bindings.mapping_version,
        mapping_sha256=authority.artifact_bindings.mapping_sha256,
        normalization_version=authority.artifact_bindings.normalization_version,
        normalization_sha256=authority.artifact_bindings.normalization_sha256,
    )


def test_adapter_selection_is_explicit_and_public_is_structurally_read_only(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("REALBOOKS_OPERATIONAL_STORE", str(tmp_path / "unsafe.sqlite"))
    public = select_operational_feedback_adapter(AdapterMode.public_demo)
    assert isinstance(public, ReadOnlyOperationalFeedbackAdapter)
    with pytest.raises(PermissionError, match="read-only"):
        public.append_estimate(_binding(), expected_version=0)
    assert not (tmp_path / "unsafe.sqlite").exists()
    with pytest.raises(ValueError, match="explicit store and tenant"):
        select_operational_feedback_adapter(AdapterMode.private_research)
    with pytest.raises(ValueError, match="temporary fixture"):
        LocalPrivateOperationalFeedbackAdapter(
            Path(__file__).resolve().parents[1] / "reports/unsafe.sqlite",
            tenant_id="tenant-private-001",
            account_id="account-private-001",
        )


def test_binding_rejects_model_amount_or_artifact_fingerprint_reinterpretation() -> None:
    binding = _binding()
    with pytest.raises(ValidationError, match="model_amount"):
        ImmutableEstimateBinding.model_validate(
            {**binding.model_dump(), "model_amount": float(binding.model_amount) + 1}
        )
    changed_artifacts = binding.artifact_bindings.model_copy(
        update={"mapping_sha256": "f" * 64}
    )
    with pytest.raises(ValidationError, match="accepted authority"):
        ImmutableEstimateBinding.model_validate(
            {
                **binding.model_dump(),
                "artifact_bindings": changed_artifacts.model_dump(),
            }
        )
    with pytest.raises(ValidationError, match="request_inputs"):
        ImmutableEstimateBinding.model_validate(
            {
                **binding.model_dump(),
                "request_inputs": {"unrelated": "fabricated"},
                "fingerprint_sha256": None,
            }
        )
    fabricated_scope = binding.scopes[0].model_copy(
        update={"variant": "invented", "component": FinancialComponent.unknown}
    )
    with pytest.raises(ValidationError, match="scope semantics"):
        ImmutableEstimateBinding.model_validate(
            {
                **binding.model_dump(),
                "scopes": [fabricated_scope.model_dump()],
                "fingerprint_sha256": None,
            }
        )
    override_estimate = _estimate_record(request_override=True)
    with pytest.raises(ValidationError, match="request-time override"):
        _binding(estimate=override_estimate)
    accepted = _binding(
        estimate=override_estimate,
        user_entered_amount=float(
            override_estimate.original_estimate_snapshot[
                "final_planning_allowance"
            ]
        ),
    )
    assert accepted.model_amount != accepted.user_entered_amount


def test_estimate_bytes_and_fingerprint_are_immutable_across_full_lifecycle(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    binding = _binding()
    before = binding.canonical_snapshot_bytes()
    events = _append_full_chain(adapter, binding=binding)
    stored = adapter.get_estimate(binding.estimate.operational_estimate_id)
    assert stored.canonical_snapshot_bytes() == before
    assert stored.fingerprint_sha256 == sha256(before).hexdigest()
    assert len(adapter.list_events(binding.estimate.operational_estimate_id)) == 9
    assert {event.event_type.value for event in events} == {
        "user_override",
        "contractor_quote",
        "accepted_bid",
        "approved_contract",
        "approved_change_order",
        "invoice",
        "receipt_payment",
        "final_paid",
        "project_outcome",
    }


def test_idempotent_retry_and_optimistic_conflicts_fail_closed(tmp_path) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    binding = _binding()
    adapter.append_estimate(binding, expected_version=0)
    quote = _event(
        "ev-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=1250,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        document_id="doc-quote",
        document_hash=HASHES["source"],
        binding=binding,
    )
    first = adapter.append_event(quote, expected_version=0)
    retry = adapter.append_event(quote, expected_version=0)
    assert first == retry
    assert len(adapter.list_events(binding.estimate.operational_estimate_id)) == 1
    with pytest.raises(ValueError, match="different payload"):
        adapter.append_event(
            quote.model_copy(update={"amount": 1300}), expected_version=0
        )
    with pytest.raises(ValueError, match="optimistic version conflict"):
        adapter.append_event(
            quote.model_copy(update={"event_id": "ev-quote-2", "stream_version": 2}),
            expected_version=0,
        )
    with pytest.raises(ValueError, match="request and calculation IDs"):
        adapter.append_estimate(_binding(), expected_version=0)


def test_cross_tenant_scope_version_currency_and_document_conflicts_fail(tmp_path) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    binding = _binding()
    adapter.append_estimate(binding, expected_version=0)
    quote = _event(
        "ev-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=1250,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        document_id="doc-quote",
        document_hash=HASHES["source"],
        binding=binding,
    )
    adapter.append_event(quote, expected_version=0)
    for update, message in (
        ({"tenant_id": "other-tenant", "event_id": "ev-other", "stream_version": 2}, "tenant"),
        ({"scope_id": "other-scope", "event_id": "ev-scope", "stream_version": 2}, "scope"),
        (
            {
                "estimate_fingerprint": "f" * 64,
                "event_id": "ev-version",
                "stream_version": 2,
            },
            "fingerprint",
        ),
        ({"currency": "EUR", "event_id": "ev-currency", "stream_version": 2}, "currency"),
        ({"document_sha256": "e" * 64, "event_id": "ev-document", "stream_version": 2}, "document"),
    ):
        with pytest.raises(ValueError, match=message):
            adapter.append_event(quote.model_copy(update=update), expected_version=1)
    duplicate_bytes = quote.model_copy(
        update={
            "event_id": "ev-duplicate-document",
            "stream_version": 2,
            "document_id": "doc-quote-alias",
            "document_reference": "private://doc-quote-alias",
            "effective_at": quote.effective_at + timedelta(minutes=5),
            "recorded_at": quote.recorded_at + timedelta(minutes=5),
        }
    )
    with pytest.raises(ValueError, match="duplicate document bytes"):
        adapter.append_event(duplicate_bytes, expected_version=1)


def test_private_adapter_enforces_tenant_and_account_context_on_reads_and_reviews(
    tmp_path,
) -> None:
    path = tmp_path / "feedback.sqlite"
    adapter = _adapter(path)
    final = _append_full_chain(adapter)[-2]
    with pytest.raises(PermissionError, match="tenant/account context"):
        _adapter(
            path,
            tenant_id="other-tenant",
            account_id="other-account",
        )
    wrong_account_review = _review(final).model_copy(
        update={"account_id": "other-account"}
    )
    with pytest.raises(PermissionError, match="tenant/account context"):
        adapter.append_review(wrong_account_review, expected_version=0)


def test_illegal_and_out_of_order_financial_transitions_fail(tmp_path) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    binding = _binding()
    adapter.append_estimate(binding, expected_version=0)
    invoice = _event(
        "ev-invoice",
        "invoice",
        1,
        STAMP + timedelta(hours=1),
        amount=1400,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        related_event_id="missing-contract",
        document_id="doc-invoice",
        document_hash=HASHES["source"],
        binding=binding,
    )
    with pytest.raises(ValueError, match="approved contract"):
        adapter.append_event(invoice, expected_version=0)
    with pytest.raises(ValidationError, match="recorded_at"):
        invoice.model_copy(
            update={"recorded_at": invoice.effective_at - timedelta(seconds=1)}
        ).model_validate(
            {
                **invoice.model_dump(),
                "recorded_at": invoice.effective_at - timedelta(seconds=1),
            }
        )


def test_change_order_keeps_original_price_scope_and_quantity_growth_separate(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    events = _append_full_chain(
        adapter, change_basis=FeedbackAmountBasis.scope_growth
    )
    change = next(item for item in events if item.event_type.value == "approved_change_order")
    assert change.original_scope_price_change_amount == 0
    assert change.scope_growth_amount == 300
    assert change.quantity_growth_amount == 0
    final = next(item for item in events if item.event_type.value == "final_paid")
    adapter.append_review(_review(final), expected_version=0)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["by_compatibility"]["incompatible"] == 1
    assert report["eligible_reviewed_final_paid"] == 0
    assert report["financial_totals"]["approved_scope_growth"] is None
    assert report["financial_totals"]["original_scope_price_changes"] is None
    assert report["financial_totals"]["eligible_original_scope_final_paid"] == 0
    assert report["financial_totals_suppressed"] is True
    assert report["manual_override_preference_weight_total"] == 0.1


def test_project_total_requires_complete_immutable_line_allocations(tmp_path) -> None:
    binding = _binding(estimate=_estimate_record(multi_line=True))
    adapter = _adapter(tmp_path / "feedback.sqlite")
    adapter.append_estimate(binding, expected_version=0)
    first = binding.scopes[0]
    partial = FeedbackLineAllocation(
        line_id=first.line_id,
        scope_id=first.scope_id,
        variant=first.variant,
        action=first.action,
        component=first.component,
        quantity=first.quantity,
        unit=first.unit,
        original_scope_amount=100,
    )
    total = _event(
        "ev-total-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=100,
        amount_basis=FeedbackAmountBasis.original_scope_total,
        original_scope_allocations=[partial],
        document_id="doc-total-quote",
        document_hash=HASHES["source"],
        binding=binding,
    )
    with pytest.raises(ValueError, match="cover every immutable scope line"):
        adapter.append_event(total, expected_version=0)
    second = binding.scopes[1]
    complete_second = FeedbackLineAllocation(
        line_id=second.line_id,
        scope_id=second.scope_id,
        variant=second.variant,
        action=second.action,
        component=second.component,
        quantity=second.quantity,
        unit=second.unit,
        original_scope_amount=200,
    )
    reversed_total = _event(
        "ev-reversed-total-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=300,
        amount_basis=FeedbackAmountBasis.original_scope_total,
        original_scope_allocations=[complete_second, partial],
        document_id="doc-reversed-total-quote",
        document_hash=HASHES["model"],
        binding=binding,
    )
    with pytest.raises(ValueError, match="preserve immutable line order"):
        adapter.append_event(reversed_total, expected_version=0)


def test_disputed_correction_of_completed_outcome_is_censored(tmp_path) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    events = _append_full_chain(adapter)
    final = next(item for item in events if item.event_type.value == "final_paid")
    completed = events[-1]
    adapter.append_review(_review(final), expected_version=0)
    binding = adapter.get_estimate(final.estimate_id)
    disputed = _event(
        "ev-disputed-correction",
        "project_outcome",
        10,
        completed.effective_at + timedelta(hours=1),
        amount=None,
        amount_basis=FeedbackAmountBasis.status_only,
        supersedes_event_id=completed.event_id,
        outcome_status=FeedbackOutcomeStatus.disputed,
        binding=binding,
    )
    adapter.append_event(disputed, expected_version=9)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["by_censoring_state"] == {"disputed": 1}
    assert report["eligible_reviewed_final_paid"] == 0
    assert report["learning_weight_total"] == 0


def test_missing_project_status_is_unknown_and_never_inferred_completed(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    events = _append_full_chain(adapter, include_outcome=False)
    final = events[-1]
    adapter.append_review(_review(final), expected_version=0)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["by_truth_stage"].get("project_outcome", 0) == 0
    assert report["by_censoring_state"] == {"unknown": 1}
    assert report["eligible_reviewed_final_paid"] == 0


def test_catalog_interpretation_cannot_be_injected_at_aggregate_time(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    _append_full_chain(adapter)
    with pytest.raises(TypeError, match="catalog"):
        adapter.aggregate_report(as_of=STAMP.date(), catalog=load_scope_catalog())


def test_change_order_credit_and_mixed_growth_are_representable() -> None:
    binding = _binding()
    credit = _event(
        "ev-credit",
        "approved_change_order",
        1,
        STAMP + timedelta(hours=1),
        amount=-50,
        amount_basis=FeedbackAmountBasis.original_scope_price_change,
        related_event_id="contract-placeholder",
        document_id="doc-credit",
        document_hash=HASHES["source"],
        original_scope_price_change_amount=-50,
        binding=binding,
    )
    assert credit.amount == -50
    mixed = _event(
        "ev-mixed",
        "approved_change_order",
        1,
        STAMP + timedelta(hours=1),
        amount=250,
        amount_basis=FeedbackAmountBasis.mixed_change,
        related_event_id="contract-placeholder",
        document_id="doc-mixed",
        document_hash=HASHES["model"],
        original_scope_price_change_amount=-50,
        scope_growth_amount=200,
        quantity_growth_amount=100,
        binding=binding,
    )
    assert mixed.scope_growth_amount == 200


def test_quantity_change_requires_positive_quantity_growth_classification(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    with pytest.raises(ValueError, match="quantity-growth classification"):
        _append_full_chain(adapter, change_quantity=40)
    classified_adapter = _adapter(tmp_path / "classified.sqlite")
    events = _append_full_chain(
        classified_adapter,
        change_basis=FeedbackAmountBasis.quantity_growth,
        change_quantity=40,
    )
    final = next(item for item in events if item.event_type.value == "final_paid")
    classified_adapter.append_review(_review(final), expected_version=0)
    assert (
        classified_adapter.aggregate_report(as_of=STAMP.date())[
            "eligible_reviewed_final_paid"
        ]
        == 0
    )


def test_multi_line_completion_cannot_use_one_line_financial_stream(tmp_path) -> None:
    binding = _binding(estimate=_estimate_record(multi_line=True))
    adapter = _adapter(tmp_path / "feedback.sqlite")
    adapter.append_estimate(binding, expected_version=0)
    quote = _event(
        "ev-line-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=1250,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        document_id="doc-line-quote",
        document_hash=HASHES["source"],
        binding=binding,
    )
    adapter.append_event(quote, expected_version=0)
    accepted = _event(
        "ev-line-bid",
        "accepted_bid",
        2,
        STAMP + timedelta(hours=2),
        amount=1250,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        related_event_id=quote.event_id,
        document_id=quote.document_id,
        document_hash=quote.document_sha256,
        binding=binding,
    )
    with pytest.raises(ValueError, match="project-total allocations"):
        adapter.append_event(accepted, expected_version=1)


def test_multi_line_total_allocations_reconcile_and_count_each_scope(tmp_path) -> None:
    binding = _binding(estimate=_estimate_record(multi_line=True))
    adapter = _adapter(tmp_path / "feedback.sqlite")
    events = _append_full_chain(adapter, binding=binding)
    final = next(item for item in events if item.event_type.value == "final_paid")
    assert len(final.original_scope_allocations) == 2
    adapter.append_review(_review(final), expected_version=0)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["eligible_reviewed_final_paid"] == 1
    assert report["independent_support"]["scopes"] == 2


@pytest.mark.parametrize(
    "status",
    [
        "open",
        "canceled",
        "not_performed",
        "rejected_bid",
        "partially_performed",
        "disputed",
        "lost_to_follow_up",
        "unknown",
    ],
)
def test_all_nonfinal_outcome_states_are_censored(tmp_path, status: str) -> None:
    adapter = _adapter(tmp_path / f"feedback-{status}.sqlite")
    binding = _binding()
    adapter.append_estimate(binding, expected_version=0)
    outcome = _event(
        f"ev-{status}",
        "project_outcome",
        1,
        STAMP + timedelta(hours=1),
        amount=None,
        amount_basis=FeedbackAmountBasis.status_only,
        outcome_status=FeedbackOutcomeStatus(status),
        binding=binding,
    )
    adapter.append_event(outcome, expected_version=0)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["by_censoring_state"][status] == 1
    assert report["eligible_reviewed_final_paid"] == 0


def test_anomaly_has_zero_weight_until_hash_bound_review_then_becomes_eligible(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    events = _append_full_chain(adapter, final_paid=100_000)
    final = events[-2]
    before = adapter.aggregate_report(as_of=STAMP.date())
    assert before["by_anomaly_disposition"]["flagged_pending_review"] == 1
    assert before["learning_weight_total"] == 0
    assert before["eligible_reviewed_final_paid"] == 0
    review = _review(final)
    adapter.append_review(review, expected_version=0)
    after = adapter.aggregate_report(as_of=STAMP.date())
    assert after["by_anomaly_disposition"]["verified"] == 1
    assert after["learning_weight_total"] == 1
    assert after["eligible_reviewed_final_paid"] == 1
    assert after["financial_totals"]["eligible_original_scope_final_paid"] is None
    assert after["date_coverage_suppressed"] is True
    assert "100000" not in json.dumps(after, sort_keys=True)
    assert after["status"] == "NOT_READY"
    assert after["automatic_training_or_promotion"] is False


def test_verified_synthetic_final_and_future_review_never_satisfy_readiness(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    final = _append_full_chain(adapter)[-2]
    review = _review(
        final,
        decision_id="decision-future-001",
        reviewed_at=final.recorded_at + timedelta(days=2),
        recorded_at=final.recorded_at + timedelta(days=2, minutes=1),
    )
    adapter.append_review(review, expected_version=0)
    before_review = adapter.aggregate_report(as_of=final.recorded_at.date())
    assert before_review["eligible_reviewed_final_paid"] == 0

    synthetic_adapter = _adapter(tmp_path / "synthetic.sqlite")
    synthetic = _append_full_chain(synthetic_adapter, is_synthetic=True)[-2]
    synthetic_review = review.model_copy(
        update={
            "decision_id": "decision-synthetic-001",
            "event_id": synthetic.event_id,
            "estimate_id": synthetic.estimate_id,
            "tenant_id": synthetic.tenant_id,
            "event_payload_sha256": synthetic.payload_sha256,
            "evidence_sha256s": [str(synthetic.document_sha256)],
            "reviewed_at": synthetic.recorded_at + timedelta(hours=1),
            "recorded_at": synthetic.recorded_at + timedelta(hours=1, minutes=1),
        }
    )
    synthetic_adapter.append_review(synthetic_review, expected_version=0)
    assert (
        synthetic_adapter.aggregate_report(as_of=STAMP.date())[
            "eligible_reviewed_final_paid"
        ]
        == 0
    )


def test_historical_as_of_excludes_future_recorded_events_and_reviews(tmp_path) -> None:
    event_adapter = _adapter(tmp_path / "event.sqlite")
    binding = _binding()
    event_adapter.append_estimate(binding, expected_version=0)
    delayed_quote = _event(
        "ev-delayed-quote",
        "contractor_quote",
        1,
        STAMP + timedelta(hours=1),
        amount=1250,
        amount_basis=FeedbackAmountBasis.original_scope_line,
        document_id="doc-delayed-quote",
        document_hash=HASHES["source"],
        binding=binding,
    ).model_copy(update={"recorded_at": STAMP + timedelta(days=1)})
    event_adapter.append_event(delayed_quote, expected_version=0)
    assert event_adapter.aggregate_report(as_of=STAMP.date())["by_truth_stage"] == {}

    review_adapter = _adapter(tmp_path / "review.sqlite")
    final = _append_full_chain(review_adapter)[-2]
    delayed_review = _review(
        final,
        decision_id="decision-delayed-recording",
        reviewed_at=final.recorded_at + timedelta(minutes=1),
        recorded_at=final.recorded_at + timedelta(days=1),
    )
    review_adapter.append_review(delayed_review, expected_version=0)
    assert (
        review_adapter.aggregate_report(as_of=STAMP.date())[
            "eligible_reviewed_final_paid"
        ]
        == 0
    )


def test_review_interpretation_must_match_current_hash_bound_authority(tmp_path) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    final = _append_full_chain(adapter)[-2]
    stale = _review(final).model_copy(update={"mapping_sha256": "f" * 64})
    with pytest.raises(ValueError, match="accepted authority"):
        adapter.append_review(stale, expected_version=0)


def test_review_is_append_only_hash_bound_and_correction_does_not_inherit_review(
    tmp_path,
) -> None:
    adapter = _adapter(tmp_path / "feedback.sqlite")
    final = _append_full_chain(adapter)[-2]
    review = _review(final, decision_id="decision-001")
    adapter.append_review(review, expected_version=0)
    assert adapter.append_review(review, expected_version=0).decision_id == review.decision_id
    with pytest.raises(ValueError, match="different payload"):
        adapter.append_review(
            review.model_copy(update={"rationale": "changed"}), expected_version=0
        )
    corrected = final.model_copy(
        update={
            "event_id": "ev-final-corrected",
            "stream_version": 10,
            "supersedes_event_id": final.event_id,
            "amount": final.amount,
            "document_id": "doc-final-corrected",
            "document_reference": "private://doc-final-corrected",
            "document_sha256": sha256(b"corrected").hexdigest(),
            "effective_at": final.effective_at + timedelta(hours=2),
            "recorded_at": final.recorded_at + timedelta(hours=2),
        }
    )
    adapter.append_event(corrected, expected_version=9)
    report = adapter.aggregate_report(as_of=STAMP.date())
    assert report["eligible_reviewed_final_paid"] == 0
    assert report["by_review_state"]["unreviewed"] == 1

    invoice = next(
        item
        for item in adapter.list_events(final.estimate_id)
        if item.event_type.value == "invoice"
    )
    with pytest.raises(ValueError, match="dependent stages"):
        adapter.append_event(
            invoice.model_copy(
                update={
                    "event_id": "ev-invoice-corrected-too-late",
                    "stream_version": 11,
                    "supersedes_event_id": invoice.event_id,
                    "document_id": "doc-invoice-corrected",
                    "document_reference": "private://doc-invoice-corrected",
                    "document_sha256": sha256(b"invoice-corrected").hexdigest(),
                    "effective_at": corrected.effective_at + timedelta(hours=1),
                    "recorded_at": corrected.recorded_at + timedelta(hours=1),
                }
            ),
            expected_version=10,
        )


def test_aggregate_report_is_allowlisted_and_never_leaks_private_values(tmp_path) -> None:
    adapter = _adapter(tmp_path / "private-name.sqlite")
    _append_full_chain(adapter)
    payload = json.dumps(adapter.aggregate_report(as_of=STAMP.date()), sort_keys=True)
    for private in (
        "tenant-private-001",
        "account-private-001",
        "property-private-001",
        "project-private-001",
        "reviewer-private-001",
        "private://",
        "private-name.sqlite",
    ):
        assert private not in payload
    with pytest.raises(ValueError, match="public allowlist"):
        validate_privacy_safe_aggregate(
            {
                **adapter.aggregate_report(as_of=STAMP.date()),
                "tenant_id": "tenant-private-001",
            },
            as_of=STAMP.date(),
        )
    aggregate = adapter.aggregate_report(as_of=STAMP.date())
    with pytest.raises(ValueError, match="anomaly policy"):
        validate_privacy_safe_aggregate(
            {
                **aggregate,
                "anomaly_policy_version": "private://tenant/document",
            },
            as_of=STAMP.date(),
        )
    unsafe_small_cell = {
        **aggregate,
        "eligible_reviewed_final_paid": 1,
        "learning_weight_total": 1.0,
        "by_censoring_state": {"completed": 1},
        "by_review_state": {"verified": 1},
        "by_anomaly_disposition": {"verified": 1},
        "independent_support": {
            "properties": 1,
            "projects": 1,
            "scopes": 1,
            "markets": 1,
        },
        "financial_support": {
            "change_order_projects": 1,
            "eligible_final_paid_projects": 1,
        },
        "date_coverage": {
            "first": STAMP.date().isoformat(),
            "last": STAMP.date().isoformat(),
            "calendar_days": 1,
        },
        "date_coverage_suppressed": False,
        "financial_totals": {
            **aggregate["financial_totals"],
            "eligible_original_scope_final_paid": 987654.32,
        },
    }
    with pytest.raises(ValueError, match="small eligible cells"):
        validate_privacy_safe_aggregate(
            unsafe_small_cell,
            as_of=STAMP.date(),
        )
    with pytest.raises(ValueError, match="small change-order cells"):
        validate_privacy_safe_aggregate(
            {
                **aggregate,
                "financial_totals_suppressed": False,
                "financial_totals": {
                    **aggregate["financial_totals"],
                    "original_scope_price_changes": 123456.0,
                    "approved_scope_growth": 234567.0,
                    "approved_quantity_growth": 345678.0,
                },
            },
            as_of=STAMP.date(),
        )
    with pytest.raises(ValueError, match="compatibility counts"):
        validate_privacy_safe_aggregate(
            {
                **aggregate,
                "by_compatibility": {"compatible": 99, "incompatible": 0},
            },
            as_of=STAMP.date(),
        )
    empty = ReadOnlyOperationalFeedbackAdapter().aggregate_report(
        as_of=STAMP.date()
    )
    with pytest.raises(ValueError, match="zero eligible outcomes"):
        validate_privacy_safe_aggregate(
            {
                **empty,
                "financial_totals": {
                    "original_scope_price_changes": 123456.0,
                    "approved_scope_growth": 234567.0,
                    "approved_quantity_growth": 345678.0,
                    "eligible_original_scope_final_paid": 456789.0,
                },
            },
            as_of=STAMP.date(),
        )
    false_ready = {
        **empty,
        "status": "HUMAN_APPROVAL_REQUIRED",
        "eligible_reviewed_final_paid": 30,
        "learning_weight_total": 30.0,
        "by_truth_stage": {"final_paid": 30, "project_outcome": 30},
        "by_censoring_state": {"disputed": 30},
        "by_compatibility": {"compatible": 30, "incompatible": 0},
        "by_review_state": {"verified": 30},
        "by_anomaly_disposition": {"verified": 30},
        "independent_support": {
            "properties": 30,
            "projects": 30,
            "scopes": 1,
            "markets": 1,
        },
        "financial_support": {
            "change_order_projects": 0,
            "eligible_final_paid_projects": 30,
        },
        "date_coverage": {
            "first": STAMP.date().isoformat(),
            "last": STAMP.date().isoformat(),
            "calendar_days": 1,
        },
        "financial_totals": {
            **empty["financial_totals"],
            "eligible_original_scope_final_paid": 3_000_000.0,
        },
    }
    with pytest.raises(ValueError, match="explicit completed outcomes"):
        validate_privacy_safe_aggregate(false_ready, as_of=STAMP.date())


def test_aggregate_validation_rejects_impossible_support_and_amounts() -> None:
    empty = ReadOnlyOperationalFeedbackAdapter().aggregate_report(
        as_of=STAMP.date()
    )
    ready = {
        **empty,
        "status": "HUMAN_APPROVAL_REQUIRED",
        "eligible_reviewed_final_paid": 30,
        "learning_weight_total": 30.0,
        "by_truth_stage": {"final_paid": 30, "project_outcome": 30},
        "by_censoring_state": {"completed": 30},
        "by_compatibility": {"compatible": 30, "incompatible": 0},
        "by_review_state": {"verified": 30},
        "by_anomaly_disposition": {"verified": 30},
        "independent_support": {
            "properties": 30,
            "projects": 30,
            "scopes": 1,
            "markets": 1,
        },
        "financial_support": {
            "change_order_projects": 0,
            "eligible_final_paid_projects": 30,
        },
        "date_coverage": {
            "first": STAMP.date().isoformat(),
            "last": STAMP.date().isoformat(),
            "calendar_days": 1,
        },
        "financial_totals": {
            **empty["financial_totals"],
            "eligible_original_scope_final_paid": 3_000_000.0,
        },
    }
    assert validate_privacy_safe_aggregate(
        ready, as_of=STAMP.date()
    )["status"] == "HUMAN_APPROVAL_REQUIRED"

    shared_project_ids = {
        **ready,
        "independent_support": {
            "properties": 30,
            "projects": 1,
            "scopes": 30,
            "markets": 30,
        },
        "financial_support": {
            **ready["financial_support"],
            "eligible_final_paid_projects": 1,
        },
        "date_coverage": {"first": None, "last": None, "calendar_days": 0},
        "date_coverage_suppressed": True,
        "financial_totals": {
            **ready["financial_totals"],
            "eligible_original_scope_final_paid": None,
        },
        "financial_totals_suppressed": True,
    }
    assert validate_privacy_safe_aggregate(
        shared_project_ids, as_of=STAMP.date()
    )["status"] == "HUMAN_APPROVAL_REQUIRED"

    with pytest.raises(ValueError, match="independent support"):
        validate_privacy_safe_aggregate(
            {
                **ready,
                "independent_support": {
                    **ready["independent_support"],
                    "projects": 0,
                },
                "financial_support": {
                    **ready["financial_support"],
                    "eligible_final_paid_projects": 0,
                },
            },
            as_of=STAMP.date(),
        )

    for field in (
        "approved_scope_growth",
        "approved_quantity_growth",
        "eligible_original_scope_final_paid",
    ):
        with pytest.raises(ValueError, match="must be nonnegative"):
            validate_privacy_safe_aggregate(
                {
                    **ready,
                    "financial_totals": {
                        **ready["financial_totals"],
                        field: -1.0,
                    },
                },
                as_of=STAMP.date(),
            )

    with pytest.raises(ValueError, match="must be positive"):
        validate_privacy_safe_aggregate(
            {
                **ready,
                "financial_totals": {
                    **ready["financial_totals"],
                    "eligible_original_scope_final_paid": 0.0,
                },
            },
            as_of=STAMP.date(),
        )


def test_existing_store_report_reader_is_byte_for_byte_read_only(tmp_path) -> None:
    path = tmp_path / "feedback.sqlite"
    adapter = _adapter(path)
    _append_full_chain(adapter)
    before = sha256(path.read_bytes()).hexdigest()
    report = read_operational_feedback_aggregate(path, as_of=STAMP.date())
    after = sha256(path.read_bytes()).hexdigest()
    assert before == after
    assert report["eligible_reviewed_final_paid"] == 0
    assert report["by_truth_stage"]["final_paid"] == 1

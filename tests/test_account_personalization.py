"""Synthetic regressions for governed account personalization research."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json

import pandas as pd
import pytest

from realbooks_cost_model.personalization.account_spending import (
    AccountPersonalizationResult,
    DEFAULT_PERSONALIZATION_POLICY,
    DEFAULT_PERSONALIZATION_POLICY_SHA256,
    PersonalizationCohortEnumeration,
    PersonalizationCohortMember,
    PersonalizationCohortRegistry,
    PersonalizationCompatibilityContext,
    PersonalizationPolicy,
    PersonalizationResearchAuthorization,
    TenantBoundaryError,
    assign_personalization_future_split,
    build_personalization_cohort_packet,
    build_personalization_view,
    evaluate_account_personalization,
    fit_account_personalization,
    personalization_off_response_bytes,
    personalization_result_sha256,
    personalization_research_export_bytes,
    qualify_account_outcomes,
    read_and_bind_personalization_cohort_registry,
    read_and_qualify_account_outcomes,
)


TENANT = "synthetic-account-alpha"
CONTEXT = PersonalizationCompatibilityContext(
    source_version="operational.v1",
    source_sha256="1" * 64,
    model_version="model.v1",
    model_sha256="2" * 64,
    policy_version="policy.v1",
    policy_sha256="3" * 64,
    personalization_policy_sha256=DEFAULT_PERSONALIZATION_POLICY_SHA256,
    mapping_version="mapping.v1",
    mapping_sha256="4" * 64,
    normalization_version="normalization.v2",
    normalization_sha256="5" * 64,
    geography_version="geography.v1",
    geography_sha256="6" * 64,
    market_effect_version="learned-market-effect.v1",
    market_effect_sha256="8" * 64,
    market_effect_factor=Decimal("1.0"),
    market_effect_status="NOT_READY",
    release_version="release.v1",
    release_sha256="7" * 64,
    evaluation_as_of=date(2025, 12, 31),
    currency="USD",
)


def _outcome(index: int, **updates: object) -> dict[str, object]:
    effective = date(2025, 1, 1) + timedelta(days=index * 7)
    row: dict[str, object] = {
        "record_id": f"synthetic-record-{index}",
        "tenant_id": TENANT,
        "property_id": f"synthetic-property-{index}",
        "project_id": f"synthetic-project-{index}",
        "immutable_estimate_id": f"synthetic-estimate-{index}",
        "document_id": f"synthetic-document-{index}",
        "outcome_id": f"synthetic-outcome-{index}",
        "scope_id": f"controlled-scope-{index % 5}",
        "variant": "standard",
        "action": "install",
        "unit": "each",
        "grain": "scope_line",
        "component": "all_in",
        "currency": "USD",
        "amount_basis": "original_scope_line",
        "finish_tier": "standard",
        "market_id": f"synthetic-market-{index % 4}",
        "baseline_scope_id": f"controlled-scope-{index % 5}",
        "baseline_variant": "standard",
        "baseline_action": "install",
        "baseline_unit": "each",
        "baseline_grain": "scope_line",
        "baseline_component": "all_in",
        "baseline_currency": "USD",
        "baseline_finish_tier": "standard",
        "baseline_market_id": f"synthetic-market-{index % 4}",
        "governed_baseline_amount": 100.0,
        "market_adjusted_baseline_amount": 100.0,
        "final_paid_amount": 125.0,
        "normalized_final_paid_amount": 125.0,
        "effective_date": effective.isoformat(),
        "baseline_effective_date": (effective - timedelta(days=1)).isoformat(),
        "truth_stage": "final_paid",
        "completion_status": "completed",
        "review_disposition": "verified",
        "anomaly_decision": "verify",
        "is_synthetic": False,
        "is_censored": False,
        "scope_growth_amount": 0.0,
        "quantity_growth_amount": 0.0,
        "source_role": "reviewed_operational_outcome",
        "lifecycle_stage": "final_outcome",
        "normalization_already_applied": True,
        "source_version": CONTEXT.source_version,
        "source_sha256": CONTEXT.source_sha256,
        "model_version": CONTEXT.model_version,
        "model_sha256": CONTEXT.model_sha256,
        "policy_version": CONTEXT.policy_version,
        "policy_sha256": CONTEXT.policy_sha256,
        "personalization_policy_sha256": CONTEXT.personalization_policy_sha256,
        "mapping_version": CONTEXT.mapping_version,
        "mapping_sha256": CONTEXT.mapping_sha256,
        "normalization_version": CONTEXT.normalization_version,
        "normalization_sha256": CONTEXT.normalization_sha256,
        "geography_version": CONTEXT.geography_version,
        "geography_sha256": CONTEXT.geography_sha256,
        "market_effect_version": CONTEXT.market_effect_version,
        "market_effect_sha256": CONTEXT.market_effect_sha256,
        "baseline_market_effect_factor": CONTEXT.market_effect_factor,
        "market_effect_status": CONTEXT.market_effect_status,
        "release_version": CONTEXT.release_version,
        "release_sha256": CONTEXT.release_sha256,
    }
    row.update(updates)
    return row


class _FrameReader:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._frame = pd.DataFrame(rows)

    def read_tenant_outcomes(self, *, authenticated_tenant_id: str) -> pd.DataFrame:
        return self._frame.copy()


def _read_qualified(
    rows: list[dict[str, object]],
    *,
    context: PersonalizationCompatibilityContext = CONTEXT,
) -> pd.DataFrame:
    return read_and_qualify_account_outcomes(
        _FrameReader(rows),
        authenticated_tenant_id=TENANT,
        context=context,
    )


def _qualified(count: int = 40, **updates: object) -> pd.DataFrame:
    return _read_qualified(
        [_outcome(index, **updates) for index in range(count)]
    )


def _baseline_bytes(
    *,
    context: PersonalizationCompatibilityContext = CONTEXT,
    governed: str = "100.00",
    market: str = "100.00",
    **updates: object,
) -> bytes:
    payload: dict[str, object] = {
        "personalization_baseline_binding_version": (
            "account-personalization-baseline-binding.v1"
        ),
        "governed_baseline_amount": governed,
        "market_adjusted_baseline_amount": market,
        "market_effect_version": context.market_effect_version,
        "market_effect_sha256": context.market_effect_sha256,
        "market_effect_status": context.market_effect_status,
        "market_effect_factor": str(context.market_effect_factor),
        "model_version": context.model_version,
        "model_sha256": context.model_sha256,
        "release_version": context.release_version,
        "release_sha256": context.release_sha256,
    }
    payload.update(updates)
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _authorization(
    result: AccountPersonalizationResult,
) -> PersonalizationResearchAuthorization:
    return PersonalizationResearchAuthorization(
        tenant_binding_sha256=result.tenant_binding_sha256,
        result_sha256=personalization_result_sha256(result),
        issued_on=CONTEXT.evaluation_as_of - timedelta(days=1),
        expires_on=CONTEXT.evaluation_as_of + timedelta(days=1),
        external_authentication_assertion_id="synthetic-authentication-assertion",
    )


class _CohortReader:
    def __init__(self, members: list[PersonalizationCohortMember]) -> None:
        self._members = tuple(members)
        self.requested: list[date] = []

    def read_complete_eligible_account_enumeration(
        self, *, evaluation_as_of: date
    ) -> PersonalizationCohortEnumeration:
        self.requested.append(evaluation_as_of)
        return PersonalizationCohortEnumeration(
            evaluation_as_of=evaluation_as_of,
            authority_source_version="synthetic-account-authority.v1",
            authority_source_sha256="b" * 64,
            authority_query_assertion_id="synthetic-complete-query-assertion",
            members=self._members,
        )


def _cohort_registry(
    members: list[PersonalizationCohortMember],
    *,
    evaluation_as_of: date,
) -> PersonalizationCohortRegistry:
    return read_and_bind_personalization_cohort_registry(
        _CohortReader(members), evaluation_as_of=evaluation_as_of
    )


def test_cross_account_history_fails_before_eligibility_or_join() -> None:
    mixed = pd.DataFrame(
        [_outcome(0), _outcome(1, tenant_id="synthetic-account-other")]
    )

    with pytest.raises(TenantBoundaryError) as exc:
        qualify_account_outcomes(
            mixed,
            authenticated_tenant_id=TENANT,
            context=CONTEXT,
        )

    assert TENANT not in str(exc.value)
    assert "other" not in str(exc.value)


def test_reader_is_called_with_tenant_filter_before_qualification() -> None:
    class RecordingReader:
        requested: list[str]

        def __init__(self) -> None:
            self.requested = []

        def read_tenant_outcomes(
            self, *, authenticated_tenant_id: str
        ) -> pd.DataFrame:
            self.requested.append(authenticated_tenant_id)
            return pd.DataFrame([_outcome(0)])

    reader = RecordingReader()
    qualified = read_and_qualify_account_outcomes(
        reader,
        authenticated_tenant_id=TENANT,
        context=CONTEXT,
    )

    assert reader.requested == [TENANT]
    assert qualified["eligible"].tolist() == [True]


def test_manual_synthetic_open_quote_cancelled_growth_and_anomaly_rows_exclude() -> None:
    rows = [
        _outcome(0, source_role="manual_override_preference"),
        _outcome(1, is_synthetic=True),
        _outcome(2, truth_stage="contractor_quote"),
        _outcome(3, completion_status="open"),
        _outcome(4, completion_status="cancelled"),
        _outcome(5, scope_growth_amount=10.0),
        _outcome(6, review_disposition="pending"),
        _outcome(7, anomaly_decision="pending"),
    ]

    qualified = _read_qualified(rows)

    assert qualified["eligible"].tolist() == [False] * len(rows)
    reasons = set().union(*qualified["reason_codes"])
    assert {
        "ineligible_source_role",
        "synthetic_outcome",
        "not_final_paid",
        "not_completed",
        "scope_or_quantity_growth",
        "not_verified",
        "anomaly_not_cleared",
    }.issubset(reasons)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("scope_id", "", "missing_scope_compatibility"),
        ("unit", "sqft", "incompatible_scope_binding"),
        ("grain", "project", "incompatible_grain"),
        ("component", "labor", "incompatible_component"),
        ("currency", "EUR", "incompatible_currency"),
        ("market_effect_status", "PROMOTED", "incompatible_market_effect_status"),
        ("market_effect_sha256", "9" * 64, "incompatible_market_effect_sha256"),
        ("baseline_market_effect_factor", 1.1, "incompatible_market_effect_factor"),
        ("baseline_effective_date", "2030-01-01", "incompatible_effective_time"),
        ("normalization_version", "normalization.v1", "incompatible_normalization_version"),
        ("release_version", "release.old", "incompatible_release_version"),
    ],
)
def test_scope_and_version_incompatibilities_abstain(
    field: str, value: object, reason: str
) -> None:
    row = _outcome(0)
    row[field] = value
    qualified = qualify_account_outcomes(
        pd.DataFrame([row]), authenticated_tenant_id=TENANT, context=CONTEXT
    )

    assert qualified.iloc[0]["eligible"] is False
    assert reason in qualified.iloc[0]["reason_codes"]


def test_promoted_market_baseline_must_equal_its_exact_bound_effect() -> None:
    promoted = CONTEXT.model_copy(
        update={
            "market_effect_status": "PROMOTED",
            "market_effect_factor": Decimal("1.1"),
            "market_effect_sha256": "9" * 64,
        }
    )
    row = _outcome(
        0,
        market_effect_status="PROMOTED",
        market_effect_sha256="9" * 64,
        baseline_market_effect_factor=1.1,
        market_adjusted_baseline_amount=111.0,
    )
    qualified = qualify_account_outcomes(
        pd.DataFrame([row]), authenticated_tenant_id=TENANT, context=promoted
    )

    assert qualified.iloc[0]["eligible"] is False
    assert "incompatible_market_baseline" in qualified.iloc[0]["reason_codes"]


def test_duplicate_documents_and_lifecycle_outcomes_do_not_increase_support() -> None:
    rows = [_outcome(0)]
    rows.append(
        _outcome(
            1,
            property_id=rows[0]["property_id"],
            project_id=rows[0]["project_id"],
            immutable_estimate_id=rows[0]["immutable_estimate_id"],
            document_id=rows[0]["document_id"],
        )
    )
    rows.append(
        _outcome(
            2,
            property_id=rows[0]["property_id"],
            project_id=rows[0]["project_id"],
            immutable_estimate_id=rows[0]["immutable_estimate_id"],
            outcome_id=rows[0]["outcome_id"],
        )
    )
    qualified = _read_qualified(rows)
    result = fit_account_personalization(qualified, context=CONTEXT)

    assert qualified["eligible"].sum() == 1
    assert result.support["independent_projects"] == 1
    assert result.status == "DISABLED_INSUFFICIENT"


def test_sparse_stale_concentrated_unstable_and_uncertain_history_disables() -> None:
    sparse = fit_account_personalization(_qualified(4), context=CONTEXT)
    stale_context = CONTEXT.model_copy(update={"evaluation_as_of": date(2030, 1, 1)})
    stale_rows = _read_qualified(
        [_outcome(index) for index in range(40)],
        context=stale_context,
    )
    stale = fit_account_personalization(stale_rows, context=stale_context)
    concentrated = fit_account_personalization(
        _qualified(40, market_id="one-market"), context=CONTEXT
    )
    unstable_rows = [
        _outcome(
            index,
            final_paid_amount=150 if index % 2 else 50,
            normalized_final_paid_amount=150 if index % 2 else 50,
        )
        for index in range(40)
    ]
    unstable = fit_account_personalization(
        _read_qualified(unstable_rows), context=CONTEXT
    )

    for result in (sparse, stale, concentrated, unstable):
        assert result.status == "DISABLED_INSUFFICIENT"
        assert result.candidate_factor == Decimal("1.0")
        assert result.estimated_factor is None
        assert result.applied_factor == Decimal("1.0")
    assert "insufficient_independent_projects" in sparse.reason_codes
    assert "stale_history" in stale.reason_codes
    assert "insufficient_independent_markets" in concentrated.reason_codes
    assert set(unstable.reason_codes).intersection(
        {"unstable_direction", "excessive_uncertainty"}
    )


def test_robust_factor_shrinks_caps_and_never_applies_automatically() -> None:
    result = fit_account_personalization(_qualified(), context=CONTEXT)
    capped = fit_account_personalization(
        _qualified(final_paid_amount=300.0, normalized_final_paid_amount=300.0),
        context=CONTEXT,
    )
    floored = fit_account_personalization(
        _qualified(final_paid_amount=10.0, normalized_final_paid_amount=10.0),
        context=CONTEXT,
    )

    assert result.status == "RESEARCH_CANDIDATE"
    assert result.raw_factor == Decimal("1.25")
    assert result.credibility_weight == Decimal("0.666666666667")
    assert result.estimated_factor == Decimal("1.166666666667")
    assert result.candidate_factor == Decimal("1.166666666667")
    assert result.applied_factor == Decimal("1.0")
    assert result.production_enabled is False
    assert capped.candidate_factor == Decimal("1.2")
    assert capped.cap_applied is True
    assert floored.candidate_factor == Decimal("0.8")
    assert floored.cap_applied is True


def test_factor_and_evaluation_use_normalized_paid_amount_not_raw_amount() -> None:
    result = fit_account_personalization(
        _qualified(final_paid_amount=900.0, normalized_final_paid_amount=125.0),
        context=CONTEXT,
    )

    assert result.raw_factor == Decimal("1.25")
    with pytest.raises(ValueError, match="context differs"):
        fit_account_personalization(
            _qualified(),
            context=CONTEXT.model_copy(update={"model_version": "model.v2"}),
        )


def test_policy_parameters_and_post_fit_result_mutation_fail_closed() -> None:
    history = _qualified()
    lowered_thresholds = PersonalizationPolicy(
        minimum_independent_projects=1,
        minimum_independent_properties=1,
        minimum_independent_scopes=1,
        minimum_independent_markets=1,
        minimum_date_coverage_days=1,
    )
    with pytest.raises(ValueError, match="new governed version"):
        fit_account_personalization(
            _qualified(1), context=CONTEXT, policy=lowered_thresholds
        )

    result = fit_account_personalization(history, context=CONTEXT)
    mutated = result.model_copy(
        update={
            "raw_factor": Decimal("1.30"),
            "estimated_factor": Decimal("1.20"),
            "candidate_factor": Decimal("1.20"),
        }
    )
    baseline = _baseline_bytes()
    with pytest.raises(ValueError, match="does not reproduce"):
        build_personalization_view(
            baseline_response_bytes=baseline,
            baseline_fingerprint=hashlib.sha256(baseline).hexdigest(),
            result=mutated,
            authenticated_tenant_id=TENANT,
            research_authorization=_authorization(mutated),
            qualified_training_rows=history,
        )


def test_fit_requires_the_tenant_scoped_reader_boundary() -> None:
    directly_qualified = qualify_account_outcomes(
        pd.DataFrame([_outcome(index) for index in range(40)]),
        authenticated_tenant_id=TENANT,
        context=CONTEXT,
    )
    with pytest.raises(TenantBoundaryError, match="verified tenant-scoped"):
        fit_account_personalization(directly_qualified, context=CONTEXT)


def test_fit_requalifies_derived_eligibility_and_residuals() -> None:
    quote_history = _read_qualified(
        [_outcome(index, truth_stage="contractor_quote") for index in range(40)]
    )
    assert quote_history["eligible"].tolist() == [False] * 40
    quote_history["eligible"] = True
    quote_history["reason_codes"] = [()] * 40
    quote_history["residual_ratio"] = [Decimal("1.3")] * 40

    with pytest.raises(ValueError, match="changed after qualification"):
        fit_account_personalization(quote_history, context=CONTEXT)

    valid_history = _qualified()
    valid_history["residual_ratio"] = [Decimal("1.3")] * 40
    with pytest.raises(ValueError, match="changed after qualification"):
        fit_account_personalization(valid_history, context=CONTEXT)


def test_hard_coded_one_point_two_is_rejected_and_baseline_off_is_byte_exact() -> None:
    result = fit_account_personalization(_qualified(4), context=CONTEXT)
    baseline = _baseline_bytes()
    fingerprint = hashlib.sha256(baseline).hexdigest()

    assert personalization_off_response_bytes(baseline) is baseline
    with pytest.raises(ValueError, match="proposed personalization factors are forbidden"):
        build_personalization_view(
            baseline_response_bytes=baseline,
            baseline_fingerprint=fingerprint,
            result=result,
            authenticated_tenant_id=TENANT,
            proposed_factor=Decimal("1.2"),
        )


def test_research_view_and_export_are_side_by_side_without_baseline_mutation() -> None:
    history = _qualified()
    result = fit_account_personalization(history, context=CONTEXT)
    baseline = _baseline_bytes()
    fingerprint = hashlib.sha256(baseline).hexdigest()
    view = build_personalization_view(
        baseline_response_bytes=baseline,
        baseline_fingerprint=fingerprint,
        result=result,
        authenticated_tenant_id=TENANT,
        research_authorization=_authorization(result),
        qualified_training_rows=history,
    )
    exported = personalization_research_export_bytes(view)

    assert view.governed_baseline_amount == Decimal("100.00")
    assert view.market_adjusted_baseline_amount == Decimal("100.00")
    assert view.personalized_candidate_amount == Decimal("116.67")
    assert view.baseline_response_sha256 == fingerprint
    assert hashlib.sha256(baseline).hexdigest() == fingerprint
    assert b'"governed_baseline_amount":"100.00"' in exported
    assert b'"personalized_candidate_amount":"116.67"' in exported
    assert b'"baseline_replaced":false' in exported

    inconsistent = _baseline_bytes(market="500.00")
    with pytest.raises(ValueError, match="market amount is not reproducible"):
        build_personalization_view(
            baseline_response_bytes=inconsistent,
            baseline_fingerprint=hashlib.sha256(inconsistent).hexdigest(),
            result=result,
            authenticated_tenant_id=TENANT,
        )


def test_future_split_and_evaluation_prevent_entity_and_temporal_leakage() -> None:
    history = _qualified()
    split = assign_personalization_future_split(
        history.loc[history["eligible"]], future_cutoff=date(2025, 7, 1)
    )
    assert not split.empty
    for field in (
        "property_id",
        "project_id",
        "immutable_estimate_id",
        "document_id",
        "outcome_id",
    ):
        assert split.groupby(field)["future_role"].nunique().max() <= 1

    result = fit_account_personalization(history, context=CONTEXT)
    future_rows = [
        _outcome(
            100 + index,
            property_id=f"future-property-{index}",
            project_id=f"future-project-{index}",
            immutable_estimate_id=f"future-estimate-{index}",
            document_id=f"future-document-{index}",
            outcome_id=f"future-outcome-{index}",
            effective_date=(date(2026, 1, 1) + timedelta(days=index)).isoformat(),
            baseline_effective_date="2025-12-31",
        )
        for index in range(10)
    ]
    future_context = CONTEXT.model_copy(
        update={"evaluation_as_of": date(2026, 12, 31)}
    )
    future = _read_qualified(
        future_rows,
        context=future_context,
    )
    evaluation = evaluate_account_personalization(
        future,
        result,
        training_rows=history,
        authenticated_tenant_id=TENANT,
    )

    assert evaluation["identical_eligible_rows"] == 10
    assert evaluation["account_count"] == 1
    assert evaluation["split_proof"]["strict_future_holdout"] is True
    assert set(evaluation["metrics"]) == {"baseline", "personalized_candidate"}
    assert "support_bands" in evaluation
    assert evaluation["future_periods"]
    assert evaluation["criteria"]["prediction_coverage_acceptable"] is True
    assert evaluation["criteria"]["stable_across_future_periods"] is True
    assert evaluation["private_account_identifiers_included"] is False

    incompatible_future = future.copy()
    incompatible_future.attrs = dict(future.attrs)
    incompatible_future.attrs["compatibility"] = {
        **incompatible_future.attrs["compatibility"],
        "model_version": "model.future-mismatch",
    }
    with pytest.raises(ValueError, match="future compatibility differs"):
        evaluate_account_personalization(
            incompatible_future,
            result,
            training_rows=history,
            authenticated_tenant_id=TENANT,
        )

    mutated_future = future.copy()
    mutated_future.attrs = dict(future.attrs)
    mutated_future["truth_stage"] = "contractor_quote"
    mutated_future["normalized_final_paid_amount"] = 116.6666666667
    mutated_future["eligible"] = True
    with pytest.raises(ValueError, match="changed after source read"):
        evaluate_account_personalization(
            mutated_future,
            result,
            training_rows=history,
            authenticated_tenant_id=TENANT,
        )

    candidate_member = PersonalizationCohortMember(
        tenant_binding_sha256=result.tenant_binding_sha256,
        status="CANDIDATE_EVALUATED",
        eligible_future_projects=10,
        evaluation_membership_sha256=evaluation[
            "evaluation_membership_sha256"
        ],
        evaluation_sha256=evaluation["evaluation_sha256"],
    )
    disabled_member = PersonalizationCohortMember(
        tenant_binding_sha256="a" * 64,
        status="DISABLED_INSUFFICIENT",
        eligible_future_projects=10,
    )
    registry = _cohort_registry(
        [candidate_member, disabled_member],
        evaluation_as_of=future_context.evaluation_as_of,
    )
    cherry_picked_registry = registry.model_copy(
        update={"members": (candidate_member,)}
    )
    with pytest.raises(ValueError, match="not authority-bound"):
        build_personalization_cohort_packet(
            [evaluation], registry=cherry_picked_registry
        )
    with pytest.raises(ValueError, match="duplicate evaluation"):
        build_personalization_cohort_packet(
            [evaluation, dict(evaluation)],
            registry=registry,
        )
    cohort = build_personalization_cohort_packet(
        [evaluation],
        registry=registry,
    )
    assert cohort["eligible_account_count"] == 2
    assert cohort["candidate_account_count"] == 1
    assert cohort["disabled_account_count"] == 1
    assert cohort["candidate_account_coverage"] == 0.5
    assert cohort["reviewer_ready"] is False
    assert cohort["complete_eligible_account_enumeration"] is True
    assert cohort["authority_source_version"] == "synthetic-account-authority.v1"
    assert set(cohort["metrics"]) == {"account_weighted", "row_weighted"}
    assert cohort["support_bands"]
    assert cohort["private_registry_bindings_included"] is False
    assert cohort["private_account_identifiers_included"] is False

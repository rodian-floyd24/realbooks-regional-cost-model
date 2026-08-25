"""Regression tests for head-specific governed pricing service policy."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from realbooks_cost_model.pricing.unified_serving import (
    GOVERNED_RECOMMENDATION,
    HEAD_ARTIFACT_DEPENDENCIES,
    INTERNAL_RESEARCH,
    HEAD_SERVING_POLICY_VERSION,
    UnifiedPricingRequest,
    UnifiedPricingServingAdapter,
    build_head_serving_policies,
    production_promotion_summary,
    validate_head_serving_policies,
    validate_release_promotion_summary,
)
from realbooks_cost_model.training.unified_pricing import (
    UnifiedPricingEstimator,
    UnifiedPricingSafetyError,
    govern_canonical_evidence,
)


_HASHES = {
    "model": "a" * 64,
    "evaluation": "b" * 64,
    "canonical_evidence": "c" * 64,
    "dispositions": "d" * 64,
    "state_adjustment": "e" * 64,
}
_GOVERNED_HASHES = {
    name: digest for name, digest in _HASHES.items() if name != "state_adjustment"
}


def _row(index: int, *, partition: str = "base_unit_cost") -> dict[str, object]:
    row: dict[str, object] = {
        "contract_version": "canonical-pricing-evidence.v1",
        "evidence_record_id": f"evidence-{index}",
        "source_record_id": f"source-{index}",
        "source_system": "insurance_2026_q2",
        "source_version": "insurance-2026-q2.v1",
        "source_role": "authoritative_costbook_training_truth",
        "authority": "RealBooks_Aaron",
        "financial_stage": "costbook_price",
        "target_kind": "unit_cost",
        "target_value": 10,
        "price_adjustment_status": "not_applicable_current_costbook",
        "price_adjustment_version": "not_applicable",
        "scope_bridge_status": "not_established",
        "scope_bridge_version": "",
        "scope_bridge_method": "",
        "currency": "USD",
        "scope_id": "paint__interior",
        "scope_namespace": "insurance_controlled_taxonomy",
        "scope_catalog_version": "insurance-costbook-taxonomy.v1",
        "source_scope_key": (
            "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
            "paint__interior"
        ),
        "canonical_scope_key": "",
        "native_scope_status": "approved",
        "category_normalized": "paint",
        "description_normalized": "Interior paint",
        "work_action": "replacement",
        "adjustment_semantic": "none",
        "raw_unit": "square_foot",
        "normalized_unit": "square_foot",
        "quantity": 1,
        "finish_tier": "standard",
        "material_class": "interior_paint",
        "crew_code": "",
        "crew_trade": "",
        "country": "US",
        "state": "",
        "county": "",
        "zip_code": "",
        "metro_area": "",
        "region_id": "",
        "geography_precision": "unknown",
        "eligible_for_geographic_effect": False,
        "evidence_family_id": f"family-{index}",
        "leakage_group_id": f"leakage-{index}",
        "identity_conflict_group_id": "",
        "estimator_use": "supervised_target",
        "training_eligible": True,
        "evaluation_eligible": True,
        "estimator_eligible": True,
        "compatibility_status": "compatible",
        "compatibility_partition": partition,
        "reason_codes": "",
        "effective_period": "2026-Q2",
        "source_artifact_sha256": "f" * 64,
        "upstream_source_artifact_sha256": "f" * 64,
        "source_locator": "governed-test-fixture",
        "raw_disposition": "training",
    }
    if partition == "scope_job_cost":
        row.update(
            source_system="faster_freedom",
            source_role="static_catalog_prior",
            financial_stage="investor_planning_prior",
            estimator_use="prior_anchor",
            training_eligible=False,
            evaluation_eligible=False,
            scope_namespace="faster_freedom",
            source_scope_key="faster_freedom:scope-catalog.v1:paint__interior",
            price_adjustment_status="approved",
        )
    return row


def _artifact(partition: str = "base_unit_cost") -> dict[str, object]:
    admitted = govern_canonical_evidence(
        pd.DataFrame([_row(0, partition=partition), _row(1, partition=partition)])
    ).admitted
    return UnifiedPricingEstimator().fit_admitted(admitted).to_artifact(
        evidence_frame_sha256=_HASHES["canonical_evidence"]
    )


def _request(partition: str = "base_unit_cost") -> UnifiedPricingRequest:
    return UnifiedPricingRequest(
        compatibility_partition=partition,
        target_kind="unit_cost",
        normalized_unit="square_foot",
        quantity=2,
        source_scope_key=(
            "faster_freedom:scope-catalog.v1:paint__interior"
            if partition == "scope_job_cost"
            else (
                "insurance_controlled_taxonomy:insurance-costbook-taxonomy.v1:"
                "paint__interior"
            )
        ),
        scope_namespace=(
            "faster_freedom"
            if partition == "scope_job_cost"
            else "insurance_controlled_taxonomy"
        ),
        source_system=(
            "faster_freedom"
            if partition == "scope_job_cost"
            else "insurance_2026_q2"
        ),
        category_normalized="paint",
        work_action="replacement",
        finish_tier="standard",
        material_class="interior_paint",
    )


def _policy(
    *,
    partition: str = "base_unit_cost",
    classification: str = "rejected",
    evaluation_decision: str = "not_promoted",
    blockers: list[str] | None = None,
    production_promotion: dict[str, Any] | None = None,
) -> dict[str, object]:
    return {
        "schema_version": HEAD_SERVING_POLICY_VERSION,
        "compatibility_partition": partition,
        "head_role": (
            "job_scope_planning_prior"
            if partition == "scope_job_cost"
            else "all_in_unit_cost_predictive"
        ),
        "classification": classification,
        "evaluation_decision": evaluation_decision,
        "decision_reason_codes": ["severe_mae_regression_on_important_scope"],
        "production_blockers": (
            ["no_recorded_human_production_promotion_decision"]
            if blockers is None
            else blockers
        ),
        "evaluation_version": "unified-pricing-head-evaluation.v1",
        "release_version": "test-release.v1",
        "artifact_hash_bindings": {
            name: {
                "requirement": HEAD_ARTIFACT_DEPENDENCIES[partition][name],
                "sha256": (
                    digest
                    if HEAD_ARTIFACT_DEPENDENCIES[partition][name]
                    != "not_applicable"
                    else None
                ),
            }
            for name, digest in _HASHES.items()
        },
        "production_promotion": production_promotion,
    }


def _promotion(partition: str = "base_unit_cost") -> dict[str, object]:
    return {
        "decision": "production_promoted",
        "decision_id": "reviewed-test-promotion-v1",
        "reviewer_id": "pricing_governance_reviewer",
        "reviewed_at": datetime(2026, 8, 23, tzinfo=timezone.utc).isoformat(),
        "compatibility_partition": partition,
        "evaluation_version": "unified-pricing-head-evaluation.v1",
        "release_version": "test-release.v1",
        "artifact_hashes": {
            name: digest
            for name, digest in _HASHES.items()
            if HEAD_ARTIFACT_DEPENDENCIES[partition][name] != "not_applicable"
        },
    }


def _adapter(policy: dict[str, object], *, mode: str) -> UnifiedPricingServingAdapter:
    partition = str(policy["compatibility_partition"])
    return UnifiedPricingServingAdapter(
        _artifact(partition),
        head_policies={partition: policy},
        serving_mode=mode,
    )


def test_rejected_head_abstains_in_governed_mode_instead_of_returning_money() -> None:
    response = _adapter(_policy(), mode=GOVERNED_RECOMMENDATION).estimate(_request())

    assert response.status == "abstained"
    assert response.extended_estimate is None
    assert response.abstention_reason == "head_not_production_promoted"
    assert response.trust_label == "Candidate estimate"
    assert response.lineage["head_class"] == "rejected"
    assert response.lineage["production_blockers"]


def test_artifact_without_head_policy_fails_closed_by_default() -> None:
    response = UnifiedPricingServingAdapter(_artifact()).estimate(_request())

    assert response.status == "abstained"
    assert response.extended_estimate is None
    assert response.abstention_reason == "invalid_production_promotion_evidence"
    assert response.lineage["policy_validation_error"] == (
        "missing_head_serving_policy"
    )


def test_rejected_head_is_candidate_only_in_explicit_research_mode() -> None:
    response = _adapter(_policy(), mode=INTERNAL_RESEARCH).estimate(_request())

    assert response.status == "estimated"
    assert response.extended_estimate == 20
    assert response.trust_label == "Candidate estimate"
    assert response.lineage["serving_mode"] == INTERNAL_RESEARCH


def test_prior_only_head_is_a_planning_prior_only_in_research_mode() -> None:
    policy = _policy(
        partition="scope_job_cost",
        classification="prior_only",
        blockers=["no_final_paid_rehab_outcome_truth"],
    )
    request = _request("scope_job_cost")
    governed = _adapter(policy, mode=GOVERNED_RECOMMENDATION).estimate(request)
    research = _adapter(policy, mode=INTERNAL_RESEARCH).estimate(request)

    assert governed.status == "abstained"
    assert research.status == "estimated"
    assert research.trust_label == "Planning prior"
    assert "observed" not in research.trust_label.casefold()
    assert "recommended" not in research.trust_label.casefold()


def test_valid_reviewer_approved_hash_bound_fixture_can_be_recommended() -> None:
    policy = _policy(
        classification="eligible",
        evaluation_decision="internal_candidate",
        blockers=[],
        production_promotion=_promotion(),
    )
    response = _adapter(policy, mode=GOVERNED_RECOMMENDATION).estimate(_request())

    assert response.status == "estimated"
    assert response.trust_label == "Recommended allowance"
    assert response.lineage["promotion_decision"] == "production_promoted"
    assert response.lineage["artifact_hashes"] == _GOVERNED_HASHES
    assert "state_adjustment" not in response.lineage["artifact_hashes"]


def test_missing_malformed_stale_and_hash_tampered_promotions_fail_closed() -> None:
    cases: list[dict[str, object]] = []
    cases.append(
        _policy(
            classification="eligible",
            evaluation_decision="internal_candidate",
            blockers=[],
        )
    )
    malformed = _promotion()
    malformed.pop("reviewer_id")
    cases.append(
        _policy(
            classification="eligible",
            evaluation_decision="internal_candidate",
            blockers=[],
            production_promotion=malformed,
        )
    )
    stale = _promotion()
    stale["evaluation_version"] = "stale-evaluation.v0"
    cases.append(
        _policy(
            classification="eligible",
            evaluation_decision="internal_candidate",
            blockers=[],
            production_promotion=stale,
        )
    )
    tampered = _promotion()
    tampered["artifact_hashes"] = {**_HASHES, "model": "0" * 64}
    cases.append(
        _policy(
            classification="eligible",
            evaluation_decision="internal_candidate",
            blockers=[],
            production_promotion=tampered,
        )
    )

    for policy in cases:
        response = _adapter(policy, mode=GOVERNED_RECOMMENDATION).estimate(_request())
        assert response.status == "abstained"
        assert response.extended_estimate is None
        assert response.abstention_reason in {
            "head_not_production_promoted",
            "invalid_production_promotion_evidence",
        }


def test_hash_requirements_distinguish_required_optional_and_not_applicable() -> None:
    policy = _policy(
        classification="eligible",
        evaluation_decision="internal_candidate",
        blockers=[],
        production_promotion=_promotion(),
    )
    bindings = policy["artifact_hash_bindings"]
    assert isinstance(bindings, dict)
    response = _adapter(policy, mode=GOVERNED_RECOMMENDATION).estimate(_request())
    assert response.status == "estimated"

    inconsistent = deepcopy(policy)
    inconsistent["artifact_hash_bindings"]["state_adjustment"] = {
        "requirement": "required",
        "sha256": _HASHES["state_adjustment"],
    }
    inconsistent["production_promotion"]["artifact_hashes"][
        "state_adjustment"
    ] = _HASHES["state_adjustment"]
    response = _adapter(
        inconsistent, mode=GOVERNED_RECOMMENDATION
    ).estimate(_request())
    assert response.status == "abstained"
    assert response.lineage["policy_validation_error"] == (
        "inconsistent_state_adjustment_hash_requirement"
    )

    tampered = deepcopy(policy)
    tampered["production_promotion"]["artifact_hashes"]["model"] = "0" * 64
    response = _adapter(tampered, mode=GOVERNED_RECOMMENDATION).estimate(_request())
    assert response.status == "abstained"
    assert response.abstention_reason == "invalid_production_promotion_evidence"


def test_diagnostic_and_experimental_heads_are_research_only() -> None:
    for classification in ("diagnostic", "experimental"):
        policy = _policy(classification=classification)
        governed = _adapter(policy, mode=GOVERNED_RECOMMENDATION).estimate(
            _request()
        )
        research = _adapter(policy, mode=INTERNAL_RESEARCH).estimate(_request())
        assert governed.status == "abstained"
        assert research.status == "estimated"
        expected = (
            "Descriptive benchmark"
            if classification == "diagnostic"
            else "Candidate estimate"
        )
        assert research.trust_label == expected
        assert research.policy_eligibility is not None
        assert research.policy_eligibility.research_only is True


def test_stale_release_and_non_allowlisted_codes_fail_closed() -> None:
    stale = _policy(
        classification="eligible",
        evaluation_decision="internal_candidate",
        blockers=[],
        production_promotion=_promotion(),
    )
    stale["production_promotion"]["release_version"] = "other-release.v2"
    response = _adapter(stale, mode=GOVERNED_RECOMMENDATION).estimate(_request())
    assert response.status == "abstained"
    assert response.lineage["policy_validation_error"] == (
        "stale_production_promotion_release_version"
    )

    private_code = _policy()
    private_code["decision_reason_codes"] = ["tenant_123_failed"]
    response = _adapter(private_code, mode=INTERNAL_RESEARCH).estimate(_request())
    assert response.status == "abstained"
    assert response.lineage["policy_validation_error"] == (
        "non_allowlisted_decision_reason_code"
    )

    private_blocker = _policy()
    private_blocker["production_blockers"] = ["property_123_failed"]
    response = _adapter(
        private_blocker, mode=INTERNAL_RESEARCH
    ).estimate(_request())
    assert response.status == "abstained"
    assert response.lineage["policy_validation_error"] == (
        "non_allowlisted_production_blocker_code"
    )


def test_aggregate_promotion_summary_cannot_contradict_head_decisions() -> None:
    import pytest

    rejected = {"base_unit_cost": _policy()}
    expected = {
        "status": "no_production_heads_promoted",
        "production_promoted_heads": [],
    }
    assert production_promotion_summary(rejected) == expected
    validate_release_promotion_summary(
        {"production_promotion_summary": expected}, rejected
    )
    with pytest.raises(
        UnifiedPricingSafetyError,
        match="aggregate promotion summary contradicts",
    ):
        validate_release_promotion_summary(
            {
                "production_promotion_summary": {
                    "status": "head_specific_production_promotions",
                    "production_promoted_heads": ["base_unit_cost"],
                }
            },
            rejected,
        )


def test_consistent_future_promoted_aggregate_is_accepted() -> None:
    import pytest

    promoted = {
        "base_unit_cost": _policy(
            classification="eligible",
            evaluation_decision="internal_candidate",
            blockers=[],
            production_promotion=_promotion(),
        )
    }
    expected = {
        "status": "head_specific_production_promotions",
        "production_promoted_heads": ["base_unit_cost"],
    }
    assert production_promotion_summary(promoted) == expected
    validate_release_promotion_summary(
        {"production_promotion_summary": expected}, promoted
    )
    with pytest.raises(UnifiedPricingSafetyError, match="contradicts head decisions"):
        validate_release_promotion_summary(
            {
                "production_promotion_summary": {
                    "status": "no_production_heads_promoted",
                    "production_promoted_heads": [],
                }
            },
            promoted,
        )
    with pytest.raises(UnifiedPricingSafetyError, match="contradicts head decisions"):
        validate_release_promotion_summary(
            {
                "production_promotion_summary": {
                    "status": "head_specific_production_promotions",
                    "production_promoted_heads": ["material_unit_cost"],
                }
            },
            promoted,
        )


def test_dependency_registry_rejects_per_record_reclassification() -> None:
    import pytest

    policy = _policy()
    policy["artifact_hash_bindings"]["model"]["requirement"] = "optional"
    with pytest.raises(
        UnifiedPricingSafetyError, match="inconsistent_model_hash_requirement"
    ):
        validate_head_serving_policies({"base_unit_cost": policy})


def test_release_builder_never_synthesizes_production_promotion() -> None:
    decision = {
        "compatibility_partition": "base_unit_cost",
        "classification": "eligible",
        "decision": "internal_candidate",
        "reason_codes": [
            "internal_candidate_only_not_a_production_or_accuracy_claim"
        ],
    }
    evaluation = {
        "head_evaluation_report_version": "unified-pricing-head-evaluation.v1",
        "heads": {
            "base_unit_cost": {
                "readiness": {
                    "head_role": "all_in_unit_cost_predictive",
                    "classification": "eligible",
                    "production_blockers": [],
                },
                "promotion_decision": decision,
            }
        },
        "head_promotion_decisions": {"base_unit_cost": decision},
    }
    policies = build_head_serving_policies(
        evaluation,
        release_version="test-release.v1",
        artifact_hashes=_HASHES,
    )
    assert policies["base_unit_cost"]["production_promotion"] is None
    response = _adapter(
        policies["base_unit_cost"], mode=GOVERNED_RECOMMENDATION
    ).estimate(_request())
    assert response.status == "abstained"


def test_policy_private_field_is_rejected_not_copied() -> None:
    import pytest

    policy = _policy()
    policy["reviewer_email"] = "private@example.com"
    with pytest.raises(
        UnifiedPricingSafetyError,
        match="non_allowlisted_head_serving_policy_field",
    ):
        validate_head_serving_policies({"base_unit_cost": policy})


def test_diagnostic_dependency_profile_accepts_optional_and_not_applicable() -> None:
    policy = _policy(
        partition="historical_transaction_total",
        classification="diagnostic",
    )
    validate_head_serving_policies({"historical_transaction_total": policy})
    bindings = policy["artifact_hash_bindings"]
    assert bindings["canonical_evidence"]["requirement"] == "optional"
    assert bindings["state_adjustment"] == {
        "requirement": "not_applicable",
        "sha256": None,
    }


def test_public_response_lineage_is_allowlisted() -> None:
    response = _adapter(_policy(), mode=INTERNAL_RESEARCH).estimate(_request())
    forbidden = {
        "path",
        "source_record_id",
        "evidence_record_id",
        "tenant_id",
        "property_id",
        "reviewer_email",
    }

    assert forbidden.isdisjoint(response.lineage)
    assert response.evidence_sources_used == ("Insurance Q2 costbook",)
    assert "insurance_2026_q2" not in str(response.lineage)
    assert "Insurance Q2 costbook" in response.lineage["source_lineage"]
    assert set(response.lineage).issuperset(
        {
            "selected_head",
            "head_class",
            "promotion_decision",
            "decision_reason_codes",
            "evaluation_version",
            "artifact_hashes",
            "production_blockers",
        }
    )


def test_non_allowlisted_source_name_abstains_without_leaking_it() -> None:
    artifact = _artifact()
    cell = artifact["heads"]["base_unit_cost"]["lookup_levels"][0]["cells"][0]
    cell["source_systems"] = ["private_customer_export_2026"]
    head = artifact["heads"]["base_unit_cost"]
    head["source_lineage"] = {
        "private_customer_export_2026": {
            "source_artifact_sha256s": ["1" * 64]
        }
    }
    response = UnifiedPricingServingAdapter(
        artifact,
        head_policies={"base_unit_cost": _policy()},
        serving_mode=INTERNAL_RESEARCH,
    ).estimate(_request())

    assert response.status == "abstained"
    assert response.abstention_reason == "cell_source_lineage_not_public"
    assert "private_customer_export_2026" not in str(response.lineage)


def test_private_path_like_source_lineage_values_are_removed() -> None:
    artifact = _artifact()
    source_lineage = artifact["heads"]["base_unit_cost"]["source_lineage"]
    source_lineage["insurance_2026_q2"]["source_versions"].append(
        "/private/customer/export.csv"
    )
    response = UnifiedPricingServingAdapter(
        artifact,
        head_policies={"base_unit_cost": _policy()},
        serving_mode=INTERNAL_RESEARCH,
    ).estimate(_request())

    assert response.status == "estimated"
    assert "/private/customer/export.csv" not in str(response.lineage)

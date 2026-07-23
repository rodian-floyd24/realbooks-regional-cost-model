from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.governance import pilot_baseline as pilot
from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing import serving_policy as sp
from realbooks_cost_model.serving.estimate_service import (
    ESTIMATE_RESPONSE_SCHEMA_VERSION,
    EstimateRequest,
    EstimateResponse,
    serve_estimate,
)


ARTIFACT = Path("artifacts/positive_billing_estimator.json")


@pytest.fixture(scope="module")
def estimator() -> pb.PositiveBillingEstimator:
    return pb.load_estimator(ARTIFACT)


@pytest.mark.parametrize(
    ("category", "subcategory", "tier", "status", "available"),
    [
        (
            "contractor_labor",
            "general_contractor",
            pb.EvidenceTier.supported_subcategory,
            sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE,
            True,
        ),
        (
            "contractor_labor",
            "handyman",
            pb.EvidenceTier.partially_pooled_subcategory,
            sp.ProductStatus.LOW_CONFIDENCE_PLANNING_ESTIMATE,
            True,
        ),
        (
            "contractor_labor",
            "not_in_artifact",
            pb.EvidenceTier.parent_category_fallback,
            sp.ProductStatus.CATEGORY_LEVEL_PLANNING_ESTIMATE,
            True,
        ),
        (
            "not_in_artifact",
            "anything",
            pb.EvidenceTier.global_fallback,
            sp.ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE,
            False,
        ),
    ],
)
def test_central_policy_maps_each_evidence_tier(
    estimator,
    category,
    subcategory,
    tier,
    status,
    available,
) -> None:
    prediction = estimator.predict(category, subcategory)
    decision = sp.apply_positive_billing_serving_policy(prediction)
    assert prediction.evidence_tier == tier
    assert decision.product_status == status
    assert decision.estimate_available is available
    if available:
        assert decision.point_estimate is not None
        assert decision.interval_low is not None
        assert decision.interval_high is not None
    else:
        assert decision.point_estimate is None
        assert decision.interval_low is None
        assert decision.interval_high is None
        assert decision.interval_utility.severity == iu.IntervalSeverity.NOT_AVAILABLE
        assert decision.descriptive_reference_value is not None


def _global_response(estimator: pb.PositiveBillingEstimator) -> EstimateResponse:
    transactions = pd.DataFrame(
        [
            {
                "service_category": "contractor_labor",
                "sub_category": "general_contractor",
                "amount": 100.0,
                "source_type": "live_transaction",
                "zip_code": "34293",
            }
        ]
    )
    return serve_estimate(
        EstimateRequest(
            location="34293",
            service_category="not_in_artifact",
            sub_category="anything",
        ),
        transactions,
        pd.DataFrame(),
        positive_billing_estimator=estimator,
    )


def test_global_abstention_precedes_interval_utility_and_serializes_versions(
    estimator,
) -> None:
    response = _global_response(estimator)
    payload = response.model_dump(mode="json")
    assert payload["estimate_available"] is False
    assert payload["predicted_cost"] is None
    assert payload["range"] == {"low": None, "high": None, "currency": "USD"}
    assert payload["interval_utility"]["severity"] == "NOT_AVAILABLE"
    assert payload["descriptive_reference"]["label"] == (
        sp.DESCRIPTIVE_REFERENCE_LABEL
    )
    assert payload["schema_version"] == ESTIMATE_RESPONSE_SCHEMA_VERSION
    assert payload["serving_policy_version"] == sp.SERVING_POLICY_VERSION
    assert payload["evidence_policy_version"] == sp.EVIDENCE_POLICY_VERSION
    assert payload["feature_contract_version"] == sp.FEATURE_CONTRACT_VERSION
    assert payload["interval_policy_version"] == iu.INTERVAL_UTILITY_POLICY_VERSION
    assert payload["pilot_baseline_id"] == pilot.PILOT_BASELINE_ID


def test_v5_contract_rejects_numeric_global_abstention(estimator) -> None:
    payload = _global_response(estimator).model_dump(mode="json")
    payload["estimate_available"] = True
    payload["predicted_cost"] = 123.0
    payload["range"] = {"low": 1.0, "high": 999.0, "currency": "USD"}
    with pytest.raises(ValidationError, match="cannot mark an estimate available"):
        EstimateResponse.model_validate(payload)


def test_v5_contract_rejects_tier_status_mismatch(estimator) -> None:
    payload = _global_response(estimator).model_dump(mode="json")
    payload["product_status"] = sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE.value
    with pytest.raises(ValidationError, match="requires product_status"):
        EstimateResponse.model_validate(payload)


def test_v4_global_response_migrates_without_exposing_old_number(estimator) -> None:
    current = _global_response(estimator).model_dump(mode="json")
    current.update(
        {
            "schema_version": "4.0.0",
            "interval_policy_version": iu.LEGACY_INTERVAL_UTILITY_POLICY_VERSION,
            "interval_utility": iu.evaluate_interval_utility_v1(
                140.08, 13.51, 799.42
            ).to_dict(),
            "estimate_available": True,
            "product_status": sp.ProductStatus.PLANNING_ESTIMATE_AVAILABLE.value,
            "predicted_cost": 140.08,
            "range": {"low": 13.51, "high": 799.42, "currency": "USD"},
            "historical_range": {
                "low": 20.0,
                "high": 700.0,
                "n": 100,
                "level": "global",
                "method": "historical_p10_p90",
            },
            "descriptive_reference": None,
        }
    )
    migrated = EstimateResponse.model_validate(current)
    assert migrated.schema_version == ESTIMATE_RESPONSE_SCHEMA_VERSION
    assert migrated.source_schema_version == "4.0.0"
    assert not migrated.estimate_available
    assert migrated.predicted_cost is None
    assert migrated.range.low is None and migrated.range.high is None
    assert migrated.interval_utility.severity == "NOT_AVAILABLE"
    assert migrated.interval_policy_version == iu.LEGACY_INTERVAL_UTILITY_POLICY_VERSION
    assert migrated.pilot_baseline_id == "legacy_not_pilot"
    assert migrated.descriptive_reference is not None
    assert migrated.descriptive_reference.value == 140.08
    assert migrated.descriptive_reference.label == sp.DESCRIPTIVE_REFERENCE_LABEL


def test_policy_language_does_not_claim_optional_fields_change_current_estimate(
    estimator,
) -> None:
    decision = sp.apply_positive_billing_serving_policy(
        estimator.predict("contractor_labor", "general_contractor")
    )
    disclosure = " ".join(
        [
            decision.interval_utility.explanation,
            decision.interval_utility.next_action,
            *decision.interval_utility.requested_next_information,
        ]
    ).lower()
    assert "may not change the current estimate" in disclosure
    assert "uses only category and subcategory" in disclosure

"""Stage-2 exit tests: the callable estimator service.

The spec's three required cases: (a) well-supported, (b) low-support,
(c) fallback-to-geography — each must expose the correct fallback_level,
warnings, and manual_review. Plus contract validation and route thinness.
"""

from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.pricing.serving_policy import (
    DESCRIPTIVE_REFERENCE_LABEL,
    ProductStatus,
)
from realbooks_cost_model.serving.estimate_service import (
    EstimateGrain,
    EstimateRequest,
    EstimateUseTier,
    JobContext,
    decide_next_action,
    estimate_route,
    responses_frame_schema,
    serve_estimate,
)


def _tx(zip_code: str, n: int, category: str = "repairs_maintenance",
        sub: str | None = "general_materials", base: float = 100.0) -> pd.DataFrame:
    return pd.DataFrame([
        {"service_category": category, "sub_category": sub, "amount": base + i,
         "zip_code": zip_code, "source_type": "live_transaction"} for i in range(n)
    ])


def _geo() -> pd.DataFrame:
    return pd.DataFrame([
        {"zip_code": "34293", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.02, "longitude": -82.24},
        {"zip_code": "34240", "county": "Sarasota", "cbsa": "North Port-Sarasota-Bradenton",
         "state": "FL", "latitude": 27.34, "longitude": -82.35},
    ])


def _request(**overrides) -> EstimateRequest:
    base = {"location": "34293", "service_category": "repairs_maintenance",
            "sub_category": "general_materials"}
    base.update(overrides)
    return EstimateRequest(**base)


def test_case_a_well_supported() -> None:
    response = serve_estimate(
        _request(purchase_channel="retail_materials"), _tx("34293", 40), _geo())
    assert response.fallback_level == "supported_subcategory"
    assert response.evidence_tier.value == "supported_subcategory"
    assert response.predicted_cost is not None
    assert response.range.low is not None and response.range.low < response.range.high
    assert response.support.real_rows == 32  # proper point-fit partition only
    assert response.manual_review
    assert "concentrated" in response.manual_review_reasons[0]
    assert response.provenance.source_type_counts == {"live_transaction": 40}
    assert response.provenance.baseline_taxonomy_level == "supported_subcategory"
    assert response.estimate_grain == EstimateGrain.individual_expense
    assert response.interval_method == "fixed_tail_log_split_conformal_90pct"
    assert response.historical_range is not None
    assert response.manual_review_reasons == [
        "scope evidence is concentrated in too few properties"
    ]
    assert response.fallback_trace
    assert response.estimate_use_tier == EstimateUseTier.written_quote_required
    assert response.resolver_version != "unknown"
    assert response.schema_version == "5.0.0"
    assert response.pilot_baseline_id == "not_pilot_baseline"
    assert response.estimate_available
    assert response.product_status == ProductStatus.PLANNING_ESTIMATE_AVAILABLE
    assert response.model_version
    assert response.data_snapshot_date == "unknown"


def test_case_b_low_support() -> None:
    response = serve_estimate(_request(), _tx("34293", 6), _geo())
    assert response.product_status == ProductStatus.LOW_CONFIDENCE_PLANNING_ESTIMATE
    assert response.manual_review
    assert any("support below threshold" in w or "low" in w.lower() for w in response.warnings)
    assert response.support.real_rows == 4
    # support too small for any geo tier: baseline tier serves it
    assert response.fallback_level == "partially_pooled_subcategory"


def test_case_c_geography_is_diagnostic_only() -> None:
    # data lives in 34293; request 34240 (same county) with enough rows for
    # a broader tier but none at the requested ZIP
    tx = _tx("34293", 40, sub=None)
    response = serve_estimate(_request(location="34240", sub_category=None), tx, _geo())
    comparison = serve_estimate(_request(location="34293", sub_category=None), tx, _geo())
    assert response.fallback_level == "parent_category_fallback"
    assert response.product_status == ProductStatus.CATEGORY_LEVEL_PLANNING_ESTIMATE
    assert response.predicted_cost == comparison.predicted_cost
    assert response.geography_diagnostic.production_weight == 0
    assert not response.geography_diagnostic.used_in_point_estimate


def test_request_contract_rejects_bad_location_and_extras() -> None:
    with pytest.raises(ValidationError):
        EstimateRequest(location="9021", service_category="plumbing")
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293; DROP TABLE", service_category="plumbing")
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293", service_category="plumbing", extra_field=1)
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293", service_category="plumbing",
                        purchase_channel="guessed")
    with pytest.raises(ValidationError):
        EstimateRequest(location="34293", service_category=None)


def test_operational_intake_is_validated_captured_and_not_a_model_feature() -> None:
    tx = _tx("34293", 80)
    baseline = serve_estimate(_request(), tx, _geo())
    request = _request(
        job_context=JobContext(
            quantity=12,
            unit="SQFT",
            room=" Kitchen ",
            building_system="plumbing",
            finish_quality_tier="premium",
            work_action="replace",
            cost_composition="labor_and_material",
            project_id="project_fixture",
            property_id="property_fixture",
        )
    )
    enriched = serve_estimate(request, tx, _geo())
    assert enriched.predicted_cost == baseline.predicted_cost
    assert enriched.range == baseline.range
    assert enriched.scope_interpretation.current_model_features == [
        "service_category",
        "sub_category",
    ]
    assert enriched.scope_interpretation.declared_scope == {
        "quantity": 12.0,
        "unit": "sqft",
        "room": "Kitchen",
        "building_system": "plumbing",
        "finish_quality_tier": "premium",
        "work_action": "replace",
        "cost_composition": "labor_and_material",
        "project_id": "project_fixture",
        "property_id": "property_fixture",
    }


@pytest.mark.parametrize(
    "context",
    [
        {"unit": "square_feet_guess"},
        {"finish_quality_tier": "ultra"},
        {"work_action": "demolish"},
        {"cost_composition": "materials_maybe"},
        {"quantity": -1},
    ],
)
def test_invalid_operational_intake_is_rejected(context) -> None:
    with pytest.raises(ValidationError):
        JobContext(**context)


def test_unknown_category_uses_explicit_global_fallback() -> None:
    response = serve_estimate(
        _request(service_category="unseen_category", sub_category="unseen"),
        _tx("34293", 40),
        _geo(),
    )
    assert response.evidence_tier.value == "global_fallback"
    assert response.fallback_level == "global_fallback"
    assert not response.estimate_available
    assert response.product_status == ProductStatus.ABSTAIN_INSUFFICIENT_EVIDENCE
    assert response.predicted_cost is None
    assert response.range.low is None
    assert response.range.high is None
    assert response.historical_range is None
    assert response.descriptive_reference is not None
    assert response.descriptive_reference.label == DESCRIPTIVE_REFERENCE_LABEL
    assert response.descriptive_reference.value is not None
    assert response.interval_utility.severity == "NOT_AVAILABLE"
    assert response.category_support_n == 0
    assert "global fallback" in response.fallback_reason


def test_city_location_served_honestly_without_geo_support() -> None:
    response = serve_estimate(
        _request(location="Sarasota"), _tx("34293", 40), _geo())
    assert response.geography_diagnostic.geographic_precision == "city_unresolved"
    assert response.predicted_cost is not None  # category baseline still serves


def test_route_is_transport_plus_validation_only() -> None:
    out = estimate_route(
        {"location": "34293", "service_category": "repairs_maintenance",
         "sub_category": "general_materials"},
        _tx("34293", 40), _geo())
    assert isinstance(out, dict) and out["fallback_level"] == "supported_subcategory"
    with pytest.raises(ValidationError):
        estimate_route({"location": "!!", "service_category": "x" * 100},
                       _tx("34293", 5), _geo())


def test_responses_frame_schema_validates_batch() -> None:
    rows = []
    for n, loc in ((40, "34293"), (6, "34293")):
        r = serve_estimate(_request(location=loc), _tx("34293", n), _geo())
        rows.append({
            "predicted_cost": r.predicted_cost, "fallback_level": r.fallback_level,
            "manual_review": r.manual_review, "confidence_level": r.confidence.level,
            "support_real_rows": r.support.real_rows,
        })
    responses_frame_schema().validate(pd.DataFrame(rows))


def _job_table() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "service_category": "repairs_maintenance",
                "job_type": "project_episode",
                "job_total_amount": 500.0 + 20 * i,
            }
            for i in range(35)
        ]
        + [
            {
                "service_category": "utilities",
                "job_type": "recurring_service_stream",
                "job_total_amount": 100.0 + i,
            }
            for i in range(40)
        ]
    )


def test_grain_selector_routes_to_distinct_estimators() -> None:
    project = serve_estimate(
        _request(estimate_grain="project_task", sub_category=None),
        _tx("34293", 40),
        _geo(),
        job_table=_job_table(),
        data_snapshot_date="2026-07-14",
    )
    assert project.estimate_grain == EstimateGrain.project_task
    assert project.fallback_level == "manual_review_required"
    assert project.interval_method == "not_available_descriptive_only"
    assert "job-episode" in project.model_version
    assert project.support.real_rows == 35
    assert project.predicted_cost is None
    assert project.historical_range is not None
    assert project.data_snapshot_date == "2026-07-14"

    recurring = serve_estimate(
        _request(
            estimate_grain="recurring_service",
            service_category="utilities",
            sub_category=None,
        ),
        _tx("34293", 40),
        _geo(),
        job_table=_job_table(),
    )
    assert recurring.estimate_grain == EstimateGrain.recurring_service
    assert recurring.fallback_level == "manual_review_required"
    assert recurring.interval_method == "not_available_descriptive_only"
    assert "recurring-billing" in recurring.model_version
    assert recurring.support.real_rows == 40
    assert recurring.predicted_cost is None


def test_non_line_item_grain_requires_job_table() -> None:
    with pytest.raises(ValueError, match="job_table is required"):
        serve_estimate(
            _request(estimate_grain="project_task"),
            _tx("34293", 40),
            _geo(),
        )


@pytest.mark.parametrize(
    ("point", "confidence", "reasons", "support", "expected"),
    [
        (None, "none", ["missing"], 0, EstimateUseTier.manual_review),
        (100.0, "low", ["wide"], 50, EstimateUseTier.written_quote_required),
        (100.0, "medium", ["wide"], 50, EstimateUseTier.manual_review),
        (100.0, "medium", [], 50, EstimateUseTier.planning_allowance),
    ],
)
def test_decision_guidance_precedence(
    point: float | None,
    confidence: str,
    reasons: list[str],
    support: int,
    expected: EstimateUseTier,
) -> None:
    tier, guidance = decide_next_action(
        predicted_cost=point,
        interval_low=50.0,
        interval_high=200.0,
        confidence_level=confidence,
        manual_review_reasons=reasons,
        support_count=support,
    )
    assert tier == expected
    assert guidance.code == expected.value
    assert guidance.recommend_upper_allowance is (
        expected == EstimateUseTier.planning_allowance
    )

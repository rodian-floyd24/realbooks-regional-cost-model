from __future__ import annotations

from decimal import Decimal

import pytest

from realbooks_cost_model.pricing.component_breakdown import (
    ComponentBreakdownError,
    build_component_breakdown,
)
from realbooks_cost_model.pricing.unified_serving import UnifiedPricingResponse
from realbooks_cost_model.pricing.unified_serving import (
    GOVERNED_RECOMMENDATION,
    HEAD_SERVING_POLICY_VERSION,
    SERVING_RESPONSE_VERSION,
    ValidatedPolicyEligibility,
)


def _response(
    name: str,
    unit: str,
    extended: str,
    *,
    quantity: str = "2",
    currency: str | None = "USD",
    support_count: int = 3,
    governed_eligible: bool = True,
    head_class: str = "eligible",
) -> UnifiedPricingResponse:
    selected_head = "base_unit_cost" if name == "base" else f"{name}_unit_cost"
    policy = ValidatedPolicyEligibility(
        schema_version=SERVING_RESPONSE_VERSION,
        head_policy_version=HEAD_SERVING_POLICY_VERSION,
        serving_mode=GOVERNED_RECOMMENDATION,
        selected_head=selected_head,
        head_role="all_in" if name == "base" else "explanatory_component",
        head_class=head_class,
        evaluation_decision="internal_candidate",
        promotion_decision=(
            "production_promoted" if governed_eligible else "not_promoted"
        ),
        promotion_decision_id=("test-promotion" if governed_eligible else None),
        production_promoted=governed_eligible,
        governed_eligible=governed_eligible,
        research_only=False,
        release_version="test-release.v2",
        evaluation_version="test-evaluation.v1",
        artifact_hashes={"model": "a" * 64},
        policy_fingerprint=(name[0] * 64 if name[0] in "abcdef" else "f" * 64),
        release_manifest_sha256="e" * 64,
    )
    return UnifiedPricingResponse(
        status="estimated",
        unit_estimate=Decimal(unit),
        quantity=Decimal(quantity),
        extended_estimate=Decimal(extended),
        value_unit="USD/each",
        currency=currency,
        fallback_level=f"{name}_cell",
        support_count=support_count,
        family_count=support_count,
        source_count=1,
        evidence_sources_used=(f"{name}_source",),
        abstention_reason=None,
        lineage={
            "component": name,
            "artifact": f"{name}.v1",
            "selected_head": selected_head,
            "production_blockers": (
                []
                if governed_eligible
                else ["no_recorded_human_production_promotion_decision"]
            ),
        },
        policy_eligibility=policy,
        calculation_fingerprint="d" * 64,
    )


def test_exact_components_reconcile_with_decimal_half_up_rounding() -> None:
    base = _response("base", "100.005", "200.005", support_count=11)
    result = build_component_breakdown(
        base,
        labor=_response("labor", "25.005", "50.005", support_count=7),
        material=_response("material", "50.00", "100.00"),
        equipment=_response("equipment", "24.995", "49.995"),
    )

    assert result.status == "reconciled"
    assert result.availability == "complete"
    assert result.reconciliation_method == "exact"
    assert result.all_in_unit_estimate == Decimal("100.01")
    assert result.all_in_extended_estimate == Decimal("200.01")
    assert result.labor.unit_estimate == Decimal("25.01")
    assert result.equipment.extended_estimate == Decimal("50.00")
    assert result.other.unit_estimate == Decimal("0.00")
    assert result.component_unit_total == result.all_in_unit_estimate
    assert result.component_extended_total == result.all_in_extended_estimate
    assert result.labor.support_count == 7
    assert result.labor.family_count == 7
    assert result.labor.lineage["artifact"] == "labor.v1"
    assert result.base_support_count == 11
    assert result.base_family_count == 11


def test_underallocated_components_assign_residual_to_other() -> None:
    result = build_component_breakdown(
        _response("base", "100.00", "250.00", quantity="2.5"),
        labor=_response("labor", "20.00", "50.00", quantity="2.5"),
        material=_response("material", "30.00", "75.00", quantity="2.5"),
        equipment=_response("equipment", "10.00", "25.00", quantity="2.5"),
    )

    assert result.reconciliation_method == "residual_to_other"
    assert result.other.unit_estimate == Decimal("40.00")
    assert result.other.extended_estimate == Decimal("100.00")
    assert result.other.availability == "derived"
    assert result.other.support_count == 0
    assert result.component_unit_total == Decimal("100.00")
    assert result.component_extended_total == Decimal("250.00")
    assert result.unit_reconciliation_delta == Decimal("0.00")
    assert result.extended_reconciliation_delta == Decimal("0.00")


def test_oversubscribed_independent_components_are_scaled_not_added() -> None:
    result = build_component_breakdown(
        _response("base", "100.00", "200.00"),
        labor=_response("labor", "80.00", "160.00"),
        material=_response("material", "30.00", "60.00"),
        equipment=_response("equipment", "0.00", "0.00"),
    )

    assert result.reconciliation_method == "proportional_scale_to_all_in_base"
    assert result.labor.status == "scaled"
    assert result.labor.source_unit_estimate == Decimal("80.00")
    assert result.labor.unit_estimate == Decimal("72.73")
    assert result.material.unit_estimate == Decimal("27.27")
    assert result.labor.extended_estimate == Decimal("145.45")
    assert result.material.extended_estimate == Decimal("54.55")
    assert result.labor.unit_reconciliation_factor == Decimal("100") / Decimal(
        "110"
    )
    assert result.other.unit_estimate == Decimal("0.00")
    assert result.component_unit_total == result.all_in_unit_estimate
    assert result.component_extended_total == result.all_in_extended_estimate
    assert result.all_in_extended_estimate == Decimal("200.00")


def test_missing_components_stay_unavailable_and_labor_is_never_fabricated() -> None:
    result = build_component_breakdown(
        _response("base", "12.34", "37.02", quantity="3")
    )

    assert result.availability == "none"
    assert result.reconciliation_method == "base_only_residual"
    for component in (result.labor, result.material, result.equipment):
        assert component.availability == "unavailable"
        assert component.status == "not_provided"
        assert component.source_unit_estimate is None
        assert component.source_extended_estimate is None
        assert component.unit_estimate == Decimal("0.00")
        assert component.extended_estimate == Decimal("0.00")
    assert result.labor.support_count == 0
    assert result.labor.lineage == {}
    assert result.other.unit_estimate == Decimal("12.34")
    assert result.other.extended_estimate == Decimal("37.02")


def test_invalid_currency_and_quantity_fail_closed() -> None:
    with pytest.raises(ComponentBreakdownError, match="currency"):
        build_component_breakdown(
            _response("base", "10.00", "20.00", currency="EUR")
        )
    with pytest.raises(ComponentBreakdownError, match="quantity"):
        build_component_breakdown(
            _response("base", "10.00", "0.00", quantity="0")
        )
    with pytest.raises(ComponentBreakdownError, match="quantity must match"):
        build_component_breakdown(
            _response("base", "10.00", "20.00"),
            labor=_response("labor", "5.00", "15.00", quantity="3"),
        )
    with pytest.raises(ComponentBreakdownError, match="currency"):
        build_component_breakdown(
            _response("base", "10.00", "20.00"),
            labor=_response("labor", "5.00", "10.00", currency="CAD"),
        )


def test_rejected_estimated_component_contributes_zero_in_governed_mode() -> None:
    result = build_component_breakdown(
        _response("base", "100.00", "200.00"),
        labor=_response(
            "labor",
            "40.00",
            "80.00",
            governed_eligible=False,
            head_class="rejected",
        ),
    )

    assert result.labor.availability == "unavailable"
    assert result.labor.status == "policy_ineligible"
    assert result.labor.source_extended_estimate is None
    assert result.labor.extended_estimate == Decimal("0.00")
    assert result.other.extended_estimate == Decimal("200.00")


def test_component_context_mismatch_is_rejected() -> None:
    labor = _response("labor", "40.00", "80.00")
    assert labor.policy_eligibility is not None
    from dataclasses import replace

    labor = replace(
        labor,
        policy_eligibility=replace(
            labor.policy_eligibility,
            release_version="different-release.v2",
        ),
    )
    with pytest.raises(ComponentBreakdownError, match="release version"):
        build_component_breakdown(
            _response("base", "100.00", "200.00"), labor=labor
        )


@pytest.mark.parametrize(
    ("policy_field", "replacement", "message"),
    [
        ("head_policy_version", "other-policy.v9", "policy version"),
        ("evaluation_version", "other-evaluation.v9", "evaluation version"),
    ],
)
def test_component_policy_context_fields_are_bound(
    policy_field: str,
    replacement: str,
    message: str,
) -> None:
    from dataclasses import replace

    labor = _response("labor", "40.00", "80.00")
    assert labor.policy_eligibility is not None
    labor = replace(
        labor,
        policy_eligibility=replace(
            labor.policy_eligibility,
            **{policy_field: replacement},
        ),
    )
    with pytest.raises(ComponentBreakdownError, match=message):
        build_component_breakdown(
            _response("base", "100.00", "200.00"), labor=labor
        )


def test_component_calculation_fingerprint_is_bound() -> None:
    from dataclasses import replace

    labor = replace(
        _response("labor", "40.00", "80.00"),
        calculation_fingerprint="0" * 64,
    )
    with pytest.raises(ComponentBreakdownError, match="calculation fingerprint"):
        build_component_breakdown(
            _response("base", "100.00", "200.00"), labor=labor
        )

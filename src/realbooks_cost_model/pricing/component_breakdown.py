"""Reconcile policy-eligible pricing components to an all-in estimate.

Labor, material, and equipment responses are arithmetic component allocations,
not accuracy evidence. They never increase the all-in base. Unavailable or
policy-ineligible components contribute nothing, and every unallocated cent is
assigned to an explicit ``other`` residual.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any, Literal, Mapping, Sequence

from realbooks_cost_model.pricing.unified_serving import (
    GOVERNED_RECOMMENDATION,
    INTERNAL_RESEARCH,
    UnifiedPricingResponse,
    ValidatedPolicyEligibility,
)


_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")
_ONE = Decimal("1")
COMPONENT_BREAKDOWN_VERSION = "pricing-component-breakdown.v2"

ComponentName = Literal["labor", "material", "equipment", "other"]
ComponentAvailability = Literal["available", "unavailable", "derived"]
BreakdownAvailability = Literal["complete", "partial", "none"]


class ComponentBreakdownError(ValueError):
    """Raised when serving responses cannot form a safe currency breakdown."""


@dataclass(frozen=True)
class ReconciledComponent:
    """One component after reconciliation to the all-in price.

    ``source_*`` values preserve the independently estimated component amount.
    They are ``None`` for unavailable components and for the derived residual,
    which makes it possible for callers to distinguish a real zero labor
    estimate from labor that was never estimated.
    """

    name: ComponentName
    availability: ComponentAvailability
    status: str
    source_unit_estimate: Decimal | None
    source_extended_estimate: Decimal | None
    unit_estimate: Decimal
    extended_estimate: Decimal
    unit_reconciliation_factor: Decimal | None
    extended_reconciliation_factor: Decimal | None
    support_count: int
    family_count: int
    source_count: int
    evidence_sources_used: tuple[str, ...]
    fallback_level: str
    abstention_reason: str | None
    lineage: Mapping[str, Any]
    evidence_class: str
    trust_label: str
    production_blockers: tuple[str, ...]
    policy_eligibility: ValidatedPolicyEligibility | None


@dataclass(frozen=True)
class ComponentBreakdown:
    """A cent-exact component explanation of one governed all-in response.

    The four component amounts always sum to ``all_in_unit_estimate`` and
    ``all_in_extended_estimate``.  ``status`` is ``"reconciled"`` for every
    successfully constructed result; invalid inputs raise
    :class:`ComponentBreakdownError` instead of producing a partial result.
    ``availability`` describes coverage of the three named component
    responses; any remaining allocation is reported separately as ``other``.
    """

    status: str
    availability: BreakdownAvailability
    reconciliation_method: str
    currency: str
    quantity: Decimal
    all_in_unit_estimate: Decimal
    all_in_extended_estimate: Decimal
    labor: ReconciledComponent
    material: ReconciledComponent
    equipment: ReconciledComponent
    other: ReconciledComponent
    unit_reconciliation_delta: Decimal
    extended_reconciliation_delta: Decimal
    base_support_count: int
    base_family_count: int
    base_source_count: int
    base_evidence_sources_used: tuple[str, ...]
    base_fallback_level: str
    base_lineage: Mapping[str, Any]
    contract_version: str
    serving_mode: str
    release_version: str
    release_manifest_sha256: str
    all_in_head: str
    head_policy_version: str
    evaluation_version: str
    calculation_fingerprint: str
    base_policy_fingerprint: str

    @property
    def components(self) -> tuple[ReconciledComponent, ...]:
        """Return components in the stable labor/material/equipment/other order."""

        return (self.labor, self.material, self.equipment, self.other)

    @property
    def component_unit_total(self) -> Decimal:
        """Return the reconciled per-unit component total."""

        return sum(
            (component.unit_estimate for component in self.components), _ZERO
        ).quantize(_CENT, rounding=ROUND_HALF_UP)

    @property
    def component_extended_total(self) -> Decimal:
        """Return the reconciled quantity-extended component total."""

        return sum(
            (component.extended_estimate for component in self.components), _ZERO
        ).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class _ComponentInput:
    name: Literal["labor", "material", "equipment"]
    availability: Literal["available", "unavailable"]
    status: str
    source_unit_estimate: Decimal | None
    source_extended_estimate: Decimal | None
    support_count: int
    family_count: int
    source_count: int
    evidence_sources_used: tuple[str, ...]
    fallback_level: str
    abstention_reason: str | None
    lineage: Mapping[str, Any]
    evidence_class: str
    trust_label: str
    production_blockers: tuple[str, ...]
    policy_eligibility: ValidatedPolicyEligibility | None


@dataclass(frozen=True)
class _AxisReconciliation:
    amounts: tuple[Decimal, ...]
    residual: Decimal
    factor: Decimal
    scaled: bool


def _quantity(value: object, *, label: str) -> Decimal:
    if isinstance(value, bool):
        raise ComponentBreakdownError(f"{label} quantity must be a positive number")
    try:
        quantity = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ComponentBreakdownError(
            f"{label} quantity must be a positive number"
        ) from exc
    if not quantity.is_finite() or quantity <= 0:
        raise ComponentBreakdownError(f"{label} quantity must be a positive number")
    return quantity


def _money(value: object, *, label: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise ComponentBreakdownError(f"{label} must be a non-negative currency amount")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ComponentBreakdownError(
            f"{label} must be a non-negative currency amount"
        ) from exc
    if not amount.is_finite() or amount < 0:
        raise ComponentBreakdownError(f"{label} must be a non-negative currency amount")
    try:
        return amount.quantize(_CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ComponentBreakdownError(
            f"{label} must be a non-negative currency amount"
        ) from exc


def _currency(response: UnifiedPricingResponse, *, label: str) -> str:
    currency = "" if response.currency is None else str(response.currency).strip().upper()
    if currency != "USD":
        raise ComponentBreakdownError(f"{label} currency must be USD")
    return currency


def _counts(response: UnifiedPricingResponse, *, label: str) -> None:
    for field_name, value in (
        ("support_count", response.support_count),
        ("family_count", response.family_count),
        ("source_count", response.source_count),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ComponentBreakdownError(
                f"{label} {field_name} must be a non-negative integer"
            )


def _validated_policy(
    response: UnifiedPricingResponse,
    *,
    label: str,
) -> ValidatedPolicyEligibility:
    policy = response.policy_eligibility
    if policy is None:
        raise ComponentBreakdownError(f"{label} lacks typed policy eligibility")
    if response.serving_mode != policy.serving_mode:
        raise ComponentBreakdownError(f"{label} serving mode conflicts with policy")
    if policy.serving_mode not in {GOVERNED_RECOMMENDATION, INTERNAL_RESEARCH}:
        raise ComponentBreakdownError(f"{label} has unsupported serving mode")
    if not re.fullmatch(r"[0-9a-f]{64}", policy.release_manifest_sha256 or ""):
        raise ComponentBreakdownError(f"{label} lacks release-manifest binding")
    if not re.fullmatch(r"[0-9a-f]{64}", response.calculation_fingerprint):
        raise ComponentBreakdownError(f"{label} lacks calculation fingerprint")
    return policy


def _same_policy_context(
    base: ValidatedPolicyEligibility,
    component: ValidatedPolicyEligibility,
    *,
    base_response: UnifiedPricingResponse,
    component_response: UnifiedPricingResponse,
    label: str,
) -> None:
    checks = (
        ("serving mode", base.serving_mode, component.serving_mode),
        ("release version", base.release_version, component.release_version),
        (
            "release manifest",
            base.release_manifest_sha256,
            component.release_manifest_sha256,
        ),
        ("policy version", base.head_policy_version, component.head_policy_version),
        ("evaluation version", base.evaluation_version, component.evaluation_version),
        (
            "calculation fingerprint",
            base_response.calculation_fingerprint,
            component_response.calculation_fingerprint,
        ),
    )
    for field, expected, actual in checks:
        if expected != actual:
            raise ComponentBreakdownError(f"{label} {field} does not match all-in base")


def _component_input(
    name: Literal["labor", "material", "equipment"],
    response: UnifiedPricingResponse | None,
    *,
    base_quantity: Decimal,
    base_currency: str,
    base_value_unit: str | None,
    base_response: UnifiedPricingResponse,
    base_policy: ValidatedPolicyEligibility,
) -> _ComponentInput:
    if response is None:
        return _ComponentInput(
            name=name,
            availability="unavailable",
            status="not_provided",
            source_unit_estimate=None,
            source_extended_estimate=None,
            support_count=0,
            family_count=0,
            source_count=0,
            evidence_sources_used=(),
            fallback_level="not_provided",
            abstention_reason="not_provided",
            lineage={},
            evidence_class="unavailable",
            trust_label="Unavailable",
            production_blockers=("component_response_not_provided",),
            policy_eligibility=None,
        )

    label = f"{name} response"
    quantity = _quantity(response.quantity, label=label)
    if quantity != base_quantity:
        raise ComponentBreakdownError(f"{label} quantity must match the all-in base")
    _counts(response, label=label)
    policy = _validated_policy(response, label=label)
    expected_head = f"{name}_unit_cost"
    if policy.selected_head != expected_head:
        raise ComponentBreakdownError(f"{label} selected head is invalid")

    status = str(response.status).strip().casefold()
    if status == "abstained":
        if response.currency is not None and str(response.currency).strip():
            currency = str(response.currency).strip().upper()
            if currency != base_currency:
                raise ComponentBreakdownError(f"{label} currency must match the all-in base")
        if response.unit_estimate is not None or response.extended_estimate is not None:
            raise ComponentBreakdownError(
                f"{label} cannot contain amounts when its status is abstained"
            )
        return _ComponentInput(
            name=name,
            availability="unavailable",
            status="abstained",
            source_unit_estimate=None,
            source_extended_estimate=None,
            support_count=response.support_count,
            family_count=response.family_count,
            source_count=response.source_count,
            evidence_sources_used=tuple(response.evidence_sources_used),
            fallback_level=response.fallback_level,
            abstention_reason=response.abstention_reason or "component_abstained",
            lineage=dict(response.lineage),
            evidence_class=policy.head_class,
            trust_label=response.trust_label,
            production_blockers=tuple(
                response.lineage.get("production_blockers", [])
            ),
            policy_eligibility=policy,
        )
    if status != "estimated":
        raise ComponentBreakdownError(f"{label} has unsupported status {response.status!r}")
    _same_policy_context(
        base_policy,
        policy,
        base_response=base_response,
        component_response=response,
        label=label,
    )
    policy_eligible = (
        policy.governed_eligible
        if base_policy.serving_mode == GOVERNED_RECOMMENDATION
        else policy.production_promoted or policy.research_only
    )
    if not policy_eligible:
        return _ComponentInput(
            name=name,
            availability="unavailable",
            status="policy_ineligible",
            source_unit_estimate=None,
            source_extended_estimate=None,
            support_count=response.support_count,
            family_count=response.family_count,
            source_count=response.source_count,
            evidence_sources_used=tuple(response.evidence_sources_used),
            fallback_level=response.fallback_level,
            abstention_reason="component_not_eligible_for_serving_mode",
            lineage=dict(response.lineage),
            evidence_class=policy.head_class,
            trust_label=response.trust_label,
            production_blockers=tuple(
                response.lineage.get("production_blockers", [])
            ),
            policy_eligibility=policy,
        )
    if _currency(response, label=label) != base_currency:
        raise ComponentBreakdownError(f"{label} currency must match the all-in base")
    if response.value_unit != base_value_unit:
        raise ComponentBreakdownError(f"{label} value unit must match the all-in base")
    return _ComponentInput(
        name=name,
        availability="available",
        status="estimated",
        source_unit_estimate=_money(
            response.unit_estimate, label=f"{label} unit estimate"
        ),
        source_extended_estimate=_money(
            response.extended_estimate, label=f"{label} extended estimate"
        ),
        support_count=response.support_count,
        family_count=response.family_count,
        source_count=response.source_count,
        evidence_sources_used=tuple(response.evidence_sources_used),
        fallback_level=response.fallback_level,
        abstention_reason=None,
        lineage=dict(response.lineage),
        evidence_class=policy.head_class,
        trust_label=(
            "Candidate allocation"
            if policy.research_only
            else "Recommended allocation"
        ),
        production_blockers=tuple(response.lineage.get("production_blockers", [])),
        policy_eligibility=policy,
    )


def _proportional_allocation(
    target: Decimal,
    amounts: Sequence[Decimal],
) -> tuple[Decimal, ...]:
    total = sum(amounts, _ZERO)
    if total <= 0:
        return tuple(_ZERO for _ in amounts)

    raw = tuple(amount * target / total for amount in amounts)
    allocated = [amount.quantize(_CENT, rounding=ROUND_HALF_UP) for amount in raw]
    delta = target - sum(allocated, _ZERO)
    while delta != _ZERO:
        if delta > 0:
            index = max(
                range(len(allocated)),
                key=lambda item: (raw[item] - allocated[item], -item),
            )
            allocated[index] += _CENT
            delta -= _CENT
        else:
            candidates = [
                item for item, amount in enumerate(allocated) if amount >= _CENT
            ]
            if not candidates:  # pragma: no cover - protected by target >= 0
                raise ComponentBreakdownError(
                    "currency rounding could not be reconciled to the all-in base"
                )
            index = max(
                candidates,
                key=lambda item: (allocated[item] - raw[item], -item),
            )
            allocated[index] -= _CENT
            delta += _CENT
    return tuple(allocated)


def _reconcile_axis(
    target: Decimal,
    amounts: Sequence[Decimal],
) -> _AxisReconciliation:
    total = sum(amounts, _ZERO)
    if total <= target:
        return _AxisReconciliation(
            amounts=tuple(amounts),
            residual=(target - total).quantize(_CENT, rounding=ROUND_HALF_UP),
            factor=_ONE,
            scaled=False,
        )

    factor = _ZERO if total == 0 else target / total
    return _AxisReconciliation(
        amounts=_proportional_allocation(target, amounts),
        residual=_ZERO,
        factor=factor,
        scaled=True,
    )


def _method(
    *,
    available_count: int,
    unit: _AxisReconciliation,
    extended: _AxisReconciliation,
) -> str:
    if available_count == 0:
        return "base_only_residual"
    scaled = unit.scaled or extended.scaled
    residual = unit.residual > 0 or extended.residual > 0
    if scaled and residual:
        return "proportional_scale_and_residual_to_other"
    if scaled:
        return "proportional_scale_to_all_in_base"
    if residual:
        return "residual_to_other"
    return "exact"


def build_component_breakdown(
    base: UnifiedPricingResponse,
    *,
    labor: UnifiedPricingResponse | None = None,
    material: UnifiedPricingResponse | None = None,
    equipment: UnifiedPricingResponse | None = None,
) -> ComponentBreakdown:
    """Build a safe component explanation without increasing the all-in price.

    Args:
        base: Governed, estimated all-in monetary response.
        labor: Optional independently estimated labor response.
        material: Optional independently estimated material response.
        equipment: Optional independently estimated equipment response.

    Returns:
        A frozen, cent-exact breakdown. Missing or abstained named components
        remain unavailable at zero, and ``other`` receives the unallocated base.

    Raises:
        ComponentBreakdownError: If currency, quantity, status, amount, or unit
            metadata is invalid or conflicts with the all-in base.
    """

    if str(base.status).strip().casefold() != "estimated":
        raise ComponentBreakdownError("all-in base must have estimated status")
    quantity = _quantity(base.quantity, label="all-in base")
    currency = _currency(base, label="all-in base")
    _counts(base, label="all-in base")
    all_in_unit = _money(base.unit_estimate, label="all-in base unit estimate")
    all_in_extended = _money(
        base.extended_estimate, label="all-in base extended estimate"
    )
    if not base.value_unit:
        raise ComponentBreakdownError("all-in base value unit is required")
    base_policy = _validated_policy(base, label="all-in base")
    if base_policy.selected_head != str(
        base.lineage.get("selected_head", base_policy.selected_head)
    ):
        raise ComponentBreakdownError("all-in base selected head conflicts with lineage")
    if (
        base_policy.serving_mode == GOVERNED_RECOMMENDATION
        and not base_policy.governed_eligible
    ):
        raise ComponentBreakdownError(
            "all-in base is not eligible for governed recommendation"
        )
    if (
        base_policy.serving_mode == INTERNAL_RESEARCH
        and not (base_policy.production_promoted or base_policy.research_only)
    ):
        raise ComponentBreakdownError("all-in base is not eligible for research mode")

    inputs = (
        _component_input(
            "labor",
            labor,
            base_quantity=quantity,
            base_currency=currency,
            base_value_unit=base.value_unit,
            base_response=base,
            base_policy=base_policy,
        ),
        _component_input(
            "material",
            material,
            base_quantity=quantity,
            base_currency=currency,
            base_value_unit=base.value_unit,
            base_response=base,
            base_policy=base_policy,
        ),
        _component_input(
            "equipment",
            equipment,
            base_quantity=quantity,
            base_currency=currency,
            base_value_unit=base.value_unit,
            base_response=base,
            base_policy=base_policy,
        ),
    )
    unit_sources = tuple(item.source_unit_estimate or _ZERO for item in inputs)
    extended_sources = tuple(
        item.source_extended_estimate or _ZERO for item in inputs
    )
    unit = _reconcile_axis(all_in_unit, unit_sources)
    extended_axis = _reconcile_axis(all_in_extended, extended_sources)

    named_components: list[ReconciledComponent] = []
    for index, item in enumerate(inputs):
        available = item.availability == "available"
        was_scaled = available and (
            unit.amounts[index] != item.source_unit_estimate
            or extended_axis.amounts[index] != item.source_extended_estimate
        )
        named_components.append(
            ReconciledComponent(
                name=item.name,
                availability=item.availability,
                status="scaled" if was_scaled else item.status,
                source_unit_estimate=item.source_unit_estimate,
                source_extended_estimate=item.source_extended_estimate,
                unit_estimate=unit.amounts[index],
                extended_estimate=extended_axis.amounts[index],
                unit_reconciliation_factor=unit.factor if available else None,
                extended_reconciliation_factor=(
                    extended_axis.factor if available else None
                ),
                support_count=item.support_count,
                family_count=item.family_count,
                source_count=item.source_count,
                evidence_sources_used=item.evidence_sources_used,
                fallback_level=item.fallback_level,
                abstention_reason=item.abstention_reason,
                lineage=item.lineage,
                evidence_class=item.evidence_class,
                trust_label=item.trust_label,
                production_blockers=item.production_blockers,
                policy_eligibility=item.policy_eligibility,
            )
        )

    other_component = ReconciledComponent(
        name="other",
        availability="derived",
        status="derived_residual",
        source_unit_estimate=None,
        source_extended_estimate=None,
        unit_estimate=unit.residual,
        extended_estimate=extended_axis.residual,
        unit_reconciliation_factor=None,
        extended_reconciliation_factor=None,
        support_count=0,
        family_count=0,
        source_count=0,
        evidence_sources_used=(),
        fallback_level="derived_from_all_in_base",
        abstention_reason=None,
        lineage={
            "derivation": "all_in_base_minus_reconciled_named_components",
            "evidence_class": "derived_residual_unallocated",
            "trust_label": "Derived residual / unallocated",
            "production_blockers": ["not_independently_estimated_component_head"],
            "all_in_base_lineage": dict(base.lineage),
        },
        evidence_class="derived_residual_unallocated",
        trust_label="Derived residual / unallocated",
        production_blockers=("not_independently_estimated_component_head",),
        policy_eligibility=None,
    )

    components = (*named_components, other_component)
    unit_total = sum((item.unit_estimate for item in components), _ZERO).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    extended_total = sum(
        (item.extended_estimate for item in components), _ZERO
    ).quantize(_CENT, rounding=ROUND_HALF_UP)
    unit_delta = (all_in_unit - unit_total).quantize(_CENT, rounding=ROUND_HALF_UP)
    extended_delta = (all_in_extended - extended_total).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    if unit_delta != _ZERO or extended_delta != _ZERO:  # pragma: no cover
        raise ComponentBreakdownError(
            "components did not reconcile to the governed all-in base"
        )

    available_count = sum(item.availability == "available" for item in inputs)
    if available_count == len(inputs):
        availability: BreakdownAvailability = "complete"
    elif available_count:
        availability = "partial"
    else:
        availability = "none"

    return ComponentBreakdown(
        status="reconciled",
        availability=availability,
        reconciliation_method=_method(
            available_count=available_count,
            unit=unit,
            extended=extended_axis,
        ),
        currency=currency,
        quantity=quantity,
        all_in_unit_estimate=all_in_unit,
        all_in_extended_estimate=all_in_extended,
        labor=named_components[0],
        material=named_components[1],
        equipment=named_components[2],
        other=other_component,
        unit_reconciliation_delta=unit_delta,
        extended_reconciliation_delta=extended_delta,
        base_support_count=base.support_count,
        base_family_count=base.family_count,
        base_source_count=base.source_count,
        base_evidence_sources_used=tuple(base.evidence_sources_used),
        base_fallback_level=base.fallback_level,
        base_lineage=dict(base.lineage),
        contract_version=COMPONENT_BREAKDOWN_VERSION,
        serving_mode=base_policy.serving_mode,
        release_version=base_policy.release_version,
        release_manifest_sha256=base_policy.release_manifest_sha256 or "",
        all_in_head=base_policy.selected_head,
        head_policy_version=base_policy.head_policy_version,
        evaluation_version=base_policy.evaluation_version,
        calculation_fingerprint=base.calculation_fingerprint,
        base_policy_fingerprint=base_policy.policy_fingerprint,
    )


__all__ = [
    "ComponentBreakdown",
    "ComponentBreakdownError",
    "COMPONENT_BREAKDOWN_VERSION",
    "ReconciledComponent",
    "build_component_breakdown",
]

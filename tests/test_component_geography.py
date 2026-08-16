from __future__ import annotations

import inspect

import pytest

from realbooks_cost_model.pricing import property_estimator
from realbooks_cost_model.pricing.component_geography import (
    COMPONENT_GEOGRAPHY_PROMOTION_STATUS,
    ComponentGeographySpec,
    ComponentMultiplier,
    ComponentShare,
    preview_component_geography,
)


def _spec() -> ComponentGeographySpec:
    return ComponentGeographySpec(
        shares=[
            ComponentShare(component="labor", share=.45, source="catalog engineering prior", source_version="v1", validation_status="unvalidated"),
            ComponentShare(component="material", share=.45, source="catalog engineering prior", source_version="v1", validation_status="unvalidated"),
            ComponentShare(component="other", share=.10, source="research allocation", source_version="v1", validation_status="unvalidated"),
        ],
        multipliers=[
            ComponentMultiplier(component="labor", value=1.20, baseline_geography="Sarasota County, Florida", target_geography="Example County", source="OEWS research index", source_year="2025", effective_date="2026-08-13", version="research.v1", validation_status="research_only"),
            ComponentMultiplier(component="material", value=.95, baseline_geography="Sarasota County, Florida", target_geography="Example County", source="material research index", source_year="2026", effective_date="2026-08-13", version="research.v1", validation_status="research_only"),
            ComponentMultiplier(component="other", value=1.00, baseline_geography="Sarasota County, Florida", target_geography="Example County", source="identity pending evidence", source_year="2026", effective_date="2026-08-13", version="research.v1", validation_status="research_only"),
        ],
    )


def test_component_preview_reconciles_and_is_explicitly_non_serving() -> None:
    result = preview_component_geography(10_000, _spec())

    assert result.adjusted_total == pytest.approx(10_675)
    assert sum(item.baseline_amount for item in result.components) == 10_000
    assert sum(item.adjusted_amount for item in result.components) == pytest.approx(result.adjusted_total)
    assert result.effective_scalar == pytest.approx(1.0675)
    assert result.promotion_status == COMPONENT_GEOGRAPHY_PROMOTION_STATUS
    assert "not a price" in result.disclaimer


def test_component_contract_rejects_missing_duplicate_or_unbalanced_shares() -> None:
    payload = _spec().model_dump()
    payload["shares"][2]["share"] = .20
    with pytest.raises(ValueError, match="sum to 1.0"):
        ComponentGeographySpec.model_validate(payload)

    payload = _spec().model_dump()
    payload["shares"][2]["component"] = "material"
    with pytest.raises(ValueError, match="exactly once"):
        ComponentGeographySpec.model_validate(payload)


def test_zero_baseline_is_identity_diagnostic_and_inputs_remain_unchanged() -> None:
    spec = _spec()
    before = spec.model_dump()
    result = preview_component_geography(0, spec)

    assert result.adjusted_total == 0
    assert result.effective_scalar == 1
    assert spec.model_dump() == before


def test_research_contract_is_not_imported_by_serving_estimator() -> None:
    assert "component_geography" not in inspect.getsource(property_estimator)


def test_all_identity_component_multipliers_leave_total_unchanged() -> None:
    spec = _spec()
    identity = spec.model_copy(
        update={
            "multipliers": [
                item.model_copy(update={"value": 1.0}) for item in spec.multipliers
            ]
        }
    )

    result = preview_component_geography(8_000, identity)

    assert result.baseline_total == 8_000
    assert result.adjusted_total == pytest.approx(8_000)
    assert result.effective_scalar == pytest.approx(1.0)

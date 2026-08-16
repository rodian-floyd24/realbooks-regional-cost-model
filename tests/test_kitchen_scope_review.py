from __future__ import annotations

import csv
import hashlib

import pytest
from pydantic import ValidationError

from realbooks_cost_model.pricing.kitchen_scope_review import (
    DEFAULT_KITCHEN_DISCREPANCY_REPORT_PATH,
    DEFAULT_KITCHEN_DECOMPOSITION_PATH,
    KITCHEN_DECOMPOSITION_VERSION,
    CatalogInclusionStatus,
    KitchenScopeComponent,
    build_kitchen_scope_discrepancy_report,
    load_kitchen_scope_decomposition,
    render_kitchen_scope_discrepancy_markdown,
)
from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
)
from realbooks_cost_model.pricing.scope_catalog import (
    DEFAULT_SCOPE_CATALOG_PATH,
    load_scope_catalog,
)


def _sha256() -> str:
    return hashlib.sha256(DEFAULT_SCOPE_CATALOG_PATH.read_bytes()).hexdigest()


def _frozen_kitchen_total() -> float:
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            property_zip="34293",
            state="FL",
            selected_contingency_rate=0,
            scope_lines=[
                ScopeLineInput(
                    scope_id="kitchen__full_replacement",
                    quantity=1,
                    unit="job",
                )
            ],
        ),
        catalog=load_scope_catalog(),
    )
    assert estimate.scope_lines[0].base_scope_allowance == 8000
    return estimate.total_before_contingency


def test_decomposition_is_governed_review_only_and_catalog_links_resolve() -> None:
    catalog = load_scope_catalog()
    decomposition = load_kitchen_scope_decomposition(catalog=catalog)

    assert decomposition.version == KITCHEN_DECOMPOSITION_VERSION
    assert decomposition.parent_scope_id == "kitchen__full_replacement"
    assert len(decomposition.components) == 11
    assert all(
        component.catalog_inclusion_status == CatalogInclusionStatus.unresolved
        and component.pricing_influence == "none_review_only"
        for component in decomposition.components
    )
    assert {
        component.component_id
        for component in decomposition.components
        if component.benchmark_expectation.value == "explicit"
    } == {"cabinetry", "countertops", "appliances", "flooring"}
    assert set(decomposition.related_catalog_scope_ids) == {
        "kitchen__paint_cabinets",
        "kitchen__appliance_package",
        "kitchen__countertops_laminate",
        "kitchen__countertops_granite",
        "kitchen__countertops_sprayed",
    }
    assert set(decomposition.related_catalog_scope_ids).issubset(catalog.entries)


def test_decomposition_schema_rejects_any_pricing_influence() -> None:
    with DEFAULT_KITCHEN_DECOMPOSITION_PATH.open(
        newline="", encoding="utf-8-sig"
    ) as handle:
        payload = next(csv.DictReader(handle))

    with pytest.raises(ValidationError, match="none_review_only"):
        KitchenScopeComponent.model_validate(
            {**payload, "pricing_influence": "replace_catalog_price"}
        )


def test_report_reproduces_both_review_discrepancies() -> None:
    report = build_kitchen_scope_discrepancy_report()
    points = {point.point: point for point in report.market_points}

    assert report.catalog_amount == 8000
    assert report.market_geography_factor == 0.92
    assert report.market_position == "below_market_range"
    assert report.production_price_changed is False
    assert report.pricing_action == "preserve_catalog_and_escalate_for_review"
    assert report.unresolved_component_count == 11

    assert report.directional_prior.national_average == 27000
    assert report.directional_prior.adjusted_average == pytest.approx(24840)
    assert report.directional_prior.signed_difference == pytest.approx(-16840)
    assert report.directional_prior.signed_difference_pct == pytest.approx(
        -16840 / 24840
    )

    assert points["low"].benchmark_amount == pytest.approx(23000)
    assert points["central"].benchmark_amount == pytest.approx(36800)
    assert points["high"].benchmark_amount == pytest.approx(55200)
    assert points["low"].signed_difference == pytest.approx(-15000)
    assert points["low"].catalog_share_of_benchmark == pytest.approx(8000 / 23000)


def test_report_path_is_pure_and_does_not_change_frozen_estimate_or_catalog() -> None:
    catalog_hash_before = _sha256()
    estimate_before = _frozen_kitchen_total()

    build_kitchen_scope_discrepancy_report()

    assert _sha256() == catalog_hash_before
    assert _frozen_kitchen_total() == estimate_before == 8000


def test_checked_in_report_is_deterministically_reproducible() -> None:
    rendered = render_kitchen_scope_discrepancy_markdown(
        build_kitchen_scope_discrepancy_report()
    )

    assert DEFAULT_KITCHEN_DISCREPANCY_REPORT_PATH.read_text(
        encoding="utf-8"
    ) == rendered

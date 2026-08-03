from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

import pandas as pd
import pytest
from realbooks_cost_model.governance.median_artifact import VerifiedMedianArtifact

from realbooks_cost_model.pricing.construction_taxonomy import build_median_price_table
from realbooks_cost_model.pricing.property_estimator import (
    InspectionCompleteness,
    PhotoReference,
    PropertyComparison,
    PropertyEstimateInput,
    PropertyEstimateStore,
    QuickEstimateAnswers,
    ScopeAmountComparison,
    ScopeLineInput,
    UnderwritingInput,
    add_scope,
    build_quick_scope_basket,
    calculate_property_estimate,
    calculate_underwriting,
    duplicate_scope,
    edit_scope,
    property_estimate_csv,
    remove_scope,
    reorder_scope,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog
from realbooks_cost_model.pricing.property_exports import write_property_estimate_pdf


def _median_table() -> VerifiedMedianArtifact:
    rows = []
    examples = {
        "kitchen__full_replacement": ("kitchen__full_replacement__unspecified", "full_replacement", [7000, 8000, 9000]),
        "bathroom__vanity_toilet_mirror_light": ("bathroom__vanity_toilet_mirror_light__unspecified", "new_installation", [2500, 3000, 3500]),
        "flooring__luxury_vinyl_plank": ("luxury_vinyl_plank", "new_installation", [3, 4, 5]),
        "paint__ceilings_walls_doors_trim": ("paint", "maintenance", [3, 4, 5]),
        "mechanical__furnace_and_ac": ("hvac_equipment", "new_installation", [6000, 7000, 8000]),
        "exterior__roof_tear_off": ("roofing", "full_replacement", [4, 5, 6]),
    }
    for scope_id, (subcategory, job_type, costs) in examples.items():
        for cost in costs:
            rows.append(
                {
                    "scope_id": scope_id,
                    "construction_subcategory": subcategory,
                    "job_type": job_type,
                    "normalized_unit_cost": cost,
                    "source_role": "observed_transaction",
                    "mapping_confidence": 1.0,
                }
            )
    return VerifiedMedianArtifact(
        frame=build_median_price_table(pd.DataFrame(rows)),
        artifact_version="test-median-artifact",
        artifact_sha256="0" * 64,
    )


def _example_lines() -> list[ScopeLineInput]:
    return [
        ScopeLineInput(scope_id="kitchen__full_replacement", construction_subcategory="kitchen__full_replacement__unspecified", construction_confirmed=True, job_type="full_replacement", quantity=1, unit="job"),
        ScopeLineInput(scope_id="bathroom__vanity_toilet_mirror_light", construction_subcategory="bathroom__vanity_toilet_mirror_light__unspecified", construction_confirmed=True, job_type="new_installation", quantity=2, unit="job"),
        ScopeLineInput(scope_id="flooring__luxury_vinyl_plank", construction_subcategory="luxury_vinyl_plank", construction_confirmed=True, job_type="new_installation", quantity=1400, unit="sqft"),
        ScopeLineInput(scope_id="paint__ceilings_walls_doors_trim", construction_subcategory="paint", construction_confirmed=True, job_type="maintenance", quantity=1850, unit="sqft"),
        ScopeLineInput(scope_id="mechanical__furnace_and_ac", construction_subcategory="hvac_equipment", construction_confirmed=True, job_type="new_installation", quantity=1, unit="job"),
        ScopeLineInput(scope_id="exterior__roof_tear_off", construction_subcategory="roofing", construction_confirmed=True, job_type="full_replacement", quantity=1800, unit="sqft"),
    ]


def _estimate(**updates):
    payload = {
        "name": "Florida fixture",
        "property_zip": "034293",
        "state": "FL",
        "property_square_feet": 1850,
        "property_year_built": 1980,
        "inspection_completeness": InspectionCompleteness.complete,
        "selected_contingency_rate": 0.15,
        "scope_lines": _example_lines(),
    }
    payload.update(updates)
    return calculate_property_estimate(
        PropertyEstimateInput(**payload),
        catalog=load_scope_catalog(),
        median_price_table=_median_table(),
        now=datetime(2026, 8, 1, tzinfo=timezone.utc),
    )


def test_multiscope_fixture_aggregates_and_square_feet_is_diagnostic_only() -> None:
    estimate = _estimate()
    expected_before = 8000 + 2 * 3000 + 1400 * 4 + 1850 * 4 + 7000 + 1800 * 5
    assert estimate.scope_count == 6
    assert estimate.total_before_contingency == expected_before
    assert estimate.contingency_dollars == pytest.approx(expected_before * 0.15)
    assert estimate.final_planning_allowance == pytest.approx(expected_before * 1.15)
    assert sum(item.final for item in estimate.category_subtotals) == pytest.approx(estimate.final_planning_allowance)
    assert estimate.planning_low == pytest.approx((7200 + 5200 + 4480 + 5920 + 6200 + 7560) * 1.15)
    assert estimate.planning_high == pytest.approx((8800 + 6800 + 6720 + 8880 + 7800 + 10440) * 1.15)
    assert estimate.range_complete
    assert estimate.cost_per_property_square_foot == pytest.approx(estimate.final_planning_allowance / 1850)

    larger_house = _estimate(property_square_feet=3700)
    no_house_size = _estimate(property_square_feet=None)
    assert larger_house.final_planning_allowance == estimate.final_planning_allowance
    assert larger_house.cost_per_property_square_foot == pytest.approx(estimate.cost_per_property_square_foot / 2)
    assert no_house_size.cost_per_property_square_foot is None


def test_duplicate_edit_remove_reorder_and_override_are_separate() -> None:
    lines = _example_lines()[:1]
    lines = add_scope(lines, lines[0].model_copy(update={"line_id": "second"}))
    assert len(lines) == 2
    lines = duplicate_scope(lines, lines[0].line_id)
    assert len(lines) == 3 and len({line.line_id for line in lines}) == 3
    target = lines[1].line_id
    lines = edit_scope(lines, target, quantity=2, manual_override_amount=10000, manual_override_reason="underwriting decision")
    lines = reorder_scope(lines, target, 0)
    assert lines[0].line_id == target and lines[0].quantity == 2
    lines = remove_scope(lines, "second")
    estimate = _estimate(scope_lines=lines, property_square_feet=None)
    overridden = estimate.scope_lines[0]
    assert overridden.resolved_median_allowance == 16000
    assert overridden.manual_override_amount == 10000
    assert overridden.effective_scope_allowance == 10000
    assert overridden.manual_override is not None
    assert overridden.manual_override.original_resolved_amount == 16000


def test_row_contingency_overrides_project_once() -> None:
    lines = _example_lines()[:2]
    lines[0] = lines[0].model_copy(update={"contingency_rate_override": 0.10})
    estimate = _estimate(scope_lines=lines, selected_contingency_rate=0.20)
    assert estimate.scope_lines[0].contingency_amount == 800
    assert estimate.scope_lines[1].contingency_amount == 1200
    assert estimate.contingency_dollars == 2000


def test_hierarchy_unknowns_and_missing_artifact_fallback_are_truthful() -> None:
    catalog = load_scope_catalog()
    table = _median_table()
    exact = _estimate(scope_lines=_example_lines()[:1]).scope_lines[0]
    assert exact.selected_hierarchy_level == "exact_scope_subcategory_job"

    missing_job = _example_lines()[0].model_copy(update={"job_type": None})
    result = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[missing_job], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=table,
    ).scope_lines[0]
    assert result.selected_hierarchy_level == "scope_subcategory"

    unconfirmed = _example_lines()[0].model_copy(update={"construction_confirmed": False})
    result = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=table,
    ).scope_lines[0]
    assert result.selected_hierarchy_level == "scope"
    assert "unconfirmed" in " ".join(result.warnings).lower()

    fallback = calculate_property_estimate(
        PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
        catalog=catalog,
        median_price_table=None,
    ).scope_lines[0]
    assert fallback.selected_hierarchy_level == "static_catalog_prior"
    assert fallback.evidence.evidence_role.value == "catalog_only"

    with pytest.raises(ValueError, match="SHA-verified"):
        calculate_property_estimate(
            PropertyEstimateInput(scope_lines=[unconfirmed], inspection_completeness="complete"),
            catalog=catalog,
            median_price_table=pd.DataFrame({"scope_id": [unconfirmed.scope_id]}),  # type: ignore[arg-type]
        )


def test_geography_suggests_but_zip_never_confirms_or_changes_price() -> None:
    line = _example_lines()[0].model_copy(update={"construction_confirmed": False})
    first = _estimate(scope_lines=[line], property_zip="34293")
    second = _estimate(scope_lines=[line], property_zip="33101")
    assert first.scope_lines[0].construction_confirmed is False
    assert second.scope_lines[0].construction_confirmed is False
    assert first.scope_lines[0].selected_hierarchy_level == "scope"
    assert first.final_planning_allowance == second.final_planning_allowance
    assert first.scope_lines[0].applicable_region_factor == 1.0
    with pytest.raises(ValueError, match="approved_broad_region"):
        ScopeLineInput(
            scope_id="kitchen__full_replacement", quantity=1, unit="job",
            applicable_region_factor=1.1,
        )
    approved = ScopeLineInput(
        scope_id="kitchen__full_replacement", quantity=1, unit="job",
        applicable_region_factor=1.1,
        region_factor_provenance="approved_broad_region:decision-001",
    )
    assert approved.applicable_region_factor == 1.1


def test_contingency_suggestion_policy_is_versioned_and_explained() -> None:
    cosmetic = _estimate(
        property_year_built=2020,
        inspection_completeness="complete",
        selected_contingency_rate=None,
        scope_lines=[_example_lines()[3]],
    )
    assert cosmetic.contingency_policy.suggested_rate == 0.10
    old = _estimate(selected_contingency_rate=None, property_year_built=1950)
    assert old.contingency_policy.suggested_rate == 0.20
    assert old.contingency_policy.suggested_reason


def test_quick_mode_builds_controlled_editable_fixture_rows() -> None:
    lines = build_quick_scope_basket(
        QuickEstimateAnswers(
            kitchen_action="full_replacement",
            bathrooms_to_remodel=2,
            flooring_type="lvp",
            flooring_quantity=1400,
            paint_quantity=1850,
            roof_action="replace",
            roof_quantity=1800,
            hvac_action="replace",
        )
    )
    assert [line.scope_id for line in lines] == [
        "kitchen__full_replacement",
        "bathroom__vanity_toilet_mirror_light",
        "flooring__luxury_vinyl_plank",
        "paint__ceilings_walls_doors_trim",
        "mechanical__furnace_and_ac",
        "exterior__roof_tear_off",
    ]
    assert len({line.line_id for line in lines}) == 6


def test_save_reopen_duplicate_rename_and_snapshots_are_immutable(tmp_path) -> None:
    store = PropertyEstimateStore(tmp_path / "estimates.sqlite")
    estimate = _estimate(photos=[PhotoReference(photo_id="photo_safe", caption="Kitchen wall")])
    first_snapshot = store.save(estimate)
    renamed = store.rename(estimate.property_estimate_id, "Renamed")
    assert store.load(estimate.property_estimate_id).name == "Renamed"
    assert store.load(estimate.property_estimate_id, first_snapshot).name == "Florida fixture"
    duplicate = store.duplicate(estimate.property_estimate_id)
    assert duplicate.property_estimate_id != estimate.property_estimate_id
    assert store.load(duplicate.property_estimate_id).scope_lines == renamed.scope_lines
    assert store.load(duplicate.property_estimate_id).photos[0].photo_id == "photo_safe"


def test_csv_comparison_underwriting_and_photo_metadata_preserve_roles() -> None:
    estimate = _estimate(photos=[PhotoReference(photo_id="photo_1", room_or_system="Kitchen", caption="Cabinets")])
    rows = list(csv.DictReader(io.StringIO(property_estimate_csv(estimate))))
    total = rows[-1]
    assert float(total["effective_scope_allowance"]) == estimate.total_before_contingency
    assert float(total["contingency_amount"]) == estimate.contingency_dollars
    assert float(total["line_final"]) == estimate.final_planning_allowance
    assert "observed_transaction" in rows[0]["source_composition"]

    comparison = PropertyComparison(
        property_estimate_id=estimate.property_estimate_id,
        version_contract={"calculation": estimate.calculation_version},
        scope_amounts=[
            ScopeAmountComparison(
                line_id=estimate.scope_lines[0].line_id,
                scope_id=estimate.scope_lines[0].scope_id,
                catalog_or_median_allowance=8000,
                contractor_bid=9000,
                approved_estimate=8800,
                final_paid_amount=9200,
            )
        ],
    )
    assert comparison.totals()["contractor_bid"] == 9000
    assert comparison.scope_amounts[0].final_paid_amount == 9200
    assert comparison.scope_amounts[0].contractor_bid == 9000

    with pytest.raises(ValueError, match="version mismatch"):
        PropertyComparison(
            property_estimate_id=estimate.property_estimate_id,
            version_contract={"catalog": "v1"},
            compared_version_contracts=[{"catalog": "v2"}],
            scope_amounts=comparison.scope_amounts,
        )

    underwriting = calculate_underwriting(
        estimate,
        UnderwritingInput(
            purchase_price=200000, holding_costs=10000,
            financing_costs=5000, selling_costs=20000, arv=350000,
        ),
    )
    assert underwriting.rehab_allowance == estimate.final_planning_allowance
    assert estimate.scope_lines[0].normalized_median_unit_cost == 8000
    assert estimate.photos[0].model_dump().get("path") is None


def test_pdf_export_reconciles_totals_and_includes_safe_photo_caption(tmp_path) -> None:
    from pypdf import PdfReader

    estimate = _estimate(
        photos=[PhotoReference(photo_id="photo_kitchen", caption="Cabinet condition")]
    )
    path = write_property_estimate_pdf(estimate, tmp_path / "estimate.pdf")
    reader = PdfReader(path)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "RealBooks Property Rehabilitation Plan" in text
    assert f"${estimate.final_planning_allowance:,.2f}" in text
    assert "Cabinet condition" in text
    assert "not a calibrated property-level predictive interval" in " ".join(text.split())

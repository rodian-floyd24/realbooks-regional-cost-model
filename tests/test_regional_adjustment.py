from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

import pytest

from realbooks_cost_model.pricing.property_estimator import (
    InspectionCompleteness,
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
)
from realbooks_cost_model.pricing.regional_adjustment import (
    BASELINE_GEOGRAPHY,
    DEFAULT_CROSSWALK_VERSION,
    FLORIDA_PRICING_ZONES,
    GeographicAdjustment,
    STATE_MULTIPLIER_VERSION,
    ZipCountyResolution,
    load_florida_county_zones,
    load_state_multipliers,
    resolve_geographic_adjustment,
    resolve_zip_to_county,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog


def test_split_zip_uses_highest_ratio_and_retains_ambiguity(tmp_path) -> None:
    path = tmp_path / "hud.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["zip_code", "county_fips", "county_name", "state_code", "crosswalk_version", "res_ratio"])
        writer.writeheader()
        writer.writerows([
            {"zip_code": "01234", "county_fips": "12015", "county_name": "Charlotte County", "state_code": "FL", "crosswalk_version": "HUD-USPS-2026Q1", "res_ratio": ".35"},
            {"zip_code": "01234", "county_fips": "12115", "county_name": "Sarasota County", "state_code": "FL", "crosswalk_version": "HUD-USPS-2026Q1", "res_ratio": ".65"},
        ])
    result = resolve_zip_to_county("01234", crosswalk_path=path)
    assert result is not None
    assert result.zip_code == "01234"
    assert result.county_fips == "12115"
    assert result.county_name == "Sarasota"
    assert result.allocation_ratio == .65
    assert result.ambiguity_flag
    assert result.identity_price_factor == 1.0
    assert result.allocation_total == pytest.approx(1.0)
    assert len(result.memberships) == 2
    assert {item.county_fips for item in result.memberships} == {"12015", "12115"}
    assert result.eligible_state_codes == ("FL",)
    assert result.resolution_method == "highest_residential_or_address_ratio"
    assert result.crosswalk_version == "HUD-USPS-2026Q1"


def test_prepared_hud_artifact_uses_governed_total_ratio_fallback(tmp_path) -> None:
    path = tmp_path / "hud_normalized.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "zip_code",
                "county_fips",
                "county_name",
                "state_code",
                "res_ratio",
                "tot_ratio",
                "allocation_ratio",
                "is_operational_default",
                "resolution_method",
                "ambiguity_flag",
                "crosswalk_version",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "zip_code": "01234",
                    "county_fips": "12015",
                    "county_name": "Charlotte County",
                    "state_code": "FL",
                    "res_ratio": "0",
                    "tot_ratio": ".8",
                    "allocation_ratio": ".8",
                    "is_operational_default": "true",
                    "resolution_method": "highest_total_address_ratio_then_county_fips",
                    "ambiguity_flag": "true",
                    "crosswalk_version": "HUD-USPS-2026Q2",
                },
                {
                    "zip_code": "01234",
                    "county_fips": "12115",
                    "county_name": "Sarasota County",
                    "state_code": "FL",
                    "res_ratio": "0",
                    "tot_ratio": ".2",
                    "allocation_ratio": ".2",
                    "is_operational_default": "false",
                    "resolution_method": "highest_total_address_ratio_then_county_fips",
                    "ambiguity_flag": "true",
                    "crosswalk_version": "HUD-USPS-2026Q2",
                },
            ]
        )

    result = resolve_zip_to_county("01234", crosswalk_path=path)

    assert result is not None
    assert result.county_fips == "12015"
    assert result.allocation_ratio == 0.8
    assert result.resolution_method == "highest_total_address_ratio_then_county_fips"
    assert result.ambiguity_flag


def test_cross_state_zip_validates_all_allocations_and_keeps_identity_neutral(
    tmp_path,
) -> None:
    path = tmp_path / "cross_state.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "zip_code",
                "county_fips",
                "county_name",
                "state_code",
                "crosswalk_version",
                "allocation_ratio",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "zip_code": "39999",
                    "county_fips": "12015",
                    "county_name": "Charlotte County",
                    "state_code": "FL",
                    "crosswalk_version": "fixture.v1",
                    "allocation_ratio": ".45",
                },
                {
                    "zip_code": "39999",
                    "county_fips": "13051",
                    "county_name": "Chatham County",
                    "state_code": "GA",
                    "crosswalk_version": "fixture.v1",
                    "allocation_ratio": ".55",
                },
            ]
        )

    florida = resolve_zip_to_county(
        "39999", crosswalk_path=path, selected_state_code="FL"
    )

    assert florida is not None
    assert florida.county_fips == "12015"
    assert florida.eligible_state_codes == ("FL", "GA")
    assert len(florida.memberships) == 2
    assert florida.identity_price_factor == 1.0
    assert resolve_zip_to_county(39999, crosswalk_path=path) is None


def test_legacy_resolver_uses_canonical_state_threshold_and_complete_total(
    tmp_path,
) -> None:
    path = tmp_path / "cross_state.csv"
    fieldnames = [
        "zip_code",
        "county_fips",
        "county_name",
        "state_code",
        "crosswalk_version",
        "allocation_ratio",
    ]

    def write_allocations(fl_ratio: str, ga_ratio: str) -> None:
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(
                [
                    {
                        "zip_code": "39999",
                        "county_fips": "12015",
                        "county_name": "Charlotte County",
                        "state_code": "FL",
                        "crosswalk_version": "fixture.v1",
                        "allocation_ratio": fl_ratio,
                    },
                    {
                        "zip_code": "39999",
                        "county_fips": "13051",
                        "county_name": "Chatham County",
                        "state_code": "GA",
                        "crosswalk_version": "fixture.v1",
                        "allocation_ratio": ga_ratio,
                    },
                ]
            )

    write_allocations("0.005", "0.995")
    with pytest.raises(ValueError, match="state_conflict"):
        resolve_zip_to_county(
            "39999", crosswalk_path=path, selected_state_code="FL"
        )
    with pytest.raises(ValueError, match="state_conflict"):
        resolve_geographic_adjustment(
            zip_code="39999", state="FL", crosswalk_path=path
        )
    identity = resolve_zip_to_county("39999", crosswalk_path=path)
    assert identity is not None
    assert identity.eligible_state_codes == ("GA",)
    assert identity.state_allocations == {"FL": 0.005, "GA": 0.995}

    write_allocations("0.4", "0.5")
    with pytest.raises(ValueError, match="sum to 1.0"):
        resolve_zip_to_county("39999", crosswalk_path=path)


def test_precedence_selects_technically_reviewed_florida_zone_then_state_then_default() -> None:
    florida = resolve_geographic_adjustment(zip_code="34293", state="FL")
    assert florida.geography_level == "florida_county_zone"
    assert florida.selected_geography == "Southwest Florida"
    assert florida.pricing_zone_id == "fl_southwest"
    assert florida.zip_county is not None and florida.zip_county.county_fips == "12115"
    assert florida.baseline_geography == BASELINE_GEOGRAPHY
    assert florida.validation_status == (
        "technical_review_complete_stakeholder_review_pending_neutral_multiplier"
    )
    assert "stakeholder approval" in (florida.warning or "")
    assert "pending" in (florida.warning or "")
    assert "prototype default ZIP subset" in (florida.warning or "")

    state = resolve_geographic_adjustment(zip_code="90210", state="CA")
    assert state.geography_level == "state"
    assert state.multiplier == pytest.approx(1.30 / 0.92)
    assert state.source_index == 1.30
    assert state.baseline_index == 0.92
    assert state.source_url == "https://www.costtorenovate.com/cost-by-zip/"
    assert state.validation_status == "provisional_benchmark_adjustment"
    assert state.fallback_reason == (
        "Property is outside Florida; provisional state benchmark applied."
    )
    assert "county-level" in (state.warning or "")

    default = resolve_geographic_adjustment(zip_code="", state="DC")
    assert default.geography_level == "default"
    assert default.multiplier == 1.0
    assert default.fallback_reason
    assert default.warning


def test_unresolved_florida_zip_uses_state_tier_before_default() -> None:
    result = resolve_geographic_adjustment(zip_code="00000", state="FL")

    assert result.geography_level == "state"
    assert result.selected_geography == "FL"
    assert result.multiplier == 1.0
    assert result.fallback_reason == (
        "No technically reviewed Florida county zone applies; stakeholder review "
        "remains pending and the Florida state benchmark was used."
    )


def test_state_multiplier_rows_are_self_contained_provisional_benchmarks() -> None:
    records = load_state_multipliers()

    assert len(records) == 50
    assert records["FL"].multiplier == 1.0
    assert records["CA"].version == STATE_MULTIPLIER_VERSION
    assert records["CA"].baseline_geography == BASELINE_GEOGRAPHY
    assert records["CA"].source_year == "undated_source_workbook"
    assert records["CA"].inflation_adjustment_method
    assert records["CA"].validation_status == "provisional_benchmark_adjustment"
    assert records["CA"].eligible_for_training_truth is False


def test_florida_zone_table_is_complete_unique_and_governed() -> None:
    records = load_florida_county_zones()

    assert len(records) == 67
    assert set(record.pricing_zone_id for record in records.values()) == set(
        FLORIDA_PRICING_ZONES
    )
    assert records["12115"].pricing_zone_id == "fl_southwest"
    assert all(record.state_code == "FL" for record in records.values())
    assert all(
        record.technical_review_status == "complete"
        for record in records.values()
    )
    assert all(
        record.stakeholder_review_status == "pending"
        for record in records.values()
    )
    assert all(
        record.technical_reviewed_by == "Codex-assisted technical review"
        for record in records.values()
    )
    assert all(record.multiplier == 1.0 for record in records.values())


def test_florida_zone_loader_rejects_incomplete_table(tmp_path) -> None:
    source = load_florida_county_zones()
    path = tmp_path / "incomplete.csv"
    fieldnames = list(next(iter(source.values())).model_dump(mode="json"))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in list(source.values())[:-1]:
            writer.writerow(record.model_dump(mode="json"))

    with pytest.raises(ValueError, match="must contain 67 counties"):
        load_florida_county_zones(path)


def test_florida_zone_loader_rejects_fabricated_county_identity(tmp_path) -> None:
    source_path = (
        Path(__file__).resolve().parents[1]
        / "data/reference/florida_county_pricing_zones.v1.csv"
    )
    rows = list(csv.DictReader(source_path.open(newline="", encoding="utf-8")))
    rows[0]["county_fips"] = "12999"
    rows[0]["county_name"] = "Fabricated"
    path = tmp_path / "fabricated.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match="pinned 2010 Census identities"):
        load_florida_county_zones(path)


def test_default_crosswalk_is_labeled_as_prototype_subset() -> None:
    result = resolve_zip_to_county("34293")

    assert result is not None
    assert result.crosswalk_version == DEFAULT_CROSSWALK_VERSION
    assert result.resolution_method == "prototype_subset_highest_allocation_ratio"


def test_zip_state_mismatch_blocks_before_any_benchmark_price() -> None:
    with pytest.raises(ValueError, match="state_conflict"):
        resolve_geographic_adjustment(zip_code="34293", state="CA")


def test_geography_models_reject_invalid_or_missing_stable_identity() -> None:
    with pytest.raises(ValueError):
        ZipCountyResolution(
            zip_code="34293",
            county_fips="not-fips",
            county_name="Sarasota",
            state_code="FL",
            crosswalk_version="test",
            allocation_ratio=1,
            ambiguity_flag=False,
        )
    with pytest.raises(ValueError, match="governed zone ID/name"):
        GeographicAdjustment(
            selected_geography="Southwest Florida",
            geography_level="florida_county_zone",
            multiplier=1,
            source="test",
            source_year="2026",
            inflation_adjustment_method="none",
            effective_date="2026-08-13",
            version="test",
            validation_status="test",
        )


def test_multiplier_one_is_exact_regression_and_does_not_mutate_base_inputs() -> None:
    line = ScopeLineInput(scope_id="kitchen__full_replacement", quantity=2, unit="job")
    request = PropertyEstimateInput(
        property_zip="34293", state="FL", inspection_completeness=InspectionCompleteness.complete,
        selected_contingency_rate=0.0, scope_lines=[line],
    )
    estimate = calculate_property_estimate(
        request, catalog=load_scope_catalog(), now=datetime(2026, 8, 12, tzinfo=timezone.utc)
    )
    result = estimate.scope_lines[0]
    assert estimate.geographic_adjustment.multiplier == 1.0
    assert result.quantity == line.quantity
    assert result.normalized_median_unit_cost == load_scope_catalog().get(line.scope_id).static_unit_cost
    assert result.base_scope_allowance == result.resolved_median_allowance
    assert estimate.total_before_contingency == result.base_scope_allowance


def test_identity_geography_preserves_every_catalog_price_quantity_and_basis() -> None:
    catalog = load_scope_catalog()
    inputs = [
        ScopeLineInput(
            scope_id=entry.scope_id,
            quantity=entry.basis_quantity,
            unit=entry.unit,
        )
        for entry in catalog.entries.values()
    ]
    frozen_inputs = [line.model_dump() for line in inputs]

    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            property_zip="34293",
            state="FL",
            finish_level="standard",
            inspection_completeness=InspectionCompleteness.complete,
            selected_contingency_rate=0,
            scope_lines=inputs,
        ),
        catalog=catalog,
        now=datetime(2026, 8, 12, tzinfo=timezone.utc),
    )

    assert estimate.geographic_adjustment.multiplier == 1.0
    assert len(estimate.scope_lines) == len(catalog.entries)
    for requested, result in zip(inputs, estimate.scope_lines, strict=True):
        entry = catalog.get(requested.scope_id)
        assert result.scope_id == entry.scope_id
        assert result.quantity == requested.quantity == entry.basis_quantity
        assert result.basis_quantity == entry.basis_quantity
        assert result.unit == requested.unit == entry.unit
        assert result.normalized_median_unit_cost == entry.static_unit_cost
        assert result.base_scope_allowance == entry.static_unit_cost
        assert result.finish_factor == 1.0
        assert result.resolved_median_allowance == result.base_scope_allowance
    assert [line.model_dump() for line in inputs] == frozen_inputs


def test_state_adjustment_changes_only_regionalized_amount() -> None:
    line = ScopeLineInput(scope_id="kitchen__full_replacement", quantity=1, unit="job")
    estimate = calculate_property_estimate(
        PropertyEstimateInput(property_zip="90210", state="CA", selected_contingency_rate=0, scope_lines=[line]),
        catalog=load_scope_catalog(),
    )
    result = estimate.scope_lines[0]
    assert result.quantity == 1
    assert result.normalized_median_unit_cost == load_scope_catalog().get(line.scope_id).static_unit_cost
    assert result.resolved_median_allowance == pytest.approx(result.base_scope_allowance * estimate.geographic_adjustment.multiplier)

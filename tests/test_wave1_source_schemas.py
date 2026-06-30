"""Wave 1 schema-contract tests (parcel, OEWS, PPI)."""

import pytest
from pydantic import ValidationError

from realbooks_cost_model.external.source_provenance import CostRole
from realbooks_cost_model.external.wave1 import (
    FloridaParcelContextRecord,
    MaterialPPIRecord,
    MetroTradeWageRecord,
)


# -- Florida parcel --------------------------------------------------------
def test_parcel_record_validates_and_defaults_to_feature_role():
    record = FloridaParcelContextRecord(
        parcel_id="0123-456",
        site_address="123 Main St, Sarasota FL",
        county="Sarasota",
        zip_code="34232",
        year_built=1998,
        living_area_sqft=1850.0,
        total_just_value=325000.0,
    )
    assert record.cost_role == CostRole.PROPERTY_CONTEXT_FEATURE


def test_parcel_record_rejects_non_feature_cost_role():
    with pytest.raises(ValidationError):
        FloridaParcelContextRecord(
            site_address="123 Main St",
            cost_role=CostRole.OBSERVED_PROJECT_COST,
        )


def test_parcel_record_rejects_negative_values_and_implausible_year():
    with pytest.raises(ValidationError):
        FloridaParcelContextRecord(site_address="x", total_just_value=-1.0)
    with pytest.raises(ValidationError):
        FloridaParcelContextRecord(site_address="x", year_built=1200)


# -- BLS OEWS --------------------------------------------------------------
def test_oews_record_validates_and_carries_self_employment_limitation():
    record = MetroTradeWageRecord(
        area_code="35840",
        area_name="North Port-Sarasota-Bradenton, FL",
        occupation_code="47-2031",
        occupation_title="Carpenters",
        wage_statistic="mean",
        annual_wage=52000.0,
        hourly_wage=25.0,
        reference_year=2023,
    )
    assert record.cost_role == CostRole.LABOR_INPUT_PRICE
    assert any("self-employed" in note for note in record.limitations)


def test_oews_record_rejects_non_labor_role_and_negative_wage():
    with pytest.raises(ValidationError):
        MetroTradeWageRecord(
            area_code="1",
            area_name="a",
            occupation_code="o",
            occupation_title="t",
            wage_statistic="mean",
            reference_year=2023,
            cost_role=CostRole.OBSERVED_LINE_ITEM_COST,
        )
    with pytest.raises(ValidationError):
        MetroTradeWageRecord(
            area_code="1",
            area_name="a",
            occupation_code="o",
            occupation_title="t",
            wage_statistic="mean",
            annual_wage=-1.0,
            reference_year=2023,
        )


# -- BLS PPI ---------------------------------------------------------------
def test_ppi_record_validates_with_controlled_group():
    record = MaterialPPIRecord(
        series_id="WPU081",
        material_group="lumber_wood_products",
        period="2023-06",
        index_value=245.3,
    )
    assert record.cost_role == CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR


def test_ppi_record_allows_generic_group():
    record = MaterialPPIRecord(
        series_id="WPUGEN",
        material_group="generic_construction_materials",
        period="2023-06",
        index_value=100.0,
    )
    assert record.material_group == "generic_construction_materials"


def test_ppi_record_rejects_uncontrolled_group_nonpositive_index_and_bad_role():
    with pytest.raises(ValidationError):
        MaterialPPIRecord(
            series_id="x",
            material_group="unicorn_materials",
            period="2023-06",
            index_value=100.0,
        )
    with pytest.raises(ValidationError):
        MaterialPPIRecord(
            series_id="x",
            material_group="lumber_wood_products",
            period="2023-06",
            index_value=0.0,
        )
    with pytest.raises(ValidationError):
        MaterialPPIRecord(
            series_id="x",
            material_group="lumber_wood_products",
            period="2023-06",
            index_value=100.0,
            cost_role=CostRole.OBSERVED_PROJECT_COST,
        )

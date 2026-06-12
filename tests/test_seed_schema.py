"""Tests for the Tier 1 seed-pricing schema and its governance guarantees."""

import pytest
from pydantic import ValidationError

from realbooks_cost_model.seed import (
    COST_INCLUSION_ALL_INCLUSIVE,
    CpiAdjustment,
    HISTORICAL_MARKET_STL_MIDWEST,
    PRICING_BASIS_INVESTOR_DELIVERY,
    ROUNDING_RULE_ROUND_UP_NEAREST_50,
    SEED_SOURCE_TYPE,
    SeedPricingRecord,
    make_seed_record,
)

TEST_CPI = CpiAdjustment(
    cpi_uplift_rate=0.042,
    cpi_observation_date="2026-05-01",
    notes="injected test rate",
)


def build_record(**overrides) -> SeedPricingRecord:
    fields = dict(
        seed_record_id="seed-kitchen-0001",
        seed_source="BRRRS Calculator",
        seed_source_version="BRRRS Calculator (1).xlsx 2026-06-10 intake",
        parent_category="kitchen",
        seed_category="kitchen_remodel",
        seed_subcategory=None,
        description="Rule-of-thumb full kitchen remodel",
        scope_unit="job",
        base_seed_price=1000.0,
        adjusted_seed_price=1050.0,
        cpi_index_used="CPI-U All Items, U.S. City Average (not seasonally adjusted)",
        cpi_uplift_rate=0.042,
        formula_source_cell="B12",
        sheet_name="Rehab Estimator",
        workbook_source="BRRRS Calculator (1).xlsx",
    )
    fields.update(overrides)
    return SeedPricingRecord(**fields)


class TestSeedPricingRecordDefaults:
    def test_defaults_encode_aarons_assumptions(self):
        record = build_record()
        assert record.source_type == SEED_SOURCE_TYPE
        assert record.pricing_basis == PRICING_BASIS_INVESTOR_DELIVERY
        assert record.historical_market == HISTORICAL_MARKET_STL_MIDWEST
        assert record.cost_inclusion == COST_INCLUSION_ALL_INCLUSIVE
        assert record.rounding_rule == ROUNDING_RULE_ROUND_UP_NEAREST_50
        assert record.vintage_age_months_min == 12
        assert record.vintage_age_months_max == 18
        assert record.usable_as_seed_prior is True

    def test_source_metadata_is_required(self):
        for field in ("formula_source_cell", "sheet_name", "workbook_source"):
            with pytest.raises(ValidationError):
                build_record(**{field: ""})


class TestSeedPricingRecordValidation:
    def test_source_type_must_stay_seed(self):
        # A seed row must never masquerade as a live transaction or benchmark.
        for forbidden in ("live_transaction", "external_benchmark", "receipt_ocr", "manual"):
            with pytest.raises(ValidationError):
                build_record(source_type=forbidden)

    def test_unsupported_source_type_rejected(self):
        with pytest.raises(ValidationError):
            build_record(source_type="observed_truth")

    def test_negative_prices_rejected(self):
        with pytest.raises(ValidationError):
            build_record(base_seed_price=-1)
        with pytest.raises(ValidationError):
            build_record(adjusted_seed_price=-50)

    def test_adjusted_below_base_rejected_for_nonnegative_uplift(self):
        with pytest.raises(ValidationError):
            build_record(base_seed_price=1100.0, adjusted_seed_price=1050.0)

    def test_adjusted_must_be_multiple_of_50(self):
        with pytest.raises(ValidationError):
            build_record(adjusted_seed_price=1042.0)

    def test_scope_unit_controlled_vocabulary(self):
        assert build_record(scope_unit="sqft").scope_unit == "sqft"
        assert build_record(scope_unit=" JOB ").scope_unit == "job"
        with pytest.raises(ValidationError):
            build_record(scope_unit="per_banana")

    def test_missing_scope_unit_cannot_be_usable_prior(self):
        with pytest.raises(ValidationError):
            build_record(scope_unit=None)
        record = build_record(scope_unit=None, usable_as_seed_prior=False)
        assert record.usable_as_seed_prior is False

    def test_vintage_window_ordering(self):
        with pytest.raises(ValidationError):
            build_record(vintage_age_months_min=19, vintage_age_months_max=18)


class TestMakeSeedRecord:
    def test_adjusted_price_is_derived_and_rounded(self):
        record = make_seed_record(
            seed_record_id="seed-paint-0001",
            parent_category="painting",
            seed_category="interior_painting",
            base_seed_price=1025.0,
            cpi=TEST_CPI,
            scope_unit="sqft",
            formula_source_cell="C7",
            sheet_name="Rehab Estimator",
            workbook_source="BRRRS Calculator (1).xlsx",
            seed_source="BRRRS Calculator",
            seed_source_version="intake 2026-06-10",
        )
        assert record.adjusted_seed_price == 1100.0
        assert record.cpi_uplift_rate == 0.042
        assert record.adjusted_seed_price % 50 == 0

    def test_source_metadata_retained(self):
        record = make_seed_record(
            seed_record_id="seed-paint-0002",
            parent_category="painting",
            seed_category="interior_painting",
            base_seed_price=200.0,
            cpi=TEST_CPI,
            scope_unit="room",
            formula_source_cell="C8",
            sheet_name="Rehab Estimator",
            workbook_source="BRRRS Calculator (1).xlsx",
            seed_source="BRRRS Calculator",
            seed_source_version="intake 2026-06-10",
        )
        assert record.formula_source_cell == "C8"
        assert record.sheet_name == "Rehab Estimator"
        assert record.workbook_source == "BRRRS Calculator (1).xlsx"

    def test_seed_record_is_not_a_transaction_shape(self):
        # Governance: seed rows must not be confusable with live K5
        # transactions — no amount/zip_code/transaction fields exist.
        record = build_record()
        data = record.model_dump()
        for transaction_field in ("amount", "zip_code", "transaction_id", "vendor"):
            assert transaction_field not in data

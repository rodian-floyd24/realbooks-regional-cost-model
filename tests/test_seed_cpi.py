"""Tests for the CPI uplift utility (Tier 1 seed pricing)."""

import pytest

from realbooks_cost_model.seed import (
    CpiAdjustment,
    DEFAULT_CPI_INDEX,
    PROVISIONAL_CPI_ADJUSTMENT,
    adjust_price_for_cpi,
)


class TestAdjustPriceForCpi:
    def test_1000_at_4_2_percent_rounds_up_to_1050(self):
        assert adjust_price_for_cpi(1000, 0.042) == 1050.0

    def test_1025_at_4_2_percent_rounds_up_to_1100(self):
        assert adjust_price_for_cpi(1025, 0.042) == 1100.0

    def test_zero_price_stays_zero(self):
        assert adjust_price_for_cpi(0, 0.042) == 0.0

    def test_exact_multiple_does_not_round_past_itself(self):
        # 1000 * 1.05 = 1050 exactly; float noise must not push it to 1100.
        assert adjust_price_for_cpi(1000, 0.05) == 1050.0

    def test_negative_price_rejected(self):
        with pytest.raises(ValueError):
            adjust_price_for_cpi(-1, 0.042)

    def test_negative_uplift_rejected_by_default(self):
        with pytest.raises(ValueError):
            adjust_price_for_cpi(1000, -0.01)

    def test_negative_uplift_allowed_explicitly(self):
        assert adjust_price_for_cpi(1000, -0.01, allow_negative_uplift=True) == 1000.0

    def test_uplift_below_minus_100_percent_rejected(self):
        with pytest.raises(ValueError):
            adjust_price_for_cpi(1000, -1.5, allow_negative_uplift=True)

    @pytest.mark.parametrize("increment", [0, -50])
    def test_rounding_increment_must_be_positive(self, increment):
        with pytest.raises(ValueError):
            adjust_price_for_cpi(1000, 0.042, rounding_increment=increment)

    def test_custom_increment(self):
        assert adjust_price_for_cpi(101, 0.0, rounding_increment=25) == 125.0

    def test_nonnumeric_inputs_rejected(self):
        with pytest.raises(ValueError):
            adjust_price_for_cpi("a lot", 0.042)
        with pytest.raises(ValueError):
            adjust_price_for_cpi(1000, "high")


class TestCpiMetadata:
    def test_adjustment_metadata_fields(self):
        cpi = CpiAdjustment(
            cpi_uplift_rate=0.042,
            cpi_observation_date="2026-05-01",
            source_url="https://www.bls.gov/cpi/",
            notes="test rate, injected",
        )
        assert cpi.cpi_index_used == DEFAULT_CPI_INDEX
        assert cpi.cpi_uplift_rate == 0.042
        assert str(cpi.cpi_observation_date) == "2026-05-01"

    def test_provisional_default_is_labeled_provisional(self):
        # The shipped default must self-describe as a placeholder, not a
        # published statistic — that label is part of the audit story.
        assert PROVISIONAL_CPI_ADJUSTMENT.notes is not None
        assert "provisional" in PROVISIONAL_CPI_ADJUSTMENT.notes.lower()
        assert PROVISIONAL_CPI_ADJUSTMENT.cpi_index_used == DEFAULT_CPI_INDEX

    def test_adjustment_is_frozen(self):
        with pytest.raises(Exception):
            PROVISIONAL_CPI_ADJUSTMENT.cpi_uplift_rate = 0.9

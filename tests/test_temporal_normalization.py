"""Temporal (PPI) normalization tests."""

import pytest

from realbooks_cost_model.external.temporal_normalization import (
    GENERIC_MATERIAL_GROUP,
    MATERIAL_GROUPS,
    compute_ppi_adjustment_factor,
    infer_material_group_from_category_or_description,
    normalize_cost_to_reference_period,
)


def test_ppi_adjustment_factor_formula():
    assert compute_ppi_adjustment_factor(100.0, 110.0) == pytest.approx(1.1)
    assert compute_ppi_adjustment_factor(120.0, 60.0) == pytest.approx(0.5)
    assert compute_ppi_adjustment_factor(100.0, 100.0) == pytest.approx(1.0)


def test_normalize_cost_applies_factor():
    assert normalize_cost_to_reference_period(200.0, 100.0, 110.0) == pytest.approx(220.0)
    assert normalize_cost_to_reference_period(0.0, 100.0, 110.0) == pytest.approx(0.0)


@pytest.mark.parametrize("bad_index", [0.0, -1.0, -100.0])
def test_ppi_normalization_rejects_zero_or_negative_indices(bad_index):
    with pytest.raises(ValueError):
        compute_ppi_adjustment_factor(bad_index, 100.0)
    with pytest.raises(ValueError):
        compute_ppi_adjustment_factor(100.0, bad_index)
    with pytest.raises(ValueError):
        normalize_cost_to_reference_period(100.0, bad_index, 100.0)
    with pytest.raises(ValueError):
        normalize_cost_to_reference_period(100.0, 100.0, bad_index)


def test_normalize_rejects_negative_amount():
    with pytest.raises(ValueError):
        normalize_cost_to_reference_period(-1.0, 100.0, 110.0)


@pytest.mark.parametrize(
    "category,description,expected",
    [
        ("Lumber", "2x4 framing", "lumber_wood_products"),
        (None, "drywall sheets", "gypsum_products"),
        ("Paint", "interior primer", "paint_coatings"),
        ("Plumbing", "copper pipe", "plumbing_materials"),
        ("Electrical", "12awg wire", "electrical_equipment"),
        ("Concrete", "ready-mix cement", "concrete_cement"),
    ],
)
def test_material_group_keyword_mapping(category, description, expected):
    assert infer_material_group_from_category_or_description(category, description) == expected
    assert expected in MATERIAL_GROUPS


def test_material_group_fallback_is_explicit():
    # Unmatched input must fall back to the explicit generic group AND warn,
    # so the fallback is never silent.
    with pytest.warns(UserWarning):
        group = infer_material_group_from_category_or_description("widgets", "misc stuff")
    assert group == GENERIC_MATERIAL_GROUP
    assert GENERIC_MATERIAL_GROUP in MATERIAL_GROUPS

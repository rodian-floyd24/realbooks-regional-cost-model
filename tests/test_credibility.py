import math

import pytest

from realbooks_cost_model.modeling.credibility import (
    blend_seed_and_live,
    blend_seed_external_live,
    calculate_seed_external_prior,
    credibility_weight,
    effective_sample_size_weight,
    validate_nonnegative_cost,
)


def test_credibility_weight_formula_remains_stable():
    assert credibility_weight(0, k=25) == 0.0
    assert credibility_weight(25, k=25) == pytest.approx(0.5)
    assert credibility_weight(100, k=25) == pytest.approx(0.8)


@pytest.mark.parametrize(
    "n_observations",
    [math.nan, math.inf, -math.inf, True, False, -1],
)
def test_credibility_weight_rejects_invalid_n_observations(n_observations):
    with pytest.raises(ValueError):
        credibility_weight(n_observations, k=25)


@pytest.mark.parametrize(
    "k",
    [math.nan, math.inf, -math.inf, True, False, 0, -1],
)
def test_credibility_weight_rejects_invalid_k(k):
    with pytest.raises(ValueError):
        credibility_weight(10, k=k)


def test_validate_nonnegative_cost_accepts_optional_and_finite_numeric_values():
    assert validate_nonnegative_cost(None, "cost") is None
    assert validate_nonnegative_cost(0, "cost") == 0.0
    assert validate_nonnegative_cost(12, "cost") == 12.0
    assert validate_nonnegative_cost("12.5", "cost") == 12.5


@pytest.mark.parametrize(
    "value",
    [math.nan, math.inf, -math.inf, True, False, -1, "not-a-number"],
)
def test_validate_nonnegative_cost_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        validate_nonnegative_cost(value, "cost")


def test_calculate_seed_external_prior_core_behavior():
    assert calculate_seed_external_prior(1000, None) == 1000
    assert calculate_seed_external_prior(1000, 2000, external_weight=0.2) == 1200
    assert calculate_seed_external_prior(1000, 2000, external_weight=0) == 1000
    assert calculate_seed_external_prior(1000, 2000, external_weight=1) == 2000


@pytest.mark.parametrize(
    "external_weight",
    [math.nan, math.inf, -math.inf, True, False, -0.1, 1.1],
)
def test_calculate_seed_external_prior_rejects_invalid_external_weight(external_weight):
    with pytest.raises(ValueError):
        calculate_seed_external_prior(1000, 2000, external_weight=external_weight)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed_cost": -1, "external_cost": None},
        {"seed_cost": 1000, "external_cost": -1},
        {"seed_cost": math.inf, "external_cost": None},
        {"seed_cost": 1000, "external_cost": math.nan},
    ],
)
def test_calculate_seed_external_prior_rejects_invalid_costs(kwargs):
    with pytest.raises(ValueError):
        calculate_seed_external_prior(**kwargs)


def test_blend_seed_and_live_core_behavior():
    assert blend_seed_and_live(seed_cost=1000, live_cost=None, n_live=10) == 1000
    assert blend_seed_and_live(seed_cost=1000, live_cost=2000, n_live=0) == 1000
    assert blend_seed_and_live(seed_cost=1000, live_cost=2000, n_live=25, k=25) == 1500


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed_cost": 1000, "live_cost": -1, "n_live": 10},
        {"seed_cost": 1000, "live_cost": 2000, "n_live": -1},
        {"seed_cost": 1000, "live_cost": 2000, "n_live": 1, "k": 0},
    ],
)
def test_blend_seed_and_live_rejects_invalid_inputs(kwargs):
    with pytest.raises(ValueError):
        blend_seed_and_live(**kwargs)


def test_blend_seed_external_live_core_behavior():
    assert blend_seed_external_live(1000, None, None, n_live=0) == 1000
    assert blend_seed_external_live(1000, 2000, None, n_live=0, external_weight=0.2) == 1200
    assert blend_seed_external_live(1000, 2000, 1600, n_live=0, external_weight=0.2) == 1200
    assert blend_seed_external_live(1000, 2000, 1600, n_live=25, external_weight=0.2, k=25) == 1400


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": None, "n_live": 0, "external_weight": -0.1},
        {"seed_cost": 1000, "external_cost": None, "live_cost": math.inf, "n_live": 10},
    ],
)
def test_blend_seed_external_live_rejects_invalid_inputs(kwargs):
    with pytest.raises(ValueError):
        blend_seed_external_live(**kwargs)


def test_effective_sample_size_weight_core_behavior():
    assert effective_sample_size_weight(25, reliability=1.0, k=25) == credibility_weight(25, k=25)
    assert effective_sample_size_weight(25, reliability=0.0, k=25) == 0.0
    assert effective_sample_size_weight(100, reliability=0.5, k=25) == pytest.approx(
        credibility_weight(50, k=25)
    )


@pytest.mark.parametrize("reliability", [math.nan, math.inf, -math.inf, -0.1, 1.1])
def test_effective_sample_size_weight_rejects_invalid_reliability(reliability):
    with pytest.raises(ValueError):
        effective_sample_size_weight(10, reliability=reliability)


@pytest.mark.parametrize("reliability", [True, False])
def test_effective_sample_size_weight_rejects_boolean_reliability(reliability):
    with pytest.raises(ValueError):
        effective_sample_size_weight(10, reliability=reliability)

import dataclasses
import math

import pytest

from realbooks_cost_model.modeling.cost_estimator import (
    BlendedCostEstimate,
    blend_seed_external_live,
    estimate_blended_cost,
)


def test_blended_cost_estimate_dataclass_contract_is_stable():
    fields = [field.name for field in dataclasses.fields(BlendedCostEstimate)]

    assert fields == [
        "estimated_cost",
        "prior_cost",
        "seed_cost",
        "external_cost",
        "live_cost",
        "n_live",
        "live_weight",
        "external_weight",
        "method",
    ]
    assert BlendedCostEstimate.__dataclass_params__.frozen is True


def test_estimate_blended_cost_seed_only():
    result = estimate_blended_cost(seed_cost=1000)

    assert result.estimated_cost == 1000
    assert result.prior_cost == 1000
    assert result.seed_cost == 1000
    assert result.live_weight == 0.0
    assert result.external_cost is None
    assert result.live_cost is None
    assert result.n_live == 0.0
    assert result.method == "seed_only"


def test_estimate_blended_cost_seed_external_prior():
    result = estimate_blended_cost(seed_cost=1000, external_cost=2000, external_weight=0.2)

    assert result.prior_cost == 1200
    assert result.estimated_cost == 1200
    assert result.method == "seed_external_prior"


def test_estimate_blended_cost_seed_live_blend():
    result = estimate_blended_cost(seed_cost=1000, live_cost=1400, n_live=25, k=25)

    assert result.live_weight == pytest.approx(0.5)
    assert result.estimated_cost == 1200
    assert result.method == "seed_live_blend"


def test_estimate_blended_cost_seed_external_live_blend():
    result = estimate_blended_cost(
        seed_cost=1000,
        external_cost=2000,
        live_cost=1600,
        external_weight=0.2,
        n_live=25,
        k=25,
    )

    assert result.prior_cost == 1200
    assert result.live_weight == pytest.approx(0.5)
    assert result.estimated_cost == 1400
    assert result.method == "seed_external_live_blend"


def test_estimate_blended_cost_live_supplied_with_zero_credibility_does_not_imply_live_blend():
    seed_only = estimate_blended_cost(seed_cost=1000, live_cost=1400, n_live=0)
    seed_external = estimate_blended_cost(
        seed_cost=1000,
        external_cost=2000,
        live_cost=1400,
        n_live=0,
        external_weight=0.2,
    )

    assert seed_only.live_weight == 0.0
    assert seed_only.estimated_cost == 1000
    assert seed_only.method == "seed_only"

    assert seed_external.live_weight == 0.0
    assert seed_external.estimated_cost == 1200
    assert seed_external.method == "seed_external_prior"


def test_estimate_blended_cost_live_supplied_with_zero_count_does_not_label_live_blend():
    result = estimate_blended_cost(
        seed_cost=1000,
        external_cost=None,
        live_cost=2000,
        n_live=0,
    )

    assert result.live_weight == 0.0
    assert result.estimated_cost == 1000
    assert result.method == "seed_only"


def test_estimate_blended_cost_external_and_live_supplied_with_zero_count_uses_external_prior_label():
    result = estimate_blended_cost(
        seed_cost=1000,
        external_cost=1500,
        live_cost=2000,
        n_live=0,
        external_weight=0.2,
    )

    assert result.live_weight == 0.0
    assert result.estimated_cost == 1100
    assert result.method == "seed_external_prior"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed_cost": -1},
        {"seed_cost": None},
        {"seed_cost": 1000, "live_cost": -1, "n_live": 10},
        {"seed_cost": 1000, "external_cost": -1},
        {"seed_cost": 1000, "external_weight": -0.1},
        {"seed_cost": 1000, "k": 0},
        {"seed_cost": 1000, "n_live": -1},
        {"seed_cost": 1000, "n_live": -1, "live_cost": None},
        {"seed_cost": math.nan},
    ],
)
def test_estimate_blended_cost_rejects_invalid_inputs(kwargs):
    with pytest.raises(ValueError):
        estimate_blended_cost(**kwargs)


@pytest.mark.parametrize(
    "args",
    [
        {"seed_cost": 1000, "external_cost": None, "live_cost": None, "n_live": 0},
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": None, "n_live": 0, "external_weight": 0.2},
        {"seed_cost": 1000, "external_cost": 1500, "live_cost": None, "n_live": 0, "external_weight": 0.2, "k": 25},
        {"seed_cost": 1000, "external_cost": None, "live_cost": 1400, "n_live": 25, "k": 25},
        {"seed_cost": 1000, "external_cost": None, "live_cost": 2000, "n_live": 25, "external_weight": 0.2, "k": 25},
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": 1600, "n_live": 25, "external_weight": 0.2, "k": 25},
        {"seed_cost": 1000, "external_cost": 1500, "live_cost": 2000, "n_live": 25, "external_weight": 0.2, "k": 25},
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": 1600, "n_live": 0, "external_weight": 0.2},
        {"seed_cost": 1000, "external_cost": 1500, "live_cost": 2000, "n_live": 0, "external_weight": 0.2, "k": 25},
        {"seed_cost": 1000, "external_cost": None, "live_cost": 1600, "n_live": 25},
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": 1600, "n_live": 25, "external_weight": 0},
        {"seed_cost": 1000, "external_cost": 1500, "live_cost": None, "n_live": 0, "external_weight": 0.0, "k": 25},
        {"seed_cost": 1000, "external_cost": 2000, "live_cost": 1600, "n_live": 25, "external_weight": 1},
        {"seed_cost": 1000, "external_cost": 1500, "live_cost": None, "n_live": 0, "external_weight": 1.0, "k": 25},
    ],
)
def test_diagnostic_estimate_matches_scalar_compatibility_wrapper(args):
    diagnostic = estimate_blended_cost(**args)
    wrapper_estimate = blend_seed_external_live(**args)

    assert diagnostic.estimated_cost == pytest.approx(wrapper_estimate)

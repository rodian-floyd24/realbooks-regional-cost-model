import pytest

from realbooks_cost_model.pricing.credibility import compute_credibility_weight, blend_local_with_baseline


def test_weight_increases_with_support_and_remains_below_one():
    low = compute_credibility_weight(1, 10)
    high = compute_credibility_weight(50, 10)

    assert low > 0
    assert high > low
    assert high < 1
    assert compute_credibility_weight(0, 10) == 0


def test_high_variance_and_stale_data_lower_weight():
    base = compute_credibility_weight(20, 10)

    assert compute_credibility_weight(20, 10, cost_cv=2.0) < base
    assert compute_credibility_weight(20, 10, recency_days=800) < base


def test_blend_rules():
    assert blend_local_with_baseline(None, 100, 0.5) == 100
    assert blend_local_with_baseline(120, 100, 0) == 100
    assert blend_local_with_baseline(120, 100, 1) == 120
    assert blend_local_with_baseline(120, 100, 0.25) == 105


@pytest.mark.parametrize("args", [(-1, 10), (1, -10)])
def test_weight_negative_inputs_fail(args):
    with pytest.raises(ValueError):
        compute_credibility_weight(*args)


def test_blend_negative_inputs_fail():
    with pytest.raises(ValueError):
        blend_local_with_baseline(-1, 100, 0.5)

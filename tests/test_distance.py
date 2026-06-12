import math

import pytest

from realbooks_cost_model.geo.distance import (
    haversine_distance_miles,
    safe_haversine_distance_miles,
)


def test_haversine_distance_same_point_is_zero():
    assert haversine_distance_miles(27.3, -82.47, 27.3, -82.47) == pytest.approx(0.0)


def test_haversine_distance_valid_distinct_points_is_positive():
    distance = haversine_distance_miles(0, 0, 0, 1)

    assert distance == pytest.approx(69.09, abs=0.5)
    assert distance > 0


@pytest.mark.parametrize(
    "lat",
    [91, -91],
)
def test_haversine_distance_rejects_invalid_latitude(lat):
    with pytest.raises(ValueError):
        haversine_distance_miles(lat, 0, 0, 0)


@pytest.mark.parametrize(
    "lon",
    [181, -181],
)
def test_haversine_distance_rejects_invalid_longitude(lon):
    with pytest.raises(ValueError):
        haversine_distance_miles(0, lon, 0, 0)


@pytest.mark.parametrize(
    "coordinate",
    [None, "not-numeric", math.nan, math.inf, -math.inf],
)
def test_haversine_distance_rejects_missing_nonnumeric_and_nonfinite_coordinates(coordinate):
    with pytest.raises(ValueError):
        haversine_distance_miles(coordinate, 0, 0, 0)


@pytest.mark.parametrize(
    "bad_value",
    [None, "not-numeric", math.nan, math.inf, -math.inf, 91],
)
def test_safe_haversine_distance_returns_none_for_invalid_coordinates(bad_value):
    assert safe_haversine_distance_miles(bad_value, 0, 0, 0) is None


def test_safe_haversine_distance_returns_float_for_valid_coordinates():
    assert safe_haversine_distance_miles(0, 0, 0, 1) == pytest.approx(69.09, abs=0.5)


def test_haversine_distance_handles_antipodal_points_without_roundoff_failure():
    distance = haversine_distance_miles(0, 0, 0, 180)

    assert distance == pytest.approx(math.pi * 3958.7613, rel=1e-12)

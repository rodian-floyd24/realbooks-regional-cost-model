from math import asin, cos, isfinite, radians, sin, sqrt
from typing import Any


EARTH_RADIUS_MILES = 3958.7613


def haversine_distance_miles(
    lat1: Any,
    lon1: Any,
    lat2: Any,
    lon2: Any,
) -> float:
    """
    Calculate great-circle distance between two latitude/longitude points.

    Inputs are decimal degrees. Output is miles.
    """
    lat1_float = _validate_coordinate(lat1, "latitude")
    lon1_float = _validate_coordinate(lon1, "longitude")
    lat2_float = _validate_coordinate(lat2, "latitude")
    lon2_float = _validate_coordinate(lon2, "longitude")

    lat1_rad = radians(lat1_float)
    lon1_rad = radians(lon1_float)
    lat2_rad = radians(lat2_float)
    lon2_rad = radians(lon2_float)

    delta_lat = lat2_rad - lat1_rad
    delta_lon = lon2_rad - lon1_rad

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1_rad) * cos(lat2_rad) * sin(delta_lon / 2) ** 2
    )
    a = min(1.0, max(0.0, a))
    c = 2 * asin(sqrt(a))

    return EARTH_RADIUS_MILES * c


def safe_haversine_distance_miles(
    lat1: Any,
    lon1: Any,
    lat2: Any,
    lon2: Any,
) -> float | None:
    """
    Safely calculate distance, returning None for missing or invalid coordinates.

    This is useful for incomplete ZIP reference records where missing
    coordinates should not crash sparse-region fallback logic.
    """
    try:
        return haversine_distance_miles(lat1, lon1, lat2, lon2)
    except ValueError:
        return None


def _validate_coordinate(value: Any, coordinate_type: str) -> float:
    if value is None:
        raise ValueError(f"{coordinate_type} is required.")

    try:
        coordinate = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{coordinate_type} must be numeric.") from exc

    if not isfinite(coordinate):
        raise ValueError(f"{coordinate_type} must be finite.")

    if coordinate_type == "latitude" and not -90 <= coordinate <= 90:
        raise ValueError("latitude must be between -90 and 90.")

    if coordinate_type == "longitude" and not -180 <= coordinate <= 180:
        raise ValueError("longitude must be between -180 and 180.")

    return coordinate

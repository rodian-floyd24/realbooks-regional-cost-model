import math
from numbers import Integral
from typing import Any

from realbooks_cost_model.geo.zipcodes import ZIP_5_RE, ZIP_PLUS_4_RE


US_STATE_ABBREVIATIONS = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "DC",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
}


SUPPORTED_SOURCE_TYPES = {
    "seed",
    "external_benchmark",
    "live_transaction",
    "receipt_ocr",
    "manual",
}

SUPPORTED_COST_UNITS = {
    "total_project",
    "per_sqft",
    "per_linear_ft",
    "per_item",
    "hourly",
}


def normalize_optional_zip_code(value: Any) -> str | None:
    """
    Return a stripped ZIP code string or None for empty optional ZIP values.

    ZIP codes are identifiers, not numbers. This function preserves leading
    zeros when the caller supplies a string.
    """
    if value is None:
        return None

    zip_code = _coerce_zip_input(value).strip()

    if not zip_code:
        return None

    return _normalize_zip_format(zip_code)


def normalize_required_zip_code(value: Any) -> str:
    """
    Return a stripped ZIP code string for required ZIP fields.

    Empty values are rejected because required ZIP fields are used for
    geographic assignment and grouping.
    """
    zip_code = normalize_optional_zip_code(value)

    if zip_code is None:
        raise ValueError("ZIP code is required.")

    return zip_code


def normalize_state_abbreviation(value: Any) -> str:
    """Validate and uppercase a two-letter US state abbreviation."""
    if value is None:
        raise ValueError("State abbreviation is required.")

    state = str(value).strip().upper()

    if state not in US_STATE_ABBREVIATIONS:
        supported = ", ".join(sorted(US_STATE_ABBREVIATIONS))
        raise ValueError(f"Unsupported state abbreviation '{state}'. Supported values: {supported}.")

    return state


def validate_nonnegative_cost(value: Any, field_name: str = "Cost values") -> float | None:
    """Reject negative, nonnumeric, NaN, and infinite cost values."""
    if value is None:
        return None

    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean.")

    try:
        cost = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric.") from exc

    if not math.isfinite(cost):
        raise ValueError(f"{field_name} must be finite.")

    if cost < 0:
        raise ValueError(f"{field_name} cannot be negative.")

    return cost


def validate_source_type(value: Any) -> str:
    """Validate source type against the supported prototype source taxonomy."""
    if value is None:
        raise ValueError("source_type is required.")

    source_type = str(value).strip().lower()

    if source_type not in SUPPORTED_SOURCE_TYPES:
        supported = ", ".join(sorted(SUPPORTED_SOURCE_TYPES))
        raise ValueError(f"Unsupported source_type '{source_type}'. Supported values: {supported}.")

    return source_type


def validate_cost_unit(value: Any) -> str:
    """Validate cost unit against the supported prototype unit taxonomy."""
    if value is None:
        raise ValueError("cost_unit is required.")

    cost_unit = str(value).strip().lower()

    if cost_unit not in SUPPORTED_COST_UNITS:
        supported = ", ".join(sorted(SUPPORTED_COST_UNITS))
        raise ValueError(f"Unsupported cost_unit '{cost_unit}'. Supported values: {supported}.")

    return cost_unit


def _coerce_zip_input(value: Any) -> str:
    if isinstance(value, bool):
        raise ValueError("ZIP code must be a five-digit string or ZIP+4 string.")

    if isinstance(value, Integral):
        return str(value).zfill(5)

    if isinstance(value, float):
        raise ValueError("ZIP code floats are not supported.")

    return str(value)


def _normalize_zip_format(zip_code: str) -> str:
    if ZIP_5_RE.fullmatch(zip_code):
        return zip_code

    if ZIP_PLUS_4_RE.fullmatch(zip_code):
        return zip_code[:5]

    raise ValueError("ZIP code must be five digits or ZIP+4 format.")

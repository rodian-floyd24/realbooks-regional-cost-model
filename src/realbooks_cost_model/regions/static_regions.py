import re
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Region:
    """Represents a static geographic region used for cost estimation."""
    region_id: str
    state: str
    county: str | None = None
    zip_code: str | None = None
    metro_area: str | None = None


def _is_missing(value) -> bool:
    """True for None, NaN, and pandas NA (the shapes a CSV cell can arrive as)."""
    return bool(pd.isna(value))


def normalize_state(state) -> str:
    """Uppercase, trimmed state token. Raises on empty/missing state."""
    if _is_missing(state):
        raise ValueError("state is required to assign a region (got missing).")
    cleaned = str(state).strip().upper()
    if not cleaned:
        raise ValueError("state is required to assign a region (got empty).")
    return cleaned


def normalize_zip(zip_code) -> str | None:
    """Return a clean 5-digit ZIP, or None if it cannot be normalized.

    Handles the common ingestion artifacts: ZIPs read as floats (``34205.0``),
    ZIP+4 (``34205-1234``), and leading-zero ZIPs lost to int coercion (``2155``).
    Anything that is not ultimately 5 digits returns None so a malformed value
    falls through to county/metro/state instead of producing a junk identifier
    like ``FL_ZIP_34205.0``.
    """
    if _is_missing(zip_code):
        return None
    raw = str(zip_code).strip()
    if not raw:
        return None
    if raw.endswith(".0"):                 # float artifact: 34205.0 -> 34205
        raw = raw[:-2]
    digits = raw.split("-")[0].strip()     # ZIP+4 -> 5-digit prefix
    if not digits.isdigit():
        return None
    if len(digits) < 5:                    # recover leading zeros lost to int coercion
        digits = digits.zfill(5)
    return digits if len(digits) == 5 else None


def normalize_token(value) -> str | None:
    """Lowercase and collapse whitespace to underscores; None if empty/missing."""
    if _is_missing(value):
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    return re.sub(r"\s+", "_", cleaned.lower())


def assign_static_region(
    state: str,
    county: str | None = None,
    zip_code: str | None = None,
    metro_area: str | None = None,
) -> str:
    """
    Assign a simple static region identifier from normalized inputs.

    Inputs are normalized first so the identifier is always well-formed:
    1. Prefer ZIP-level region when a clean 5-digit ZIP is available.
    2. Else use county-level region.
    3. Else use metro (CBSA) -level region.
    4. Else use state-level region.

    ``state`` is required; an empty or missing state raises ``ValueError`` rather
    than emitting a malformed ``_STATE`` identifier.
    """
    state_clean = normalize_state(state)

    zip_clean = normalize_zip(zip_code)
    if zip_clean:
        return f"{state_clean}_ZIP_{zip_clean}"

    county_clean = normalize_token(county)
    if county_clean:
        return f"{state_clean}_COUNTY_{county_clean}"

    metro_clean = normalize_token(metro_area)
    if metro_clean:
        return f"{state_clean}_MSA_{metro_clean}"

    return f"{state_clean}_STATE"

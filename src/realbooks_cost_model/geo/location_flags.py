from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

import pandas as pd

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


LOCATION_FLAGS = {
    "address_conflict",
    "registry_conflict",
    "suite_conflict",
    "service_area_only",
    "out_of_metro_hq",
    "home_based",
    "industrial_shop",
    "office_suite",
    "missing_address",
    "missing_zip",
    "zip_centroid_approximation",
    "search_area_inflation",
    "cross_city_listing",
    "low_geocode_precision",
}

INDUSTRIAL_TERMS = ("industrial", "warehouse", "shop", "flex space", "commerce park")
OFFICE_TERMS = ("suite", " ste ", "office", "business park", "professional center")
HOME_TERMS = ("home-based", "home based", "residential", "residence")


def derive_location_flags(record_or_row: Any, allowed_metro_zips: set[str] | None = None) -> list[str]:
    """Derive deterministic address-quality and geolocation flags."""
    row = _as_mapping(record_or_row)
    flags = set(_list_field(row.get("flags")))
    public_address = _clean(row.get("public_contact_address_raw"))
    registry_address = _clean(row.get("registry_principal_address_raw"))
    operating_address = _clean(row.get("operating_address_raw"))
    full_address = public_address or operating_address or registry_address
    notes = " ".join(
        str(row.get(field) or "")
        for field in ("source_notes", "entity_resolution_notes", "location_confidence", "primary_service_area_raw")
    ).lower()

    if public_address and registry_address and addresses_differ(public_address, registry_address):
        flags.update({"registry_conflict", "address_conflict"})

    suite_tokens = {
        token
        for token in (
            extract_suite_token(public_address or ""),
            extract_suite_token(registry_address or ""),
            extract_suite_token(operating_address or ""),
        )
        if token
    }
    if len(suite_tokens) > 1 or "suite mismatch" in notes or "suite conflict" in notes:
        flags.add("suite_conflict")

    if not full_address:
        flags.add("missing_address")
        if _clean(row.get("search_area")) or _clean(row.get("primary_service_area_raw")):
            flags.add("service_area_only")

    zip_code = _first_present(row, ["canonical_zip", "public_contact_zip", "zip_code", "provider_zip"])
    if not _valid_zip_or_none(zip_code):
        flags.add("missing_zip")

    if str(row.get("coordinate_precision") or "").strip().lower() == "zip_centroid":
        flags.update({"zip_centroid_approximation", "low_geocode_precision"})

    observed_search_areas = _list_field(row.get("observed_search_areas"))
    if is_cross_city_listing(observed_search_areas):
        flags.add("cross_city_listing")

    search_area = _clean(row.get("search_area"))
    provider_city = _clean(_first_present(row, ["canonical_city", "public_contact_city", "hq_city"]))
    if search_area and provider_city and is_search_area_inflated(search_area, provider_city):
        flags.add("search_area_inflation")

    normalized_zip = _valid_zip_or_none(zip_code)
    if allowed_metro_zips is not None and normalized_zip is not None and is_out_of_metro_hq(normalized_zip, allowed_metro_zips):
        flags.add("out_of_metro_hq")
    if "outside search metro" in notes or "out of metro" in notes:
        flags.add("out_of_metro_hq")

    address_and_notes = f"{full_address or ''} {notes}".lower()
    if any(term in address_and_notes for term in HOME_TERMS):
        flags.add("home_based")
    if any(term in address_and_notes for term in INDUSTRIAL_TERMS):
        flags.add("industrial_shop")
    if any(term in f" {address_and_notes} " for term in OFFICE_TERMS):
        flags.add("office_suite")

    return sorted(flags & LOCATION_FLAGS)


def normalize_address_text(value: str | None) -> str:
    """Normalize address text for deterministic comparisons."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    replacements = {
        r"\bstreet\b": "st",
        r"\bavenue\b": "ave",
        r"\broad\b": "rd",
        r"\bdrive\b": "dr",
        r"\bboulevard\b": "blvd",
        r"\bsuite\b": "ste",
        r"\bunit\b": "ste",
        r"\b#\s*": "ste ",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text)
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_suite_token(address: str | None) -> str | None:
    """Extract a normalized suite/unit token from an address if present."""
    text = normalize_address_text(address)
    match = re.search(r"\b(?:ste|apt|unit)\s*([a-z0-9-]+)\b", text)
    if not match:
        return None
    return match.group(1)


def addresses_differ(address_a: str | None, address_b: str | None) -> bool:
    """Return True when two present addresses differ after normalization."""
    normalized_a = normalize_address_text(address_a)
    normalized_b = normalize_address_text(address_b)
    return bool(normalized_a and normalized_b and normalized_a != normalized_b)


def is_cross_city_listing(search_areas: list[str]) -> bool:
    """Return True when a provider is observed in multiple search areas."""
    normalized = {str(area).strip().lower() for area in search_areas if str(area).strip()}
    return len(normalized) > 1


def is_search_area_inflated(search_area: str, provider_city: str) -> bool:
    """Return True when search city differs from provider city."""
    return bool(search_area and provider_city and search_area.strip().lower() != provider_city.strip().lower())


def is_out_of_metro_hq(provider_zip: str, allowed_metro_zips: set[str]) -> bool:
    """Return True when provider ZIP is not in the allowed working metro ZIP set."""
    return normalize_zip_code(provider_zip) not in {normalize_zip_code(zip_code) for zip_code in allowed_metro_zips}


def _as_mapping(record: Any) -> Mapping[str, Any]:
    if isinstance(record, Mapping):
        return record
    if hasattr(record, "model_dump"):
        return record.model_dump()
    if isinstance(record, pd.Series):
        return record.to_dict()
    return vars(record)


def _clean(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _list_field(value: Any) -> list[str]:
    if value is None or (not isinstance(value, list) and pd.isna(value)):
        return []
    if isinstance(value, str):
        parts = re.split(r"[;,|]", value)
    else:
        parts = list(value)
    return [str(part).strip() for part in parts if str(part).strip()]


def _first_present(row: Mapping[str, Any], fields: list[str]) -> Any:
    for field in fields:
        value = row.get(field)
        if _clean(value):
            return value
    return None


def _valid_zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None

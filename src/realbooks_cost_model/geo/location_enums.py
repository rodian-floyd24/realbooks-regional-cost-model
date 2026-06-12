from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

import pandas as pd


class LocationRole(StrEnum):
    """Controlled location-role values for provider/listing geography."""

    JOB_LOCATION = "job_location"
    PROVIDER_HQ = "provider_hq"
    PUBLIC_CONTACT_ADDRESS = "public_contact_address"
    REGISTRY_PRINCIPAL_ADDRESS = "registry_principal_address"
    OPERATING_ADDRESS = "operating_address"
    SERVICE_AREA = "service_area"
    SEARCH_SURFACE_CITY = "search_surface_city"
    UNKNOWN = "unknown"


class LocationConfidence(StrEnum):
    """Controlled location-confidence values for provider/listing geography."""

    EXACT_PUBLIC_MATCH = "exact_public_match"
    REGISTRY_CONFLICT = "registry_conflict"
    SUITE_CONFLICT = "suite_conflict"
    HOME_BASED = "home_based"
    INDUSTRIAL_SHOP = "industrial_shop"
    OFFICE_SUITE = "office_suite"
    SERVICE_AREA_ONLY = "service_area_only"
    OUTSIDE_SEARCH_METRO_HQ = "outside_search_metro_hq"
    ZIP_CENTROID_ONLY = "zip_centroid_only"
    MISSING_ADDRESS = "missing_address"
    UNKNOWN = "unknown"


LOCATION_ROLE_VALUES = {role.value for role in LocationRole}
LOCATION_CONFIDENCE_VALUES = {confidence.value for confidence in LocationConfidence}


def infer_location_role(record: Any) -> str:
    """Infer a transparent location role from listing/entity fields."""
    row = _as_mapping(record)
    explicit = _clean(row.get("location_role"))
    if explicit in LOCATION_ROLE_VALUES:
        return explicit

    if _clean(row.get("public_contact_address_raw")):
        return LocationRole.PUBLIC_CONTACT_ADDRESS.value
    if _clean(row.get("registry_principal_address_raw")):
        return LocationRole.REGISTRY_PRINCIPAL_ADDRESS.value
    if _clean(row.get("operating_address_raw")):
        return LocationRole.OPERATING_ADDRESS.value
    if _clean(row.get("primary_service_area_raw")):
        return LocationRole.SERVICE_AREA.value
    if _clean(row.get("search_area")):
        return LocationRole.SEARCH_SURFACE_CITY.value
    return LocationRole.UNKNOWN.value


def infer_location_confidence(record: Any) -> str:
    """Infer the most important deterministic location-confidence label."""
    row = _as_mapping(record)
    explicit = _clean(row.get("location_confidence"))
    if explicit in LOCATION_CONFIDENCE_VALUES:
        return explicit

    notes = " ".join(
        str(row.get(field) or "")
        for field in ("source_notes", "entity_resolution_notes", "flags", "public_contact_address_raw", "registry_principal_address_raw")
    ).lower()
    precision = _clean(row.get("coordinate_precision"))
    public_address = _clean(row.get("public_contact_address_raw"))
    registry_address = _clean(row.get("registry_principal_address_raw"))

    if "out_of_metro_hq" in notes or "outside search metro" in notes or "out of metro" in notes:
        return LocationConfidence.OUTSIDE_SEARCH_METRO_HQ.value
    if "suite_conflict" in notes or "suite mismatch" in notes or "suite conflict" in notes:
        return LocationConfidence.SUITE_CONFLICT.value
    if public_address and registry_address and _simple_address(public_address) != _simple_address(registry_address):
        return LocationConfidence.REGISTRY_CONFLICT.value
    if "home_based" in notes or "home based" in notes or "residential" in notes:
        return LocationConfidence.HOME_BASED.value
    if any(token in notes for token in ("industrial", "warehouse", "flex", "shop")):
        return LocationConfidence.INDUSTRIAL_SHOP.value
    if any(token in notes for token in ("suite", "ste ", "office", "business park")):
        return LocationConfidence.OFFICE_SUITE.value
    if precision == "zip_centroid":
        return LocationConfidence.ZIP_CENTROID_ONLY.value
    if not public_address and (_clean(row.get("search_area")) or _clean(row.get("primary_service_area_raw"))):
        return LocationConfidence.SERVICE_AREA_ONLY.value
    if not public_address and not registry_address and not _clean(row.get("operating_address_raw")):
        return LocationConfidence.MISSING_ADDRESS.value
    if public_address:
        return LocationConfidence.EXACT_PUBLIC_MATCH.value
    return LocationConfidence.UNKNOWN.value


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
    text = str(value).strip().lower()
    return text or None


def _simple_address(value: str) -> str:
    return "".join(character.lower() for character in value if character.isalnum())

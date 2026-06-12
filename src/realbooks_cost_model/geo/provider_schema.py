from __future__ import annotations

import re
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.validators import normalize_optional_zip_code, normalize_state_abbreviation
from realbooks_cost_model.geo.location_enums import (
    LOCATION_CONFIDENCE_VALUES,
    LOCATION_ROLE_VALUES,
    LocationConfidence,
    LocationRole,
    infer_location_confidence,
    infer_location_role,
)
from realbooks_cost_model.geo.location_flags import derive_location_flags


COORDINATE_PRECISION_VALUES = {"rooftop", "parcel", "street", "zip_centroid", "city_centroid", "unknown"}


class ProviderListingInstance(BaseModel):
    """One marketplace listing row exactly as surfaced in a search context."""

    model_config = ConfigDict(str_strip_whitespace=True)

    listing_id: str | None = None
    source_platform: str = Field(..., min_length=1)
    source_category: str = Field(..., min_length=1)
    search_area: str | None = None
    search_area_state: str | None = None
    business_display_name: str = Field(..., min_length=1)
    service_categories: list[str]
    public_contact_address_raw: str | None = None
    public_contact_city: str | None = None
    public_contact_state: str | None = None
    public_contact_zip: str | None = None
    phone: str | None = None
    website: str | None = None
    rating: float | None = Field(default=None, ge=0, le=5)
    review_count: int | None = Field(default=None, ge=0)
    price_indicators: list[str] = Field(default_factory=list)
    primary_service_area_raw: str | None = None
    hours_raw: str | None = None
    license_raw: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    coordinate_precision: str
    location_role: str = LocationRole.UNKNOWN.value
    location_confidence: str = LocationConfidence.UNKNOWN.value
    flags: list[str] = Field(default_factory=list)
    source_notes: str | None = None

    @field_validator(
        "listing_id",
        "search_area",
        "search_area_state",
        "public_contact_address_raw",
        "public_contact_city",
        "public_contact_state",
        "public_contact_zip",
        "phone",
        "website",
        "primary_service_area_raw",
        "hours_raw",
        "license_raw",
        "source_notes",
        mode="before",
    )
    @classmethod
    def normalize_empty_optional_strings(cls, value: Any) -> str | None:
        return _empty_to_none(value)

    @field_validator("source_platform", "source_category", mode="before")
    @classmethod
    def normalize_lowercase_required(cls, value: Any) -> str:
        text = _empty_to_none(value)
        if text is None:
            raise ValueError("value is required.")
        return text.lower()

    @field_validator("search_area_state", "public_contact_state", mode="before")
    @classmethod
    def normalize_optional_state(cls, value: Any) -> str | None:
        text = _empty_to_none(value)
        return normalize_state_abbreviation(text) if text is not None else None

    @field_validator("public_contact_zip", mode="before")
    @classmethod
    def normalize_zip(cls, value: Any) -> str | None:
        return normalize_optional_zip_code(value)

    @field_validator("service_categories", "price_indicators", "flags", mode="before")
    @classmethod
    def normalize_list_fields(cls, value: Any) -> list[str]:
        return _normalize_list(value)

    @field_validator("service_categories")
    @classmethod
    def normalize_service_categories(cls, value: list[str]) -> list[str]:
        return _dedupe([_slug(category) for category in value if _slug(category)])

    @field_validator("price_indicators")
    @classmethod
    def normalize_price_indicators(cls, value: list[str]) -> list[str]:
        return _dedupe([indicator.strip().upper() for indicator in value if indicator.strip()])

    @field_validator("flags")
    @classmethod
    def normalize_flags(cls, value: list[str]) -> list[str]:
        return sorted(set(_slug(flag) for flag in value if _slug(flag)))

    @field_validator("coordinate_precision", mode="before")
    @classmethod
    def validate_coordinate_precision(cls, value: Any) -> str:
        text = _empty_to_none(value)
        if text is None:
            raise ValueError("coordinate_precision is required.")
        precision = text.lower()
        if precision not in COORDINATE_PRECISION_VALUES:
            raise ValueError(f"coordinate_precision must be one of {sorted(COORDINATE_PRECISION_VALUES)}.")
        return precision

    @field_validator("location_role", mode="before")
    @classmethod
    def normalize_location_role(cls, value: Any) -> str:
        text = _empty_to_none(value)
        if text is None:
            return LocationRole.UNKNOWN.value
        role = text.lower()
        if role not in LOCATION_ROLE_VALUES:
            raise ValueError(f"location_role must be one of {sorted(LOCATION_ROLE_VALUES)}.")
        return role

    @field_validator("location_confidence", mode="before")
    @classmethod
    def normalize_location_confidence(cls, value: Any) -> str:
        text = _empty_to_none(value)
        if text is None:
            return LocationConfidence.UNKNOWN.value
        confidence = text.lower()
        if confidence not in LOCATION_CONFIDENCE_VALUES:
            raise ValueError(f"location_confidence must be one of {sorted(LOCATION_CONFIDENCE_VALUES)}.")
        return confidence

    @model_validator(mode="after")
    def derive_quality_metadata(self) -> "ProviderListingInstance":
        if self.location_role == LocationRole.UNKNOWN.value:
            object.__setattr__(self, "location_role", infer_location_role(self))
        if self.location_confidence == LocationConfidence.UNKNOWN.value:
            object.__setattr__(self, "location_confidence", infer_location_confidence(self))
        object.__setattr__(self, "flags", sorted(set([*self.flags, *derive_location_flags(self)])))
        return self


class CanonicalProviderEntity(BaseModel):
    """Deduplicated provider identity after deterministic entity resolution."""

    model_config = ConfigDict(str_strip_whitespace=True)

    provider_entity_id: str = Field(..., min_length=1)
    canonical_display_name: str = Field(..., min_length=1)
    legal_entity_name: str | None = None
    normalized_business_name: str = Field(..., min_length=1)
    website_domain: str | None = None
    primary_phone: str | None = None
    public_contact_address_raw: str | None = None
    registry_principal_address_raw: str | None = None
    operating_address_raw: str | None = None
    canonical_city: str | None = None
    canonical_state: str | None = None
    canonical_zip: str | None = None
    service_categories: list[str]
    observed_search_areas: list[str]
    observed_source_platforms: list[str]
    listing_instance_count: int = Field(..., gt=0)
    location_role: str = LocationRole.UNKNOWN.value
    location_confidence: str = LocationConfidence.UNKNOWN.value
    coordinate_precision: str
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    flags: list[str] = Field(default_factory=list)
    evidence_listing_ids: list[str] = Field(default_factory=list)
    entity_resolution_notes: str | None = None

    @field_validator(
        "legal_entity_name",
        "website_domain",
        "primary_phone",
        "public_contact_address_raw",
        "registry_principal_address_raw",
        "operating_address_raw",
        "canonical_city",
        "canonical_state",
        "canonical_zip",
        "entity_resolution_notes",
        mode="before",
    )
    @classmethod
    def normalize_optional_strings(cls, value: Any) -> str | None:
        return _empty_to_none(value)

    @field_validator("canonical_state", mode="before")
    @classmethod
    def normalize_canonical_state(cls, value: Any) -> str | None:
        text = _empty_to_none(value)
        return normalize_state_abbreviation(text) if text is not None else None

    @field_validator("canonical_zip", mode="before")
    @classmethod
    def normalize_canonical_zip(cls, value: Any) -> str | None:
        return normalize_optional_zip_code(value)

    @field_validator("service_categories", "observed_search_areas", "observed_source_platforms", "flags", "evidence_listing_ids", mode="before")
    @classmethod
    def normalize_lists(cls, value: Any) -> list[str]:
        return _normalize_list(value)

    @field_validator("service_categories")
    @classmethod
    def dedupe_service_categories(cls, value: list[str]) -> list[str]:
        return sorted(set(_slug(category) for category in value if _slug(category)))

    @field_validator("observed_search_areas", "observed_source_platforms", "evidence_listing_ids")
    @classmethod
    def dedupe_preserving_values(cls, value: list[str]) -> list[str]:
        return _dedupe([item.strip() for item in value if item.strip()])

    @field_validator("flags")
    @classmethod
    def dedupe_flags(cls, value: list[str]) -> list[str]:
        return sorted(set(_slug(flag) for flag in value if _slug(flag)))

    @field_validator("coordinate_precision", mode="before")
    @classmethod
    def validate_coordinate_precision(cls, value: Any) -> str:
        text = _empty_to_none(value)
        if text is None:
            raise ValueError("coordinate_precision is required.")
        precision = text.lower()
        if precision not in COORDINATE_PRECISION_VALUES:
            raise ValueError(f"coordinate_precision must be one of {sorted(COORDINATE_PRECISION_VALUES)}.")
        return precision

    @field_validator("location_role", mode="before")
    @classmethod
    def validate_location_role(cls, value: Any) -> str:
        role = (_empty_to_none(value) or LocationRole.UNKNOWN.value).lower()
        if role not in LOCATION_ROLE_VALUES:
            raise ValueError(f"location_role must be one of {sorted(LOCATION_ROLE_VALUES)}.")
        return role

    @field_validator("location_confidence", mode="before")
    @classmethod
    def validate_location_confidence(cls, value: Any) -> str:
        confidence = (_empty_to_none(value) or LocationConfidence.UNKNOWN.value).lower()
        if confidence not in LOCATION_CONFIDENCE_VALUES:
            raise ValueError(f"location_confidence must be one of {sorted(LOCATION_CONFIDENCE_VALUES)}.")
        return confidence

    @model_validator(mode="after")
    def derive_entity_flags(self) -> "CanonicalProviderEntity":
        if self.location_confidence == LocationConfidence.UNKNOWN.value:
            object.__setattr__(self, "location_confidence", infer_location_confidence(self))
        object.__setattr__(self, "flags", sorted(set([*self.flags, *derive_location_flags(self)])))
        return self


def _empty_to_none(value: Any) -> str | None:
    if value is None or (not isinstance(value, list) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None


def _normalize_list(value: Any) -> list[str]:
    if value is None or (not isinstance(value, list) and pd.isna(value)):
        return []
    if isinstance(value, list):
        values = value
    else:
        values = re.split(r"[;,|]", str(value))
    return [str(item).strip() for item in values if str(item).strip()]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for value in values:
        key = value.lower()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _slug(value: str) -> str:
    text = re.sub(r"[^0-9A-Za-z]+", "_", str(value).strip().lower())
    return re.sub(r"_+", "_", text).strip("_")

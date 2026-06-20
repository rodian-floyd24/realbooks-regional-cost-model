"""Validated records for opt-in external renovation-cost seed priors.

These records are external benchmark priors, not BRRRS workbook rows and not
observed transactions.  The separate schema preserves web lineage without
inventing workbook cell provenance or silently entering geographic support.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


GeoGranularity = Literal["zip", "city", "metro", "state", "regional", "national"]
ScopeTier = Literal["line_item", "project", "regional_headline"]
CostUnit = Literal["each", "sqft", "linear_ft", "hour", "room", "unit", "job", "day"]
FinishTier = Literal["basic", "standard", "premium", "unknown"]
CostComponent = Literal["total", "labor", "material"]


class RawEstimate(BaseModel):
    """Provider-shaped estimate extracted from one saved or fetched page."""

    model_config = ConfigDict(str_strip_whitespace=True)

    source_url: str = Field(..., min_length=1)
    raw_scope_label: str = Field(..., min_length=1)
    raw_value: str = Field(..., min_length=1)
    raw_unit: str | None = None
    geo_key: str = Field(..., min_length=1)
    geo_granularity: str = Field(..., min_length=1)
    category_hint: str | None = None
    taxonomy_label: str | None = None
    source_context: str | None = None
    scope_tier: str = "project"
    quality_tier: str | None = None
    room_or_area: str | None = None
    cost_component: str = "total"


class ExternalSeedRecord(BaseModel):
    """One auditable external benchmark suitable only as an optional prior."""

    model_config = ConfigDict(str_strip_whitespace=True)

    source_site: str = Field(..., min_length=1)
    source_url: str = Field(..., min_length=1)
    retrieved_at: datetime
    geo_key: str = Field(..., min_length=1)
    geo_granularity: GeoGranularity
    taxonomy_node: str = Field(..., min_length=1)
    taxonomy_category: str = Field(..., min_length=1)
    scope_tier: ScopeTier
    value: float = Field(..., ge=0)
    unit: CostUnit
    raw_scope_label: str = Field(..., min_length=1)
    record_hash: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    source_context: str | None = None
    quality_tier: FinishTier = "unknown"
    room_or_area: str | None = None
    cost_component: CostComponent = "total"
    low_scope_resolution: bool = False
    mapping_confidence: str = Field(..., min_length=1)
    mapping_method: str = Field(..., min_length=1)
    manual_review_required: bool = False
    evidence_role: Literal["external_seed_prior"] = "external_seed_prior"
    eligible_for_training_truth: Literal[False] = False
    eligible_for_geo_support: Literal[False] = False

    @field_validator("retrieved_at")
    @classmethod
    def require_utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware UTC")
        return value.astimezone(timezone.utc)

    @field_validator("geo_key")
    @classmethod
    def preserve_geo_key_as_string(cls, value: str) -> str:
        text = str(value).strip()
        return text

    @field_validator("value")
    @classmethod
    def require_finite_value(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("value must be finite")
        return value

    @model_validator(mode="after")
    def enforce_scope_flag(self) -> "ExternalSeedRecord":
        if self.geo_granularity == "zip" and not re.fullmatch(r"\d{5}", self.geo_key):
            raise ValueError("ZIP geo_key must contain exactly five digits")
        if self.scope_tier == "regional_headline" and not self.low_scope_resolution:
            raise ValueError("regional_headline records must be low_scope_resolution")
        return self

    def csv_row(self) -> dict[str, str | float | bool | None]:
        """Return a deterministic flat row suitable for CSV persistence."""
        row = self.model_dump(mode="json")
        row["retrieved_at"] = self.retrieved_at.isoformat().replace("+00:00", "Z")
        return row


def stable_record_hash(identity: dict[str, object]) -> str:
    """Hash source identity fields, deliberately excluding price and fetch time.

    A changed price updates the same logical row on a later run instead of
    creating a duplicate.  Identity values are normalized before hashing.
    """
    normalized = {
        key: str(value).strip().lower() if value is not None else None
        for key, value in sorted(identity.items())
    }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

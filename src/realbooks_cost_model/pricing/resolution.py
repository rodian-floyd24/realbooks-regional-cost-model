from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


GEO_LEVELS = {
    "zip",
    "nearest_zip",
    "zip_cluster",
    "city",
    "zone",
    "county",
    "cbsa",
    "state",
    "regional",
    "service_category_baseline",
    "synthetic_scenario_prior",
    "unresolved",
}
CONFIDENCE_LEVELS = {"high", "medium", "low", "none"}


class GeographicPricingResolution(BaseModel):
    """Auditable result for geographic pricing-resolution decisions."""

    model_config = ConfigDict(str_strip_whitespace=True)

    input_zip: str | None = None
    normalized_zip: str | None = None
    service_category: str = Field(..., min_length=1)
    selected_geo_level: str
    selected_geo_id: str | None = None
    selected_geo_label: str | None = None
    assignment_method: str
    support_count: int = Field(..., ge=0)
    baseline_estimate: float | None = Field(default=None, ge=0)
    local_estimate: float | None = Field(default=None, ge=0)
    final_estimate: float | None = Field(default=None, ge=0)
    credibility_weight: float = Field(..., ge=0.0, le=1.0)
    confidence: str = "none"
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("normalized_zip", mode="before")
    @classmethod
    def normalize_zip(cls, value: Any) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        return normalize_zip_code(value)

    @field_validator("service_category", mode="before")
    @classmethod
    def normalize_service_category(cls, value: Any) -> str:
        text = str(value).strip().lower()
        if not text:
            raise ValueError("service_category is required.")
        return text

    @field_validator("selected_geo_level")
    @classmethod
    def validate_geo_level(cls, value: str) -> str:
        if value not in GEO_LEVELS:
            raise ValueError(f"selected_geo_level must be one of {sorted(GEO_LEVELS)}.")
        return value

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, value: str) -> str:
        if value not in CONFIDENCE_LEVELS:
            raise ValueError(f"confidence must be one of {sorted(CONFIDENCE_LEVELS)}.")
        return value

    @model_validator(mode="after")
    def validate_unresolved_confidence(self) -> "GeographicPricingResolution":
        if self.selected_geo_level == "unresolved" and self.confidence != "none":
            reason = str(self.metadata.get("unresolved_confidence_reason", "")).strip()
            if not reason:
                raise ValueError("unresolved results must use confidence='none' unless metadata documents the reason.")
        return self

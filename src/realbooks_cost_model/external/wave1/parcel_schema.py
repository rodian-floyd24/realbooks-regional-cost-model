"""Florida parcel data as property-context enrichment (Wave 1).

Parcel/assessment values are property context, never rehab cost. The ``cost_role``
is pinned to ``property_context_feature`` and cannot be set to anything else.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.external.source_provenance import CostRole

#: Plausible range for a Florida structure's year built.
_MIN_YEAR_BUILT = 1800
_MAX_YEAR_BUILT = 2100


class FloridaParcelContextRecord(BaseModel):
    """A normalized Florida parcel record used purely as model context.

    Guardrail: this schema deliberately has no cost target. The just-value
    fields are assessment context (property characteristics), not rehab cost.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    parcel_id: str | None = None
    site_address: str = Field(..., min_length=1)
    normalized_site_address: str | None = None
    county: str | None = None
    zip_code: str | None = None
    land_use_code: str | None = None
    year_built: int | None = None
    living_area_sqft: float | None = None
    building_just_value: float | None = None
    land_just_value: float | None = None
    total_just_value: float | None = None
    source_id: str = "florida_statewide_parcels"
    cost_role: CostRole = CostRole.PROPERTY_CONTEXT_FEATURE

    @field_validator("cost_role")
    @classmethod
    def _enforce_feature_role(cls, value: CostRole) -> CostRole:
        if CostRole(value) != CostRole.PROPERTY_CONTEXT_FEATURE:
            raise ValueError(
                "Florida parcel records must have cost_role "
                "'property_context_feature' (assessment values are not rehab cost)."
            )
        return CostRole(value)

    @field_validator(
        "living_area_sqft",
        "building_just_value",
        "land_just_value",
        "total_just_value",
    )
    @classmethod
    def _nonnegative_if_present(cls, value: float | None) -> float | None:
        if value is not None and value < 0:
            raise ValueError("Square footage and values must be nonnegative if present.")
        return value

    @field_validator("year_built")
    @classmethod
    def _plausible_year(cls, value: int | None) -> int | None:
        if value is not None and not (_MIN_YEAR_BUILT <= value <= _MAX_YEAR_BUILT):
            raise ValueError(
                f"year_built {value} is implausible "
                f"(expected {_MIN_YEAR_BUILT}..{_MAX_YEAR_BUILT})."
            )
        return value

    @model_validator(mode="after")
    def _require_address_or_parcel(self) -> "FloridaParcelContextRecord":
        if not (self.parcel_id or self.site_address):
            raise ValueError("Either parcel_id or site_address must be present.")
        return self

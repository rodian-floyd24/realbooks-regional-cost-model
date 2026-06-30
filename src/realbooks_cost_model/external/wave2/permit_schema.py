"""County building-permit record schema (Wave 2).

This is the *raw* declared permit. Its ``cost_role`` is pinned to
``declared_project_cost`` and it carries ``bias_adjusted=False`` — it cannot
enter training targets until the debiasing adapter promotes it to a weak
observation.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.external.source_provenance import CostRole

_MIN_ISSUE_YEAR = 1900
_MAX_ISSUE_YEAR = 2100


class CountyPermitRecord(BaseModel):
    """A single county building-permit record (applicant-declared valuation)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    permit_id: str = Field(..., min_length=1)
    parcel_id: str | None = None
    address: str | None = None
    county: str | None = None
    zip_code: str | None = None
    declared_valuation: float = Field(..., gt=0)
    work_class: str | None = None
    permit_type: str | None = None
    issue_year: int | None = None
    source_id: str = "county_building_permits"
    cost_role: CostRole = CostRole.DECLARED_PROJECT_COST
    bias_adjusted: bool = False

    @field_validator("cost_role")
    @classmethod
    def _enforce_declared_role(cls, value: CostRole) -> CostRole:
        if CostRole(value) != CostRole.DECLARED_PROJECT_COST:
            raise ValueError(
                "Raw county permit records must have cost_role "
                "'declared_project_cost' (valuations are applicant-declared)."
            )
        return CostRole(value)

    @field_validator("issue_year")
    @classmethod
    def _plausible_year(cls, value: int | None) -> int | None:
        if value is not None and not (_MIN_ISSUE_YEAR <= value <= _MAX_ISSUE_YEAR):
            raise ValueError(f"issue_year {value} is implausible.")
        return value

    @model_validator(mode="after")
    def _require_locator(self) -> "CountyPermitRecord":
        if not (self.permit_id or self.parcel_id or self.address):
            raise ValueError("A permit_id, parcel_id, or address is required.")
        return self

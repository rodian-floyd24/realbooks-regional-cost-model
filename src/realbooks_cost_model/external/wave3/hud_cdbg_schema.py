"""HUD CDBG housing-rehabilitation record schema (Wave 3).

These are observed project costs (``observed_project_cost``), but the source is
population-biased, so the raw record carries ``bias_adjusted=False`` and is held
out of targets until the population-bias control runs. ``population_stratum`` is
the field used to align the sample toward a target population.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.external.source_provenance import CostRole

_MIN_YEAR = 1970
_MAX_YEAR = 2100


class HudCdbgRehabRecord(BaseModel):
    """A single HUD CDBG-funded housing-rehabilitation project record."""

    model_config = ConfigDict(str_strip_whitespace=True)

    project_id: str = Field(..., min_length=1)
    address: str | None = None
    county: str | None = None
    zip_code: str | None = None
    project_cost: float = Field(..., gt=0)
    program: str | None = None
    property_type: str | None = None
    population_stratum: str | None = None
    completion_year: int | None = None
    source_id: str = "hud_cdbg_rehab"
    cost_role: CostRole = CostRole.OBSERVED_PROJECT_COST
    bias_adjusted: bool = False

    @field_validator("cost_role")
    @classmethod
    def _enforce_observed_role(cls, value: CostRole) -> CostRole:
        if CostRole(value) != CostRole.OBSERVED_PROJECT_COST:
            raise ValueError(
                "HUD CDBG records must have cost_role 'observed_project_cost'."
            )
        return CostRole(value)

    @field_validator("completion_year")
    @classmethod
    def _plausible_year(cls, value: int | None) -> int | None:
        if value is not None and not (_MIN_YEAR <= value <= _MAX_YEAR):
            raise ValueError(f"completion_year {value} is implausible.")
        return value

    @model_validator(mode="after")
    def _require_locator(self) -> "HudCdbgRehabRecord":
        if not (self.project_id or self.address):
            raise ValueError("A project_id or address is required.")
        return self

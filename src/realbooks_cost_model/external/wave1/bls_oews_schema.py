"""BLS OEWS wages by trade x metro as labor input prices (Wave 1).

OEWS wages are a labor *input price* anchor — a feature / calibration reference,
never an observed contractor invoice and never a training target. The
``cost_role`` is pinned to ``labor_input_price``.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.external.source_provenance import CostRole

#: Explicit, machine-readable limitation carried on every OEWS record.
OEWS_SELF_EMPLOYMENT_LIMITATION = (
    "OEWS excludes self-employed and 1099 trades and is published annually; "
    "treat as a labor input-price anchor, not observed contractor cost."
)


class MetroTradeWageRecord(BaseModel):
    """A metro x occupation wage observation used as a labor input price."""

    model_config = ConfigDict(str_strip_whitespace=True)

    area_code: str = Field(..., min_length=1)
    area_name: str = Field(..., min_length=1)
    occupation_code: str = Field(..., min_length=1)
    occupation_title: str = Field(..., min_length=1)
    wage_statistic: str = Field(..., min_length=1)
    annual_wage: float | None = None
    hourly_wage: float | None = None
    employment: float | None = None
    location_quotient: float | None = None
    reference_year: int
    source_id: str = "bls_oews_wages"
    cost_role: CostRole = CostRole.LABOR_INPUT_PRICE
    limitations: tuple[str, ...] = (OEWS_SELF_EMPLOYMENT_LIMITATION,)

    @field_validator("cost_role")
    @classmethod
    def _enforce_labor_role(cls, value: CostRole) -> CostRole:
        if CostRole(value) != CostRole.LABOR_INPUT_PRICE:
            raise ValueError(
                "OEWS records must have cost_role 'labor_input_price' "
                "(wages are an input-price anchor, not a target)."
            )
        return CostRole(value)

    @field_validator("annual_wage", "hourly_wage", "employment")
    @classmethod
    def _nonnegative_if_present(cls, value: float | None) -> float | None:
        if value is not None and value < 0:
            raise ValueError("Wages and employment must be nonnegative if present.")
        return value

    @field_validator("reference_year")
    @classmethod
    def _plausible_year(cls, value: int) -> int:
        if not (1990 <= value <= 2100):
            raise ValueError(f"reference_year {value} is implausible.")
        return value

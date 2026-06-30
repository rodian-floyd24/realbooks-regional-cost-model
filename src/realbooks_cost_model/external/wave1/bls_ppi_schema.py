"""BLS PPI construction-material series as temporal adjustment factors (Wave 1).

PPI series are admitted only as ``temporal_price_adjustment_factor`` for
normalization. They never become a prediction target. ``material_group`` must be
a controlled group (see ``temporal_normalization.MATERIAL_GROUPS``) or the
explicit ``generic_construction_materials`` fallback.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.external.source_provenance import CostRole
from realbooks_cost_model.external.temporal_normalization import (
    GENERIC_MATERIAL_GROUP,
    MATERIAL_GROUPS,
)


class MaterialPPIRecord(BaseModel):
    """A single PPI material-index observation used for temporal normalization."""

    model_config = ConfigDict(str_strip_whitespace=True)

    series_id: str = Field(..., min_length=1)
    material_group: str = Field(..., min_length=1)
    period: str = Field(..., min_length=1)
    index_value: float
    reference_period: str | None = None
    source_id: str = "bls_ppi_materials"
    cost_role: CostRole = CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR

    @field_validator("cost_role")
    @classmethod
    def _enforce_temporal_role(cls, value: CostRole) -> CostRole:
        if CostRole(value) != CostRole.TEMPORAL_PRICE_ADJUSTMENT_FACTOR:
            raise ValueError(
                "PPI records must have cost_role 'temporal_price_adjustment_factor' "
                "(indices normalize cost over time, they are not a target)."
            )
        return CostRole(value)

    @field_validator("index_value")
    @classmethod
    def _positive_index(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("index_value must be positive.")
        return value

    @field_validator("material_group")
    @classmethod
    def _controlled_material_group(cls, value: str) -> str:
        if value not in MATERIAL_GROUPS:
            raise ValueError(
                f"material_group {value!r} is not controlled; use one of "
                f"{sorted(MATERIAL_GROUPS)} or the explicit "
                f"{GENERIC_MATERIAL_GROUP!r} fallback."
            )
        return value

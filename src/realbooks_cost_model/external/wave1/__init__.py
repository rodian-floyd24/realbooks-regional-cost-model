"""Wave 1 schema contracts for low-risk external enrichment/normalization.

Wave 1 sources (Florida parcels, BLS OEWS wages, BLS PPI material indices) are
admitted only as property-context features, labor input prices, and temporal
normalization factors respectively. None of these schemas can express an
observed cost target — that is enforced at the field level via ``cost_role``.
"""

from realbooks_cost_model.external.wave1.bls_oews_schema import (
    OEWS_SELF_EMPLOYMENT_LIMITATION,
    MetroTradeWageRecord,
)
from realbooks_cost_model.external.wave1.bls_ppi_schema import MaterialPPIRecord
from realbooks_cost_model.external.wave1.parcel_schema import FloridaParcelContextRecord

__all__ = [
    "FloridaParcelContextRecord",
    "MetroTradeWageRecord",
    "MaterialPPIRecord",
    "OEWS_SELF_EMPLOYMENT_LIMITATION",
]

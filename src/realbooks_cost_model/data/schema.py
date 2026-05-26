from pydantic import BaseModel, Field


class RehabTransaction(BaseModel):
    """
    Canonical transaction record for rehab-cost modeling.

    This schema is intentionally provisional. It should be revised after
    inspecting actual RealBooks historical transaction fields.
    """
    transaction_id: str
    amount: float = Field(..., ge=0)

    category: str
    state: str

    property_id: str | None = None
    investor_id: str | None = None
    project_id: str | None = None

    county: str | None = None
    zip_code: str | None = None
    metro_area: str | None = None

    subcategory: str | None = None
    vendor: str | None = None
    transaction_date: str | None = None
    property_type: str | None = None

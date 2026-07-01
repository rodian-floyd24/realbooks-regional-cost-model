"""Normalized schemas for Florida multi-metro support sources."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FloridaMultiMetroCostRole(StrEnum):
    """Source roles for the Florida multi-metro foundation."""

    EXTERNAL_BENCHMARK_OBSERVATION = "external_benchmark_observation"
    AGGREGATE_MARKET_CONTEXT = "aggregate_market_context"
    PROPERTY_CONTEXT = "property_context"
    LABOR_COST_INDEX = "labor_cost_index"
    MATERIAL_TIME_INDEX = "material_time_index"
    DEMAND_PRESSURE_INDEX = "demand_pressure_index"


class FloridaMultiMetroSourceType(StrEnum):
    """Source production process for registry rows."""

    MUNICIPAL_PERMIT_OPEN_DATA = "municipal_permit_open_data"
    FEDERAL_STATISTICAL_SURVEY = "federal_statistical_survey"
    STATE_ADMINISTRATIVE_PARCEL = "state_administrative_parcel"
    FEDERAL_STATISTICAL_INDEX = "federal_statistical_index"


class TermsStatus(StrEnum):
    DOCUMENTED_PUBLIC = "documented_public"
    REVIEW_REQUIRED = "review_required"
    DEFERRED = "deferred"


class FetchStatus(StrEnum):
    LIVE_OPTIONAL = "live_optional"
    FIXTURE_ONLY = "fixture_only"
    DEFERRED = "deferred"


class SupportStatus(StrEnum):
    NOT_STARTED = "not_started"
    CONTEXT_ONLY = "context_only"
    BENCHMARK_ONLY = "benchmark_only"
    CANDIDATE_MULTI_METRO_SUPPORT = "candidate_multi_metro_support"
    MEETS_MINIMUM_SUPPORT = "meets_minimum_support"


CONTEXT_OR_INDEX_ROLES = {
    FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT,
    FloridaMultiMetroCostRole.PROPERTY_CONTEXT,
    FloridaMultiMetroCostRole.LABOR_COST_INDEX,
    FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX,
    FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX,
}


class GovernedModel(BaseModel):
    """Base model with repo-style string trimming."""

    model_config = ConfigDict(str_strip_whitespace=True, use_enum_values=False)


class FloridaMultiMetroSourceRecord(GovernedModel):
    """Canonical registry/source manifest row."""

    source_id: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    source_url: str = Field(..., min_length=1)
    provider: str = Field(..., min_length=1)
    geographic_grain: str = Field(..., min_length=1)
    temporal_grain: str = Field(..., min_length=1)
    record_grain: str = Field(..., min_length=1)
    cost_role: FloridaMultiMetroCostRole
    source_type: FloridaMultiMetroSourceType
    training_observation_eligible: bool = False
    requires_credentials: bool = False
    terms_status: TermsStatus
    fetch_status: FetchStatus
    last_verified_date: date
    known_limitations: tuple[str, ...] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _training_role_guard(self) -> "FloridaMultiMetroSourceRecord":
        if self.training_observation_eligible:
            raise ValueError(
                "Florida multi-metro sources are not direct training observations; "
                "internal receipts/invoices remain the only ground-truth labels."
            )
        return self


class PermitBenchmarkObservation(GovernedModel):
    """Applicant-declared permit valuation, admitted only as benchmark evidence."""

    source_id: str = Field(..., min_length=1)
    jurisdiction: str = Field(..., min_length=1)
    metro: str | None = None
    county: str | None = None
    city: str | None = None
    permit_number: str = Field(..., min_length=1)
    parcel_id: str | None = None
    address_raw: str | None = None
    issued_date: date | None = None
    application_date: date | None = None
    final_date: date | None = None
    work_type: str | None = None
    permit_type: str | None = None
    description: str | None = None
    declared_valuation: float = Field(..., ge=0)
    valuation_currency: str = "USD"
    normalized_scope_category: str = Field(..., min_length=1)
    residential_flag: bool
    geographic_precision: str = Field(..., min_length=1)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION
    training_observation_eligible: bool = False
    limitations: tuple[str, ...] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _guard_permit_role(self) -> "PermitBenchmarkObservation":
        if self.cost_role != FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION:
            raise ValueError("Permit valuations must be external benchmark observations.")
        if self.training_observation_eligible:
            raise ValueError("Permit valuations are not invoice truth and are not training labels.")
        if not any("not invoice" in note.lower() or "applicant" in note.lower() for note in self.limitations):
            raise ValueError("Permit valuations require limitations explaining applicant/self-reported value.")
        return self


class AggregatePermitMarketContext(GovernedModel):
    """Census BPS aggregate market activity context."""

    source_id: str = Field(..., min_length=1)
    year: int = Field(..., ge=1900, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    state: str = Field(..., min_length=2)
    county: str | None = None
    cbsa: str | None = None
    place: str | None = None
    units_authorized: int = Field(..., ge=0)
    construction_valuation: float | None = Field(default=None, ge=0)
    structure_type: str = Field(..., min_length=1)
    geographic_grain: str = Field(..., min_length=1)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT

    @field_validator("cost_role")
    @classmethod
    def _role(cls, value: FloridaMultiMetroCostRole) -> FloridaMultiMetroCostRole:
        if value != FloridaMultiMetroCostRole.AGGREGATE_MARKET_CONTEXT:
            raise ValueError("Census BPS is aggregate market context only.")
        return value


class ParcelContextRecord(GovernedModel):
    """FDOR/statewide parcel property context."""

    source_id: str = Field(..., min_length=1)
    parcel_id: str = Field(..., min_length=1)
    county: str | None = None
    site_address: str | None = None
    land_use_code: str | None = None
    year_built: int | None = Field(default=None, ge=1800, le=2100)
    living_area: float | None = Field(default=None, ge=0)
    assessed_value: float | None = Field(default=None, ge=0)
    just_value: float | None = Field(default=None, ge=0)
    improvement_value: float | None = Field(default=None, ge=0)
    geometry_available: bool = False
    geographic_precision: str = Field(..., min_length=1)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.PROPERTY_CONTEXT

    @field_validator("cost_role")
    @classmethod
    def _role(cls, value: FloridaMultiMetroCostRole) -> FloridaMultiMetroCostRole:
        if value != FloridaMultiMetroCostRole.PROPERTY_CONTEXT:
            raise ValueError("Parcel data is property context, not a cost label.")
        return value


class LaborCostIndexRecord(GovernedModel):
    """BLS OEWS metro/trade labor-cost index record."""

    source_id: str = Field(..., min_length=1)
    year: int = Field(..., ge=1900, le=2100)
    metro: str = Field(..., min_length=1)
    occupation_code: str = Field(..., min_length=1)
    occupation_title: str = Field(..., min_length=1)
    median_hourly_wage: float | None = Field(default=None, gt=0)
    mean_hourly_wage: float | None = Field(default=None, gt=0)
    employment: float | None = Field(default=None, ge=0)
    relative_labor_cost_index: float = Field(..., gt=0)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.LABOR_COST_INDEX

    @field_validator("cost_role")
    @classmethod
    def _role(cls, value: FloridaMultiMetroCostRole) -> FloridaMultiMetroCostRole:
        if value != FloridaMultiMetroCostRole.LABOR_COST_INDEX:
            raise ValueError("OEWS is a labor-cost index, not observed cost.")
        return value


class MaterialCostIndexRecord(GovernedModel):
    """BLS PPI material/time index record."""

    source_id: str = Field(..., min_length=1)
    period: str = Field(..., min_length=1)
    series_id: str = Field(..., min_length=1)
    series_name: str = Field(..., min_length=1)
    index_value: float = Field(..., gt=0)
    relative_material_cost_index: float = Field(..., gt=0)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX

    @field_validator("cost_role")
    @classmethod
    def _role(cls, value: FloridaMultiMetroCostRole) -> FloridaMultiMetroCostRole:
        if value != FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX:
            raise ValueError("PPI is a material/time index, not observed cost.")
        return value


class DemandPressureIndexRecord(GovernedModel):
    """FHFA HPI demand/market-pressure index record."""

    source_id: str = Field(..., min_length=1)
    period: str = Field(..., min_length=1)
    geographic_grain: str = Field(..., min_length=1)
    geographic_value: str = Field(..., min_length=1)
    hpi_value: float = Field(..., gt=0)
    relative_demand_pressure_index: float = Field(..., gt=0)
    cost_role: FloridaMultiMetroCostRole = FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX

    @field_validator("cost_role")
    @classmethod
    def _role(cls, value: FloridaMultiMetroCostRole) -> FloridaMultiMetroCostRole:
        if value != FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX:
            raise ValueError("FHFA HPI is demand pressure, not construction-cost truth.")
        return value


class SupportReportRow(GovernedModel):
    """One support-report row for a metro/source pair."""

    metro: str = Field(..., min_length=1)
    county: str | None = None
    source_id: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    cost_role: FloridaMultiMetroCostRole
    row_count: int = Field(..., ge=0)
    distinct_scope_count: int = Field(..., ge=0)
    date_min: date | None = None
    date_max: date | None = None
    has_declared_valuation: bool = False
    has_property_context: bool = False
    has_labor_index: bool = False
    has_material_index: bool = False
    has_demand_index: bool = False
    training_observation_eligible_count: int = Field(..., ge=0)
    benchmark_observation_count: int = Field(..., ge=0)
    support_status: SupportStatus
    limitations: str = Field(..., min_length=1)


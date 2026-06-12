"""Reference and benchmark schemas for the RealBooks rehab-cost model.

This module holds the *reference/benchmark* schemas
(`ExternalBenchmarkCostRecord`, `ZipCodeRecord`, `RehabCostObservation`).
Transaction-level schemas (`RehabTransaction`, `CanonicalTransaction`) live in
``realbooks_cost_model.data.transaction_schema``. The two modules were previously
named ``schemas`` and ``schema`` (easy to confuse); ``schemas`` is retained as a
backward-compatible re-export shim.
"""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.validators import (
    normalize_optional_zip_code,
    normalize_required_zip_code,
    normalize_state_abbreviation,
    validate_cost_unit,
    validate_nonnegative_cost,
    validate_source_type,
)


class ExternalBenchmarkCostRecord(BaseModel):
    """
    External benchmark or seed pricing record for a rehab service.

    External benchmark costs are useful as priors or comparison points, not as
    ground-truth labels for RealBooks live transaction behavior.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    service_category: str = Field(..., min_length=1)
    sub_category: str | None = None
    city: str = Field(..., min_length=1)
    state: str
    zip_code: str | None = None
    reported_low_price: float | None = Field(default=None)
    reported_median_price: float | None = Field(default=None)
    reported_high_price: float | None = Field(default=None)
    source_name: str = Field(..., min_length=1)
    source_url: str | None = None
    collection_date: date
    notes: str | None = None

    @field_validator("state", mode="before")
    @classmethod
    def validate_state(cls, value: object) -> str:
        return normalize_state_abbreviation(value)

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str | None:
        return normalize_optional_zip_code(value)

    @field_validator("reported_low_price", "reported_median_price", "reported_high_price")
    @classmethod
    def validate_reported_prices(cls, value: float | None) -> float | None:
        return validate_nonnegative_cost(value)

    @model_validator(mode="after")
    def validate_price_range(self) -> "ExternalBenchmarkCostRecord":
        prices = [
            self.reported_low_price,
            self.reported_median_price,
            self.reported_high_price,
        ]

        if all(price is None for price in prices):
            raise ValueError(
                "At least one of reported_low_price, reported_median_price, "
                "or reported_high_price is required."
            )

        if (
            self.reported_low_price is not None
            and self.reported_median_price is not None
            and self.reported_low_price > self.reported_median_price
        ):
            raise ValueError("reported_low_price must be less than or equal to reported_median_price.")

        if (
            self.reported_median_price is not None
            and self.reported_high_price is not None
            and self.reported_median_price > self.reported_high_price
        ):
            raise ValueError("reported_median_price must be less than or equal to reported_high_price.")

        if (
            self.reported_low_price is not None
            and self.reported_high_price is not None
            and self.reported_low_price > self.reported_high_price
        ):
            raise ValueError("reported_low_price must be less than or equal to reported_high_price.")

        return self


class ZipCodeRecord(BaseModel):
    """
    ZIP-level reference geography record.

    ZIP codes are stored as strings to preserve leading zeros and support joins
    against transaction and benchmark datasets.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    zip_code: str
    city: str = Field(..., min_length=1)
    county: str = Field(..., min_length=1)
    state: str
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    median_home_value: float | None = Field(default=None)
    population_density: float | None = Field(default=None)

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str:
        return normalize_required_zip_code(value)

    @field_validator("state", mode="before")
    @classmethod
    def validate_state(cls, value: object) -> str:
        return normalize_state_abbreviation(value)

    @field_validator("median_home_value", "population_density")
    @classmethod
    def validate_nonnegative_reference_values(cls, value: float | None) -> float | None:
        return validate_nonnegative_cost(value)


class RehabCostObservation(BaseModel):
    """
    Unified rehab-cost observation used for model training and evaluation.

    Observations may come from seed data, external benchmarks, live RealBooks
    transactions, receipt OCR, or manual records.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    observation_id: str = Field(..., min_length=1)
    project_id: str | None = None
    investor_id: str | None = None
    service_category: str = Field(..., min_length=1)
    sub_category: str | None = None
    zip_code: str
    cost_value: float
    cost_unit: str = Field(..., min_length=1)
    transaction_date: date | None = None
    source_type: str = Field(..., min_length=1)

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str:
        return normalize_required_zip_code(value)

    @field_validator("source_type", mode="before")
    @classmethod
    def validate_observation_source_type(cls, value: object) -> str:
        return validate_source_type(value)

    @field_validator("cost_unit", mode="before")
    @classmethod
    def validate_observation_cost_unit(cls, value: object) -> str:
        return validate_cost_unit(value)

    @field_validator("cost_value")
    @classmethod
    def validate_observation_cost_value(cls, value: float) -> float:
        cost = validate_nonnegative_cost(value)

        if cost is None:
            raise ValueError("cost_value is required.")

        return cost

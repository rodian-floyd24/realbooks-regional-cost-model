from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.data.validators import (
    normalize_optional_zip_code,
    normalize_state_abbreviation,
    validate_nonnegative_cost,
    validate_source_type,
)


ANGIES_LIST_MANUAL_COLLECTION_COLUMNS = [
    "service_category",
    "sub_category",
    "city",
    "state",
    "zip_code",
    "reported_low_price",
    "reported_median_price",
    "reported_high_price",
    "source_name",
    "source_url",
    "collection_date",
    "notes",
]

TEXT_PRESERVE_COLUMNS = {
    "service_category",
    "sub_category",
    "city",
    "state",
    "zip_code",
    "source_name",
    "source_url",
    "notes",
}


class AngiesListManualCollectionRecord(BaseModel):
    """
    Manually collected external benchmark pricing row.

    This schema is for approved, human-reviewed public benchmark collection
    only. It must not be used to store private account data, credentials,
    copied webpage content, contractor identities, personal data, or scraped
    source content that RealBooks is not permitted to collect.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    service_category: str = Field(..., min_length=1)
    sub_category: str | None = None
    city: str | None = None
    state: str | None = None
    zip_code: str | None = None
    reported_low_price: float | None = Field(default=None)
    reported_median_price: float | None = Field(default=None)
    reported_high_price: float | None = Field(default=None)
    source_name: str = Field(..., min_length=1)
    source_type: str = "external_benchmark"
    source_url: str | None = None
    collection_date: date
    notes: str | None = None

    @field_validator("sub_category", "city", "source_url", "notes", mode="before")
    @classmethod
    def normalize_blank_optional_text(cls, value: object) -> str | None:
        return normalize_optional_text(value)

    @field_validator("state", mode="before")
    @classmethod
    def validate_state(cls, value: object) -> str | None:
        if value is None or str(value).strip() == "":
            return None

        return normalize_state_abbreviation(value)

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str | None:
        return normalize_optional_zip_code(value)

    @field_validator("reported_low_price", "reported_median_price", "reported_high_price")
    @classmethod
    def validate_prices(cls, value: float | None) -> float | None:
        return validate_nonnegative_cost(value)

    @field_validator("source_type", mode="before")
    @classmethod
    def validate_benchmark_source_type(cls, value: object) -> str:
        return validate_source_type(value)

    @model_validator(mode="after")
    def validate_price_range(self) -> "AngiesListManualCollectionRecord":
        if (
            self.reported_low_price is None
            and self.reported_median_price is None
            and self.reported_high_price is None
        ):
            raise ValueError(
                "At least one of reported_low_price, reported_median_price, "
                "or reported_high_price must be provided."
            )

        if (
            self.reported_low_price is not None
            and self.reported_median_price is not None
            and self.reported_low_price > self.reported_median_price
        ):
            raise ValueError("reported_low_price cannot exceed reported_median_price.")

        if (
            self.reported_median_price is not None
            and self.reported_high_price is not None
            and self.reported_median_price > self.reported_high_price
        ):
            raise ValueError("reported_median_price cannot exceed reported_high_price.")

        if (
            self.reported_low_price is not None
            and self.reported_high_price is not None
            and self.reported_low_price > self.reported_high_price
        ):
            raise ValueError("reported_low_price cannot exceed reported_high_price.")

        return self

    @model_validator(mode="after")
    def validate_geographic_signal(self) -> "AngiesListManualCollectionRecord":
        has_geographic_signal = any((self.city, self.state, self.zip_code))
        is_source_attributed_national_row = (
            self.source_url is not None
            and self.notes is not None
            and "national" in self.notes.lower()
        )

        if not has_geographic_signal and not is_source_attributed_national_row:
            raise ValueError(
                "At least one geographic field must be provided unless the row "
                "is a source-attributed national benchmark."
            )

        return self


def normalize_optional_text(value: object) -> str | None:
    """Return stripped optional text or None for blank manual-entry fields."""
    if value is None:
        return None

    text = str(value).strip()

    if not text:
        return None

    return text

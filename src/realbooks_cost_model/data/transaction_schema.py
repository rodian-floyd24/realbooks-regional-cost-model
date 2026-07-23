"""Transaction-level schemas for the RealBooks rehab-cost pipelines.

This module holds the *transaction* schemas (`RehabTransaction`,
`CanonicalTransaction`). Reference/benchmark schemas
(`ExternalBenchmarkCostRecord`, `ZipCodeRecord`, `RehabCostObservation`) live in
``realbooks_cost_model.data.schemas``. The two modules were previously named
``schema`` and ``schemas`` (easy to confuse); ``schema`` is retained as a
backward-compatible re-export shim.
"""

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from realbooks_cost_model.data.validators import (
    normalize_optional_zip_code,
    normalize_state_abbreviation,
)

# ---------------------------------------------------------------------------
# Controlled vocabularies for optional job-scope fields (additive, 2026-06).
#
# These fields are OPTIONAL for backward compatibility: existing rows without
# them validate unchanged. When present they must use the controlled values
# below so future job-scope modeling does not inherit free-text noise. They are
# data-collection targets, not modeling inputs yet — no estimator, resolver, or
# demo reads them. See docs/methodology/job_scope_fields.md.
# ---------------------------------------------------------------------------
VALID_SCOPE_UNITS = frozenset(
    {
        # Legacy canonical values retained for existing transaction rows.
        "each",
        "sqft",
        "linear_ft",
        "hour",
        "room",
        "unit",
        "job",
        "day",
        # Additive operational-intake values.
        "cubic_yard",
        "fixture",
        "opening",
        "appliance",
        "unknown",
        "not_applicable",
    }
)
VALID_JOB_COMPLEXITY_LEVELS = frozenset({"low", "medium", "high", "unknown"})
VALID_FINISH_LEVELS = frozenset({"basic", "standard", "premium", "unknown"})
VALID_URGENCY_LEVELS = frozenset({"routine", "urgent", "emergency", "unknown"})
VALID_REPAIR_OR_REPLACE = frozenset(
    {
        "repair",
        "partial_replacement",
        "full_replacement",
        "new_installation",
        "inspection_or_diagnostic",
        "maintenance",
        "unknown",
        "not_applicable",
        # Backward-compatible values already present in repository contracts.
        "replace",
        "install",
    }
)
VALID_INTERIOR_OR_EXTERIOR = frozenset({"interior", "exterior", "both", "unknown"})
VALID_OCCUPIED_STATUS = frozenset({"occupied", "vacant", "unknown"})

_CONTROLLED_JOB_SCOPE_VOCABULARIES: dict[str, frozenset[str]] = {
    "scope_unit": VALID_SCOPE_UNITS,
    "job_complexity": VALID_JOB_COMPLEXITY_LEVELS,
    "finish_level": VALID_FINISH_LEVELS,
    "urgency": VALID_URGENCY_LEVELS,
    "repair_or_replace": VALID_REPAIR_OR_REPLACE,
    "interior_or_exterior": VALID_INTERIOR_OR_EXTERIOR,
    "occupied_status": VALID_OCCUPIED_STATUS,
}


def normalize_controlled_value(field_name: str, value: object) -> str | None:
    """Normalize an optional controlled-vocabulary value, raising on unknowns.

    None and empty/whitespace strings normalize to None (the field is optional).
    Other values are lowercased/stripped and must be in the field's vocabulary.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    vocabulary = _CONTROLLED_JOB_SCOPE_VOCABULARIES[field_name]
    if text not in vocabulary:
        raise ValueError(
            f"{field_name}={text!r} is not a controlled value; expected one of "
            f"{sorted(vocabulary)} (or omit the field)."
        )
    return text


class RehabTransaction(BaseModel):
    """
    Legacy transaction schema used by the first training-data pipeline.

    ZIP codes are optional but, when present, are preserved as normalized
    strings. `amount` is the current prototype modeling target.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    transaction_id: str
    amount: float = Field(..., ge=0)
    category: str
    state: str
    property_id: Optional[str] = None
    investor_id: Optional[str] = None
    project_id: Optional[str] = None
    county: Optional[str] = None
    zip_code: Optional[str] = None
    metro_area: Optional[str] = None
    subcategory: Optional[str] = None
    vendor: Optional[str] = None
    transaction_date: Optional[date] = None
    property_type: Optional[str] = None

    @field_validator("state", mode="before")
    @classmethod
    def validate_state(cls, value: object) -> str:
        return normalize_state_abbreviation(value)

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str | None:
        return normalize_optional_zip_code(value)


class PurchaseChannel(str, Enum):
    """Coarse purchase-channel class (Phase 3, promotion & provenance loop).

    A product intake field, answered in product terms: "Is this a retail
    material purchase, a contracted service, or unknown?" The stored feature
    is the coarse class only — never a vendor identifier. Unanswered or
    ambiguous intake is ``unknown``, never a guessed class.
    """

    retail_materials = "retail_materials"
    contracted_service = "contracted_service"
    unknown = "unknown"


class PurchaseChannelSource(str, Enum):
    """Provenance of a purchase_channel value, first-class and mandatory.

    Forward intake writes ``operator_entered``. ``vendor_class_backfill``
    may be written by exactly one producer — the ADR-0011-reviewed ETL
    (``ingestion/vendor_class_backfill.py``) — under the five binding
    conditions of ADR 0011 (Accepted, Raymond, 2026-07-09). Enforced by
    ``tests/test_vendor_backfill_gate.py``.
    """

    operator_entered = "operator_entered"
    vendor_class_backfill = "vendor_class_backfill"


# The product-facing intake question for purchase_channel, in product terms.
PURCHASE_CHANNEL_INTAKE_QUESTION = (
    "Is this a retail material purchase, a contracted service, or unknown?"
)


class CanonicalTransaction(BaseModel):
    """
    Canonical modeling table schema for RealBooks MVP.
    """
    model_config = ConfigDict(str_strip_whitespace=True)

    record_id: str
    project_id: Optional[str] = None
    item_name_raw: str
    item_category: str
    item_subcategory: Optional[str] = None

    zip_code: Optional[str] = None
    property_address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    city: Optional[str] = None
    county: Optional[str] = None
    state: str
    cbsa_code: Optional[str] = None
    cbsa_name: Optional[str] = None
    geo_precision: Optional[str] = None
    geo_source: Optional[str] = None
    regional_cost_zone: Optional[str] = None
    candidate_pricing_zone: Optional[str] = None

    observed_cost: float = Field(..., ge=0)
    quantity: Optional[float] = None
    unit_type: Optional[str] = None
    unit: Optional[str] = None
    unit_cost: Optional[float] = None
    room_or_system: Optional[str] = None
    urgency: Optional[str] = None
    job_size: Optional[str] = None
    material_labor_split: Optional[str] = None
    vendor_base_zip: Optional[str] = None

    # Optional job-scope fields (additive, 2026-06). All optional so historical
    # rows validate unchanged; controlled vocabularies enforced when present.
    # See docs/methodology/job_scope_fields.md. None of these feed the canonical resolver.
    service_subcategory: Optional[str] = None
    scope_unit: Optional[str] = None
    scope_quantity: Optional[float] = Field(default=None, ge=0)
    job_complexity: Optional[str] = None
    property_type: Optional[str] = None
    finish_level: Optional[str] = None
    labor_hours: Optional[float] = Field(default=None, ge=0)
    material_cost: Optional[float] = Field(default=None, ge=0)
    labor_cost: Optional[float] = Field(default=None, ge=0)
    repair_or_replace: Optional[str] = None
    interior_or_exterior: Optional[str] = None
    occupied_status: Optional[str] = None

    # Purchase channel (Phase 3, promotion & provenance loop). Defaults keep
    # historical rows validating unchanged; unanswered intake stays `unknown`.
    purchase_channel: PurchaseChannel = PurchaseChannel.unknown
    purchase_channel_source: PurchaseChannelSource = PurchaseChannelSource.operator_entered

    project_date: Optional[date] = None

    source_type: str
    source_name: str
    credibility_score: Optional[float] = None
    validation_status: str

    @field_validator("purchase_channel", "purchase_channel_source", mode="before")
    @classmethod
    def default_blank_purchase_channel(cls, value: object, info) -> object:
        # None / blank -> field default (unknown / operator_entered); anything
        # else must be a controlled enum value (pydantic enforces membership).
        if value is None or (isinstance(value, str) and not value.strip()):
            return (
                PurchaseChannel.unknown
                if info.field_name == "purchase_channel"
                else PurchaseChannelSource.operator_entered
            )
        return str(value).strip().lower() if isinstance(value, str) else value

    @field_validator("state", mode="before")
    @classmethod
    def validate_canonical_state(cls, value: object) -> str:
        return normalize_state_abbreviation(value)

    @field_validator("zip_code", "vendor_base_zip", mode="before")
    @classmethod
    def validate_optional_canonical_zip(cls, value: object) -> str | None:
        return normalize_optional_zip_code(value)

    @field_validator(
        "scope_unit",
        "job_complexity",
        "finish_level",
        "urgency",
        "repair_or_replace",
        "interior_or_exterior",
        "occupied_status",
        mode="before",
    )
    @classmethod
    def validate_controlled_job_scope(cls, value: object, info) -> str | None:
        return normalize_controlled_value(info.field_name, value)

    @field_validator(
        "service_subcategory", "property_type", "room_or_system", mode="before"
    )
    @classmethod
    def normalize_optional_free_label(cls, value: object) -> str | None:
        """Lowercase/strip optional free-text labels; blank becomes None."""
        if value is None:
            return None
        text = str(value).strip().lower()
        return text or None


# Categories whose line items are recurring service billing (monthly bills,
# route visits) rather than discrete rehab jobs. Their episodes are billing
# events; product surfaces must route them to a recurring-cost summary and
# never show a per-job figure (docs/NEXT_STEPS_PLAN.md item 12). Shared by the
# job-level table builder and the product contract so the two lanes cannot
# drift apart.
RECURRING_SERVICE_CATEGORIES = frozenset(
    {"utilities", "landscaping", "pest_control", "pool_service"}
)

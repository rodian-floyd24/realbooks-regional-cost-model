"""Tests for the additive optional job-scope fields on the canonical schema."""

from __future__ import annotations

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.data.transaction_schema import (
    CanonicalTransaction,
    VALID_FINISH_LEVELS,
    VALID_INTERIOR_OR_EXTERIOR,
    VALID_JOB_COMPLEXITY_LEVELS,
    VALID_OCCUPIED_STATUS,
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
    VALID_URGENCY_LEVELS,
    normalize_controlled_value,
)
from realbooks_cost_model.schema import CANONICAL_COLUMNS, JOB_SCOPE_COLUMNS, REQUIRED_COLUMNS


def _base_kwargs(**overrides):
    base = dict(
        record_id="rec_1",
        item_name_raw="ac repair",
        item_category="hvac_repair",
        state="FL",
        observed_cost=350.0,
        source_type="internal_realbooks",
        source_name="test",
        validation_status="passed",
    )
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Backward compatibility
# ---------------------------------------------------------------------------
def test_old_transaction_rows_without_job_scope_fields_still_pass():
    transaction = CanonicalTransaction(**_base_kwargs())
    assert transaction.service_subcategory is None
    assert transaction.scope_unit is None
    assert transaction.scope_quantity is None
    assert transaction.job_complexity is None
    assert transaction.finish_level is None
    assert transaction.urgency is None


def test_job_scope_columns_are_optional_not_required():
    for column in JOB_SCOPE_COLUMNS:
        assert column in CANONICAL_COLUMNS
        assert column not in REQUIRED_COLUMNS


def test_job_scope_columns_appended_after_original_canonical_columns():
    """Additivity: original column order is preserved; new columns come last."""
    original_tail = CANONICAL_COLUMNS.index("validation_status")
    assert all(CANONICAL_COLUMNS.index(c) > original_tail for c in JOB_SCOPE_COLUMNS)


# ---------------------------------------------------------------------------
# Optional fields accepted
# ---------------------------------------------------------------------------
def test_all_job_scope_fields_accepted_with_valid_values():
    transaction = CanonicalTransaction(**_base_kwargs(
        service_subcategory="hvac_repair",
        scope_unit="hour",
        scope_quantity=3.5,
        job_complexity="medium",
        property_type="single_family",
        finish_level="standard",
        urgency="routine",
        labor_hours=3.5,
        material_cost=120.0,
        labor_cost=230.0,
        room_or_system="hvac_system",
        repair_or_replace="repair",
        interior_or_exterior="interior",
        occupied_status="vacant",
    ))
    assert transaction.scope_unit == "hour"
    assert transaction.scope_quantity == 3.5
    assert transaction.job_complexity == "medium"
    assert transaction.finish_level == "standard"
    assert transaction.urgency == "routine"
    assert transaction.occupied_status == "vacant"


def test_controlled_values_are_case_insensitive_and_blank_is_none():
    transaction = CanonicalTransaction(**_base_kwargs(
        scope_unit=" SQFT ", job_complexity="HIGH", finish_level="Premium",
        urgency="", occupied_status=None,
    ))
    assert transaction.scope_unit == "sqft"
    assert transaction.job_complexity == "high"
    assert transaction.finish_level == "premium"
    assert transaction.urgency is None
    assert transaction.occupied_status is None


# ---------------------------------------------------------------------------
# Validation rules
# ---------------------------------------------------------------------------
def test_negative_scope_quantity_is_rejected():
    with pytest.raises(ValidationError):
        CanonicalTransaction(**_base_kwargs(scope_quantity=-1))


def test_non_numeric_scope_quantity_is_rejected():
    with pytest.raises(ValidationError):
        CanonicalTransaction(**_base_kwargs(scope_quantity="three"))


def test_zero_scope_quantity_is_accepted():
    transaction = CanonicalTransaction(**_base_kwargs(scope_quantity=0))
    assert transaction.scope_quantity == 0


@pytest.mark.parametrize("fieldname, bad_value", [
    ("scope_unit", "bananas"),
    ("job_complexity", "extreme"),
    ("finish_level", "luxury"),
    ("urgency", "whenever"),
    ("repair_or_replace", "renovate"),
    ("interior_or_exterior", "outside-ish"),
    ("occupied_status", "sometimes"),
])
def test_controlled_fields_reject_out_of_vocabulary_values(fieldname, bad_value):
    with pytest.raises(ValidationError):
        CanonicalTransaction(**_base_kwargs(**{fieldname: bad_value}))


@pytest.mark.parametrize("fieldname, vocabulary", [
    ("scope_unit", VALID_SCOPE_UNITS),
    ("job_complexity", VALID_JOB_COMPLEXITY_LEVELS),
    ("finish_level", VALID_FINISH_LEVELS),
    ("urgency", VALID_URGENCY_LEVELS),
    ("repair_or_replace", VALID_REPAIR_OR_REPLACE),
    ("interior_or_exterior", VALID_INTERIOR_OR_EXTERIOR),
    ("occupied_status", VALID_OCCUPIED_STATUS),
])
def test_every_controlled_vocabulary_value_is_accepted(fieldname, vocabulary):
    for value in vocabulary:
        transaction = CanonicalTransaction(**_base_kwargs(**{fieldname: value}))
        assert getattr(transaction, fieldname) == value


def test_expected_controlled_vocabularies():
    assert {"each", "sqft", "linear_ft", "hour", "room", "unit", "job", "day"} <= VALID_SCOPE_UNITS
    assert VALID_JOB_COMPLEXITY_LEVELS == {"low", "medium", "high", "unknown"}
    assert VALID_FINISH_LEVELS == {"basic", "standard", "premium", "unknown"}
    assert VALID_URGENCY_LEVELS == {"routine", "urgent", "emergency", "unknown"}


def test_negative_cost_decomposition_fields_rejected():
    for fieldname in ("labor_hours", "material_cost", "labor_cost"):
        with pytest.raises(ValidationError):
            CanonicalTransaction(**_base_kwargs(**{fieldname: -5}))


def test_normalize_controlled_value_helper_direct():
    assert normalize_controlled_value("scope_unit", None) is None
    assert normalize_controlled_value("scope_unit", "  ") is None
    assert normalize_controlled_value("urgency", "EMERGENCY") == "emergency"
    with pytest.raises(ValueError):
        normalize_controlled_value("finish_level", "deluxe")


# ---------------------------------------------------------------------------
# Guardrails: new optional fields must not affect canonical resolver estimates
# ---------------------------------------------------------------------------
def _geo_reference():
    return pd.DataFrame([
        {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central",
         "county_fips": "12115", "county_name": "Sarasota County",
         "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota",
         "state": "FL", "latitude": 27.30, "longitude": -82.47},
    ])


def _transactions(n=12):
    return pd.DataFrame([
        {"service_category": "painting", "zip_code": "34232", "observed_cost": 120.0 + i}
        for i in range(n)
    ])


def test_job_scope_and_zone_fields_do_not_affect_resolver_estimates():
    from realbooks_cost_model.pricing.geographic_pricing_resolution import (
        resolve_price_for_location,
    )

    plain = _transactions()
    augmented = plain.copy()
    augmented["service_subcategory"] = "painting_labor"
    augmented["scope_unit"] = "room"
    augmented["scope_quantity"] = 2.0
    augmented["job_complexity"] = "medium"
    augmented["finish_level"] = "standard"
    augmented["urgency"] = "routine"
    augmented["candidate_pricing_zone"] = "CANDIDATE_C_01"
    augmented["vendor_base_zip"] = "33101"

    baseline = resolve_price_for_location("painting", "34232", plain, _geo_reference())
    enriched = resolve_price_for_location("painting", "34232", augmented, _geo_reference())

    assert enriched["final_estimate"] == baseline["final_estimate"]
    assert enriched["selected_geo_level"] == baseline["selected_geo_level"]
    assert enriched["support_count"] == baseline["support_count"]
    assert enriched["credibility_weight"] == baseline["credibility_weight"]

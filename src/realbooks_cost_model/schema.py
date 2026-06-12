from __future__ import annotations

from typing import Iterable

from realbooks_cost_model.data.transaction_schema import (  # noqa: F401  (re-exported)
    VALID_FINISH_LEVELS,
    VALID_INTERIOR_OR_EXTERIOR,
    VALID_JOB_COMPLEXITY_LEVELS,
    VALID_OCCUPIED_STATUS,
    VALID_REPAIR_OR_REPLACE,
    VALID_SCOPE_UNITS,
    VALID_URGENCY_LEVELS,
    normalize_controlled_value,
)

# Optional job-scope columns (additive, 2026-06). Never required; appended after
# the original canonical columns so existing positional consumers are unaffected.
# See docs/methodology/job_scope_fields.md.
JOB_SCOPE_COLUMNS = [
    "service_subcategory",
    "scope_unit",
    "scope_quantity",
    "job_complexity",
    "property_type",
    "finish_level",
    "urgency",
    "labor_hours",
    "material_cost",
    "labor_cost",
    "room_or_system",
    "repair_or_replace",
    "interior_or_exterior",
    "occupied_status",
]

CANONICAL_COLUMNS = [
    "record_id",
    "project_id",
    "item_name_raw",
    "item_category",
    "item_subcategory",
    "zip_code",
    "county",
    "state",
    "regional_cost_zone",
    "observed_cost",
    "quantity",
    "unit_type",
    "unit_cost",
    "project_date",
    "source_type",
    "source_name",
    "credibility_score",
    "validation_status",
    *JOB_SCOPE_COLUMNS,
]

REQUIRED_COLUMNS = [
    "item_category",
    "zip_code",
    "state",
    "observed_cost",
    "source_type",
    "source_name",
]

OPTIONAL_COLUMNS = [
    col for col in CANONICAL_COLUMNS if col not in REQUIRED_COLUMNS
]

VALID_SOURCE_TYPES = {
    "internal_realbooks",
    "external_benchmark",
    "manual_benchmark",
    "synthetic_demo",
}

VALID_VALIDATION_STATUSES = {
    "passed",
    "warning",
    "failed",
}

VALID_FALLBACK_LEVELS = {
    "zip",
    "regional_cost_zone",
    "county",
    "state",
    "global",
}


def get_canonical_columns() -> list[str]:
    """Return a copy of the canonical modeling columns in stable order."""
    return list(CANONICAL_COLUMNS)


def assert_required_columns(columns: Iterable[str]) -> None:
    """Raise ValueError if any required canonical modeling columns are missing."""
    observed = set(columns)
    missing = [col for col in REQUIRED_COLUMNS if col not in observed]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

"""Temporal normalization using BLS PPI construction-material indices.

PPI series are admitted strictly as ``temporal_price_adjustment_factor`` — they
normalize historical costs to a reference period. They are never a project-cost
prediction target and never enter the target ``y``. This module is deliberately
small, deterministic, and free of any model-prediction logic so that
normalization stays cleanly separated from estimation.
"""

from __future__ import annotations

import warnings
from math import isfinite
from typing import Any

#: Generic fallback material group when no controlled mapping applies.
GENERIC_MATERIAL_GROUP = "generic_construction_materials"

#: Controlled material groups. ``GENERIC_MATERIAL_GROUP`` is always permitted.
MATERIAL_GROUPS: frozenset[str] = frozenset(
    {
        "lumber_wood_products",
        "gypsum_products",
        "paint_coatings",
        "plumbing_materials",
        "electrical_equipment",
        "concrete_cement",
        GENERIC_MATERIAL_GROUP,
    }
)

# Deterministic keyword -> material group rules. First match wins, evaluated in
# this order. Intentionally simple; do not overfit.
_MATERIAL_KEYWORD_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("lumber", "plywood", "framing", "wood", "stud"), "lumber_wood_products"),
    (("drywall", "gypsum", "sheetrock"), "gypsum_products"),
    (("paint", "coating", "primer", "stain"), "paint_coatings"),
    (("plumbing", "pipe", "fixture", "faucet", "valve"), "plumbing_materials"),
    (("electrical", "wire", "wiring", "breaker", "conduit"), "electrical_equipment"),
    (("concrete", "cement", "mortar", "rebar"), "concrete_cement"),
)


def compute_ppi_adjustment_factor(
    source_index_value: float,
    target_index_value: float,
) -> float:
    """Return ``target / source`` PPI adjustment factor.

    Both index values must be strictly positive. A factor > 1 inflates a past
    cost toward a more expensive reference period; < 1 deflates it.
    """
    source = _require_positive_index(source_index_value, "source_index_value")
    target = _require_positive_index(target_index_value, "target_index_value")
    return target / source


def normalize_cost_to_reference_period(
    amount: float,
    source_index_value: float,
    target_index_value: float,
) -> float:
    """Normalize ``amount`` from its source period to a target reference period.

    Returns ``amount * target / source``. ``amount`` must be non-negative and
    both index values must be strictly positive; zero or negative indices are
    rejected rather than silently accepted.
    """
    amount_value = _require_number(amount, "amount")
    if amount_value < 0:
        raise ValueError("amount cannot be negative.")
    factor = compute_ppi_adjustment_factor(source_index_value, target_index_value)
    return amount_value * factor


def infer_material_group_from_category_or_description(
    category: str | None,
    description: str | None,
) -> str:
    """Map a free-text category/description to a controlled material group.

    Uses simple deterministic keyword rules. When nothing matches, falls back to
    ``GENERIC_MATERIAL_GROUP`` and emits an explicit ``UserWarning`` so the
    generic fallback is never silent.
    """
    haystack = " ".join(
        part.lower() for part in (category, description) if part
    ).strip()
    if haystack:
        for keywords, group in _MATERIAL_KEYWORD_RULES:
            if any(keyword in haystack for keyword in keywords):
                return group
    warnings.warn(
        "No controlled material group matched "
        f"(category={category!r}, description={description!r}); "
        f"falling back to {GENERIC_MATERIAL_GROUP!r}.",
        UserWarning,
        stacklevel=2,
    )
    return GENERIC_MATERIAL_GROUP


def _require_number(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric.") from exc
    if not isfinite(number):
        raise ValueError(f"{field_name} must be finite.")
    return number


def _require_positive_index(value: Any, field_name: str) -> float:
    number = _require_number(value, field_name)
    if number <= 0:
        raise ValueError(f"{field_name} must be a positive index value.")
    return number

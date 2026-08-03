"""Construction-aware taxonomy and provenance-preserving median pricing.

Geography determines which construction subcategories are applicable or
preferred; it is not itself a substitute for the construction system.  Every
median retains its source composition and mapping confidence so benchmark and
synthetic priors cannot be mistaken for observed transaction truth.
"""

from __future__ import annotations

from collections import Counter
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

CONSTRUCTION_TAXONOMY_VERSION = "construction-taxonomy.v1.1"


class JobType(StrEnum):
    """Controlled description of what the job does to the construction system."""

    full_replacement = "full_replacement"
    partial_replacement = "partial_replacement"
    new_installation = "new_installation"
    repair = "repair"
    refinishing = "refinishing"
    maintenance = "maintenance"
    demolition = "demolition"
    cleaning = "cleaning"
    documentation = "documentation"


SOURCE_ROLES = frozenset(
    {
        "observed_transaction",
        "finalized_operational_outcome",
        "external_benchmark_prior",
        "synthetic_prior",
        "static_catalog_prior",
    }
)

_OPERATION_JOB_TYPE = {
    "replacement": JobType.full_replacement,
    "installation": JobType.new_installation,
    "repair": JobType.repair,
    "refinishing": JobType.refinishing,
    "painting": JobType.maintenance,
    "maintenance": JobType.maintenance,
    "demolition": JobType.demolition,
    "cleaning": JobType.cleaning,
    "documentation": JobType.documentation,
}

# Defaults express construction prevalence/applicability, not price effects.
_STATE_DEFAULTS: dict[str, dict[str, tuple[str, ...]]] = {
    "FL": {
        "exterior_wall_finish": ("stucco", "concrete_block", "vinyl_siding"),
        "interior_wall_system": ("drywall",),
        "foundation_system": ("slab_on_grade", "concrete_block"),
        "roof_system": ("asphalt_shingle", "metal", "tile"),
        "hvac_system": ("heat_pump", "split_system", "package_unit"),
        "plumbing_system": ("cpvc_supply", "pex_supply", "pvc_drain", "cast_iron_drain", "mixed"),
    },
    "OH": {
        "exterior_wall_finish": ("vinyl_siding", "brick", "fiber_cement"),
        "interior_wall_system": ("drywall", "plaster"),
        "foundation_system": ("basement", "concrete_block", "poured_concrete"),
        "roof_system": ("asphalt_shingle", "metal"),
        "hvac_system": ("furnace_and_ac", "heat_pump", "split_system"),
        "plumbing_system": ("copper_supply", "pex_supply", "pvc_drain", "cast_iron_drain", "mixed"),
    },
}


class GeographyConstructionRule(BaseModel):
    state: str = Field(pattern=r"^[A-Z]{2}$")
    construction_family: str
    default_subcategory: str
    applicable_subcategories: tuple[str, ...]
    rule_basis: str = "state_construction_prevalence_default"


class MedianPriceSummary(BaseModel):
    scope_id: str
    construction_subcategory: str | None = None
    job_type: str | None = None
    fallback_level: str
    median_unit_cost: float = Field(ge=0)
    p10_unit_cost: float = Field(ge=0)
    p90_unit_cost: float = Field(ge=0)
    observation_count: int = Field(ge=1)
    source_composition: dict[str, int]
    mapping_confidence_mean: float = Field(ge=0, le=1)


def job_type_for(operation: str, work_action: str) -> JobType:
    """Resolve one catalog operation/action to the controlled job vocabulary."""

    if work_action == JobType.partial_replacement:
        return JobType.partial_replacement
    if work_action in JobType._value2member_map_:
        return JobType(work_action)
    try:
        return _OPERATION_JOB_TYPE[operation]
    except KeyError as exc:
        raise ValueError(f"unsupported operation/work_action: {operation}/{work_action}") from exc


def construction_family_for(category: str, scope_name: str) -> str:
    """Return the construction-system dimension relevant to a scope."""

    text = f"{category} {scope_name}".lower()
    if category == "Flooring" or "flooring" in text:
        return "flooring_system"
    if category == "Mechanical" or any(token in text for token in ("hvac", "furnace", " ac ")):
        return "hvac_system"
    if category == "Plumbing" or "plumbing" in text:
        return "plumbing_system"
    if "roof" in text:
        return "roof_system"
    if "siding" in text or "exterior paint" in text:
        return "exterior_wall_finish"
    if "basement" in text or "foundation" in text:
        return "foundation_system"
    if "paint" in text and "exterior" not in text:
        return "interior_wall_system"
    return "scope_material_system"


def construction_subcategory_for(material_class: str, scope_id: str) -> str:
    """Derive the initial explicit subcategory without inventing specificity."""

    material = str(material_class).strip().lower()
    return material if material and material != "unspecified" else f"{scope_id}__unspecified"


def geography_construction_rule(
    *, state: str, construction_family: str, catalog_subcategory: str
) -> GeographyConstructionRule:
    """Resolve a state-informed default and the allowed alternatives."""

    state_code = state.strip().upper()
    options = _STATE_DEFAULTS.get(state_code, {}).get(construction_family)
    if not options and construction_family == "flooring_system":
        options = (
            "luxury_vinyl_plank", "laminate", "carpet", "hardwood",
            "tile", "sheet_vinyl",
        )
    if not options:
        options = (catalog_subcategory,)
    default = catalog_subcategory if catalog_subcategory in options else options[0]
    return GeographyConstructionRule(
        state=state_code,
        construction_family=construction_family,
        default_subcategory=default,
        applicable_subcategories=tuple(dict.fromkeys((*options, catalog_subcategory))),
    )


def build_median_price_table(observations: pd.DataFrame) -> pd.DataFrame:
    """Aggregate normalized usable rows at every estimator fallback level.

    Required columns are ``scope_id``, ``construction_subcategory``,
    ``job_type``, ``normalized_unit_cost``, ``source_role``, and
    ``mapping_confidence``. Rows must already share the scope's unit basis.
    """

    required = {
        "scope_id", "construction_subcategory", "job_type",
        "normalized_unit_cost", "source_role", "mapping_confidence",
    }
    missing = required.difference(observations.columns)
    if missing:
        raise ValueError(f"median observations missing columns: {sorted(missing)}")
    frame = observations.copy()
    if "maximum_specificity" not in frame:
        frame["maximum_specificity"] = "exact_scope_subcategory_job"
    frame["normalized_unit_cost"] = pd.to_numeric(
        frame["normalized_unit_cost"], errors="coerce"
    )
    frame["mapping_confidence"] = pd.to_numeric(
        frame["mapping_confidence"], errors="coerce"
    )
    frame = frame.loc[
        frame["normalized_unit_cost"].gt(0)
        & frame["mapping_confidence"].between(0, 1)
        & frame["source_role"].isin(SOURCE_ROLES)
    ].copy()
    if frame.empty:
        return pd.DataFrame(columns=[*MedianPriceSummary.model_fields])

    levels = (
        ("exact_scope_subcategory_job", ["scope_id", "construction_subcategory", "job_type"]),
        ("scope_subcategory", ["scope_id", "construction_subcategory"]),
        ("scope", ["scope_id"]),
    )
    allowed_specificity = {
        "exact_scope_subcategory_job": {
            "exact_scope_subcategory_job",
        },
        "scope_subcategory": {
            "exact_scope_subcategory_job",
            "scope_subcategory",
        },
        "scope": {
            "exact_scope_subcategory_job",
            "scope_subcategory",
            "scope",
        },
    }
    rows: list[dict[str, Any]] = []
    for level, keys in levels:
        eligible = frame.loc[
            frame["maximum_specificity"].isin(allowed_specificity[level])
        ]
        for key, group in eligible.groupby(keys, dropna=False, sort=True):
            key_values = key if isinstance(key, tuple) else (key,)
            identity = dict(zip(keys, key_values, strict=True))
            costs = group["normalized_unit_cost"].to_numpy(dtype=float)
            rows.append(
                {
                    "scope_id": str(identity["scope_id"]),
                    "construction_subcategory": identity.get("construction_subcategory"),
                    "job_type": identity.get("job_type"),
                    "fallback_level": level,
                    "median_unit_cost": float(np.median(costs)),
                    "p10_unit_cost": float(np.quantile(costs, 0.10)),
                    "p90_unit_cost": float(np.quantile(costs, 0.90)),
                    "observation_count": int(len(group)),
                    "source_composition": dict(Counter(group["source_role"].astype(str))),
                    "mapping_confidence_mean": float(group["mapping_confidence"].mean()),
                }
            )
    return pd.DataFrame(rows)


def select_median_price(
    table: pd.DataFrame, *, scope_id: str, construction_subcategory: str, job_type: str
) -> MedianPriceSummary | None:
    """Select exact, then scope/subcategory, then scope median."""

    if table is None or table.empty:
        return None
    candidates = (
        ("exact_scope_subcategory_job", construction_subcategory, job_type),
        ("scope_subcategory", construction_subcategory, None),
        ("scope", None, None),
    )
    for level, subcategory, selected_job in candidates:
        mask = table["scope_id"].astype(str).eq(scope_id) & table[
            "fallback_level"
        ].astype(str).eq(level)
        if subcategory is not None:
            mask &= table["construction_subcategory"].astype(str).eq(subcategory)
        if selected_job is not None:
            mask &= table["job_type"].astype(str).eq(selected_job)
        matched = table.loc[mask]
        if not matched.empty:
            payload = matched.iloc[0].to_dict()
            for optional in ("construction_subcategory", "job_type"):
                if pd.isna(payload.get(optional)):
                    payload[optional] = None
            composition = payload.get("source_composition", {})
            if isinstance(composition, str):
                import json
                composition = json.loads(composition)
            payload["source_composition"] = composition
            return MedianPriceSummary.model_validate(payload)
    return None

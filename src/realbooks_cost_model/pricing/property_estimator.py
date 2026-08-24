"""Property-level, multi-scope rehabilitation planning contracts.

This module composes scope-catalog allowances.  It does not modify catalog
medians, train a model, or alter the frozen positive-billing pilot.  Property
square footage is used only for the final cost-per-square-foot diagnostic.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sqlite3
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Mapping

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.pricing.construction_taxonomy import (
    CONSTRUCTION_TAXONOMY_VERSION,
    MedianPriceSummary,
    construction_family_for,
    construction_subcategory_for,
    geography_construction_rule,
    job_type_for,
    select_median_price,
)
from realbooks_cost_model.pricing.scope_catalog import ScopeCatalog
from realbooks_cost_model.governance.median_artifact import VerifiedMedianArtifact
from realbooks_cost_model.pricing.regional_adjustment import (
    FLORIDA_PRICING_ZONES,
    GEOGRAPHIC_PRECEDENCE_VERSION,
    GeographicAdjustment,
    resolve_geographic_adjustment,
)
from realbooks_cost_model.pricing.market_benchmarks import (
    MARKET_BENCHMARK_VERSION,
    MARKET_COMPARISON_POLICY_VERSION,
    MarketBenchmarkCatalog,
    MarketBenchmarkComparison,
    MarketReferenceSummary,
    compare_with_market_benchmark,
    load_market_benchmarks,
    load_national_relative_state_indices,
    summarize_market_references,
)


PROPERTY_ESTIMATE_SCHEMA_VERSION = "property-estimate.v4"
PROPERTY_CALCULATION_VERSION = "scope-basket-calculation.v2"
CONTINGENCY_POLICY_VERSION = "transparent-contingency.v1"
PROPERTY_PRICING_POLICY_VERSION = "investor-prior-finish-and-market-guardrail.v1"
FINISH_ADJUSTMENT_POLICY_VERSION = "material-share-finish-adjustment.v1"
CATALOG_FALLBACK_MEDIAN_VERSION = "catalog-fallback.no-median-artifact"
MEDIAN_ARTIFACT_VERSION = CATALOG_FALLBACK_MEDIAN_VERSION
PROPERTY_APPLICATION_VERSION = "realbooks-property-estimator.v1.3"
PROPERTY_PRODUCT_CONTRACT_VERSION = "property-product-contract.v4"
PERSISTENCE_SCHEMA_VERSION = 3
DEFAULT_PROPERTY_STORE = Path("outputs/property_estimates/property_estimates.sqlite")

_OVERRIDE_EVENT_COLUMNS = (
    "override_event_id",
    "property_estimate_id",
    "line_id",
    "scope_id",
    "state_code",
    "county_fips",
    "pricing_zone_id",
    "original_amount",
    "override_amount",
    "delta_amount",
    "reason",
    "recorded_at",
    "provenance",
    "amount_basis",
)
_OVERRIDE_EVENT_AMOUNT_BASIS = "line_pre_contingency"

FINISH_PRICE_FACTORS: dict[str, float] = {
    "economy": 0.85,
    "standard": 1.00,
    "premium": 1.25,
}
FINISH_LEVEL_ALIASES = {"basic": "economy"}


class EstimateMode(StrEnum):
    quick = "quick"
    detailed = "detailed"


class InspectionCompleteness(StrEnum):
    complete = "complete"
    partial = "partial"
    not_inspected = "not_inspected"
    unknown = "unknown"


class EvidenceRole(StrEnum):
    observed = "observed"
    benchmark_supported = "benchmark_supported"
    synthetic_prior_supported = "synthetic_prior_supported"
    catalog_only = "catalog_only"
    mixed = "mixed"


def _normalize_finish_level(value: object) -> str:
    normalized = str(value).strip().lower()
    normalized = FINISH_LEVEL_ALIASES.get(normalized, normalized)
    if normalized not in FINISH_PRICE_FACTORS:
        raise ValueError(
            f"finish_level must be one of {sorted(FINISH_PRICE_FACTORS)}"
        )
    return normalized


def _legacy_geographic_adjustment() -> GeographicAdjustment:
    """Allow pre-geography snapshots to reopen without pretending they were resolved."""

    return GeographicAdjustment(
        selected_geography="legacy_unrecorded",
        geography_level="legacy_snapshot",
        multiplier=1.0,
        source="legacy_property_snapshot",
        source_year="unknown",
        inflation_adjustment_method="unknown; identity retained for immutable snapshot",
        fallback_reason="Snapshot predates geographic provenance capture.",
        effective_date=date(1970, 1, 1),
        version="legacy-geography.unrecorded",
        validation_status="legacy_unknown",
        warning="Geographic provenance was not recorded in this legacy snapshot.",
    )


class PhotoReference(BaseModel):
    """Safe photo metadata. Paths and image contents are deliberately excluded."""

    photo_id: str = Field(default_factory=lambda: f"photo_{uuid.uuid4().hex[:16]}")
    room_or_system: str | None = Field(default=None, max_length=128)
    scope_line_id: str | None = Field(default=None, max_length=64)
    caption: str | None = Field(default=None, max_length=500)
    captured_at: datetime | None = None
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ManualOverride(BaseModel):
    override_event_id: str = Field(
        default_factory=lambda: f"mo_{uuid.uuid4().hex[:20]}"
    )
    original_resolved_amount: float = Field(ge=0, allow_inf_nan=False)
    override_amount: float = Field(ge=0, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=1000)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    provenance: str = "manual_override"


class LineEvidence(BaseModel):
    hierarchy_level: str
    observation_count: int = Field(ge=0)
    unique_property_count: int | None = Field(default=None, ge=0)
    median_unit_cost: float = Field(ge=0, allow_inf_nan=False)
    p10_unit_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    p90_unit_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    mapping_confidence: float = Field(ge=0, le=1)
    source_composition: dict[str, int] = Field(default_factory=dict)
    evidence_role: EvidenceRole
    retrieval_as_of: str | None = None
    catalog_version: str
    median_artifact_version: str = MEDIAN_ARTIFACT_VERSION


class ScopeLineInput(BaseModel):
    """Editable user input for one basket row."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    line_id: str = Field(default_factory=lambda: f"line_{uuid.uuid4().hex[:16]}")
    scope_id: str
    construction_subcategory: str | None = None
    construction_confirmed: bool = False
    job_type: str | None = None
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    labor_material_composition: str = "unknown"
    construction_factor: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    applicable_region_factor: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    region_factor_provenance: str = "no_approved_region_adjustment"
    contingency_rate_override: float | None = Field(default=None, ge=0, le=1)
    manual_override_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    manual_override_reason: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_override(self) -> "ScopeLineInput":
        if self.manual_override_amount is not None and not self.manual_override_reason:
            raise ValueError("manual override reason is required with an override")
        if (
            not math.isclose(self.applicable_region_factor, 1.0)
            and not self.region_factor_provenance.startswith("approved_broad_region:")
        ):
            raise ValueError(
                "non-1 region factors require approved_broad_region provenance"
            )
        return self


class ScopeEstimateLine(BaseModel):
    line_id: str
    category: str
    scope_id: str
    scope_name: str
    construction_family: str
    construction_subcategory: str | None = None
    construction_confirmed: bool
    job_type: str | None = None
    quantity: float
    # Snapshots created before property-estimate.v4 did not retain the catalog
    # basis.  Keep that absence explicit instead of inventing a 1.0 basis when
    # reopening historical estimates.
    basis_quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: str
    labor_material_composition: str
    selected_hierarchy_level: str
    normalized_median_unit_cost: float
    construction_factor: float
    finish_level: str = "standard"
    finish_factor: float = 1.0
    finish_factor_provenance: str = "legacy_unrecorded"
    finish_adjusted_scope_allowance: float | None = None
    applicable_region_factor: float
    region_factor_provenance: str
    legacy_line_region_factor_ignored: float | None = None
    resolved_median_allowance: float
    base_scope_allowance: float
    low_allowance: float | None = None
    high_allowance: float | None = None
    contingency_rate: float
    contingency_amount: float
    evidence: LineEvidence
    manual_override: ManualOverride | None = None
    manual_override_amount: float | None = None
    effective_scope_allowance: float
    market_benchmark: MarketBenchmarkComparison | None = None
    notes: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ContingencyPolicy(BaseModel):
    policy_version: str = CONTINGENCY_POLICY_VERSION
    suggested_rate: float = Field(ge=0, le=1)
    suggested_reason: str
    selected_rate: float = Field(ge=0, le=1)
    user_replaced_suggestion: bool = False
    inspection_completeness: InspectionCompleteness = InspectionCompleteness.unknown
    structural_work: bool = False


class CategorySubtotal(BaseModel):
    category: str
    before_contingency: float
    contingency: float
    final: float


class PropertyEstimate(BaseModel):
    property_estimate_id: str = Field(
        default_factory=lambda: f"pe_{uuid.uuid4().hex[:20]}"
    )
    name: str = "Untitled property estimate"
    property_id: str | None = None
    project_id: str | None = None
    property_zip: str = Field(default="", max_length=10)
    state: str = Field(default="FL", pattern=r"^[A-Z]{2}$")
    property_square_feet: float | None = Field(default=None, gt=0)
    property_year_built: int | None = Field(default=None, ge=1600, le=2200)
    finish_level: str = "standard"
    estimate_mode: EstimateMode = EstimateMode.detailed
    contingency_policy: ContingencyPolicy
    scope_lines: list[ScopeEstimateLine]
    photos: list[PhotoReference] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    schema_version: str = PROPERTY_ESTIMATE_SCHEMA_VERSION
    calculation_version: str = PROPERTY_CALCULATION_VERSION
    taxonomy_version: str = CONSTRUCTION_TAXONOMY_VERSION
    median_artifact_version: str = MEDIAN_ARTIFACT_VERSION
    application_version: str = PROPERTY_APPLICATION_VERSION
    product_contract_version: str = PROPERTY_PRODUCT_CONTRACT_VERSION
    pricing_policy_version: str = "legacy-pricing-policy.unrecorded"
    finish_adjustment_policy_version: str = "legacy-finish-policy.unrecorded"
    geographic_policy_version: str = "legacy-geography-policy.unrecorded"
    market_benchmark_version: str = "legacy-market-benchmark.unrecorded"
    catalog_version: str
    geographic_adjustment: GeographicAdjustment = Field(
        default_factory=_legacy_geographic_adjustment
    )
    market_reference_summary: MarketReferenceSummary | None = None
    total_before_contingency: float
    contingency_dollars: float
    final_planning_allowance: float
    planning_low: float | None = None
    planning_high: float | None = None
    range_complete: bool
    range_missing_line_ids: list[str] = Field(default_factory=list)
    category_subtotals: list[CategorySubtotal]
    largest_three_categories: list[CategorySubtotal]
    scope_count: int
    cost_per_property_square_foot: float | None = None
    important_warnings: list[str] = Field(default_factory=list)

    @field_validator("geographic_adjustment", mode="before")
    @classmethod
    def restore_legacy_florida_zone_id(cls, value: object) -> object:
        """Backfill stable identity when reopening a pre-ID Florida snapshot."""

        if not isinstance(value, dict):
            return value
        if (
            value.get("geography_level") == "florida_county_zone"
            and not value.get("pricing_zone_id")
        ):
            selected = str(value.get("selected_geography") or "")
            zone_id = next(
                (
                    candidate
                    for candidate, display_name in FLORIDA_PRICING_ZONES.items()
                    if display_name == selected
                ),
                None,
            )
            if zone_id is not None:
                return {**value, "pricing_zone_id": zone_id}
        return value

    @field_validator("property_zip", mode="before")
    @classmethod
    def preserve_zip(cls, value: object) -> str:
        return "" if value is None else str(value).strip()

    @field_validator("finish_level", mode="before")
    @classmethod
    def validate_finish_level(cls, value: object) -> str:
        return _normalize_finish_level(value)


class PropertyEstimateInput(BaseModel):
    property_estimate_id: str | None = None
    name: str = "Untitled property estimate"
    property_id: str | None = None
    project_id: str | None = None
    property_zip: str = ""
    state: str = Field(default="FL", pattern=r"^[A-Z]{2}$")
    property_square_feet: float | None = Field(default=None, gt=0)
    property_year_built: int | None = Field(default=None, ge=1600, le=2200)
    finish_level: str = "standard"
    estimate_mode: EstimateMode = EstimateMode.detailed
    inspection_completeness: InspectionCompleteness = InspectionCompleteness.unknown
    structural_work: bool = False
    selected_contingency_rate: float | None = Field(default=None, ge=0, le=1)
    scope_lines: list[ScopeLineInput]
    photos: list[PhotoReference] = Field(default_factory=list)

    @field_validator("property_zip", mode="before")
    @classmethod
    def preserve_zip(cls, value: object) -> str:
        return "" if value is None else str(value).strip()

    @field_validator("finish_level", mode="before")
    @classmethod
    def validate_finish_level(cls, value: object) -> str:
        return _normalize_finish_level(value)


def suggest_contingency(
    *,
    year_built: int | None,
    scope_inputs: Iterable[ScopeLineInput],
    inspection_completeness: InspectionCompleteness,
    structural_work: bool,
    as_of_year: int | None = None,
) -> tuple[float, str]:
    """Return a deterministic planning suggestion, never a learned prediction."""

    current_year = as_of_year or datetime.now(timezone.utc).year
    inputs = list(scope_inputs)
    major = structural_work or any(
        token in line.scope_id
        for line in inputs
        for token in ("foundation", "roof", "hvac", "furnace", "panel", "plumbing__stack")
    )
    old = year_built is not None and current_year - year_built >= 50
    incomplete = inspection_completeness in {
        InspectionCompleteness.partial,
        InspectionCompleteness.not_inspected,
        InspectionCompleteness.unknown,
    }
    if old or major or incomplete:
        reasons = []
        if old:
            reasons.append("property is at least 50 years old")
        if major:
            reasons.append("major-system or structural scope is present")
        if incomplete:
            reasons.append("inspection completeness leaves uncertainty")
        return 0.20, "; ".join(reasons)
    cosmetic = all(
        any(token in line.scope_id for token in ("paint", "flooring", "cleaning", "pictures"))
        for line in inputs
    )
    if cosmetic:
        return 0.10, "scope is limited to well-defined cosmetic work"
    return 0.15, "scope is a mixed renovation without elevated uncertainty flags"


def _evidence_role(composition: dict[str, int]) -> EvidenceRole:
    roles = {key for key, count in composition.items() if count > 0}
    observed = bool(roles & {"observed_transaction", "finalized_operational_outcome"})
    benchmark = "external_benchmark_prior" in roles
    synthetic = "synthetic_prior" in roles
    catalog = "static_catalog_prior" in roles
    if observed and not (benchmark or synthetic or catalog):
        return EvidenceRole.observed
    if benchmark and not (observed or synthetic or catalog):
        return EvidenceRole.benchmark_supported
    if synthetic and not (observed or benchmark or catalog):
        return EvidenceRole.synthetic_prior_supported
    if catalog and len(roles) == 1:
        return EvidenceRole.catalog_only
    return EvidenceRole.mixed


def _select_starting_summary(
    table: pd.DataFrame | None,
    *,
    scope_id: str,
    construction_subcategory: str | None,
    construction_confirmed: bool,
    job_type: str | None,
) -> MedianPriceSummary | None:
    if table is None or table.empty:
        return None
    # An unconfirmed geographic suggestion cannot enter an exact construction node.
    requested_subcategory = construction_subcategory if construction_confirmed else "__unconfirmed__"
    requested_job = job_type or "__unknown_job__"
    return select_median_price(
        table,
        scope_id=scope_id,
        construction_subcategory=requested_subcategory,
        job_type=requested_job,
    )


def finish_adjustment_for_entry(
    *,
    finish_level: str,
    metadata: dict[str, Any],
) -> tuple[float, str]:
    """Apply finish only to the governed material-share engineering prior.

    The standard tier is an exact identity.  Labor is deliberately unchanged;
    these factors are provisional until matched bids and final outcomes exist.
    """

    normalized = _normalize_finish_level(finish_level)
    labor_share = float(metadata.get("labor_share_prior", 0.5))
    material_share = float(metadata.get("material_share_prior", 0.5))
    if (
        labor_share < 0
        or material_share < 0
        or not math.isclose(labor_share + material_share, 1.0, abs_tol=1e-6)
    ):
        raise ValueError("catalog labor/material engineering shares must sum to 1.0")
    factor = (
        1.0
        if normalized == "standard"
        else labor_share + material_share * FINISH_PRICE_FACTORS[normalized]
    )
    provenance = (
        f"{FINISH_ADJUSTMENT_POLICY_VERSION};finish={normalized};"
        f"labor_share={labor_share:.6g};material_share={material_share:.6g};"
        "catalog_engineering_assumption"
    )
    return factor, provenance


OVERLAP_RULES: tuple[tuple[str, str, frozenset[str]], ...] = (
    (
        "kitchen_full_replacement",
        "kitchen__full_replacement",
        frozenset(
            {
                "kitchen__paint_cabinets",
                "kitchen__appliance_package",
                "kitchen__countertops_laminate",
                "kitchen__countertops_granite",
                "kitchen__countertops_sprayed",
            }
        ),
    ),
    (
        "bathroom_full_replacement",
        "bathroom__full_replacement",
        frozenset(
            {
                "bathroom__vanity_toilet_mirror_light",
                "bathroom__spray_tub",
                "bathroom__flooring",
            }
        ),
    ),
    (
        "combined_hvac_replacement",
        "mechanical__furnace_and_ac",
        frozenset({"mechanical__furnace", "mechanical__ac_and_ac_coil"}),
    ),
    (
        "panel_service_bundle",
        "electrical__panel_service_cable_and_mast",
        frozenset({"electrical__panel", "electrical__panel_service_cable"}),
    ),
)


def scope_overlap_warnings(lines: Iterable[ScopeLineInput]) -> list[str]:
    """Return deterministic bundle/component warnings without guessing inclusions."""

    rows = list(lines)
    selected = {line.scope_id for line in rows}
    warnings: list[str] = []
    counts: dict[str, int] = defaultdict(int)
    for line in rows:
        counts[line.scope_id] += 1
    for scope_id, count in sorted(counts.items()):
        if count > 1:
            warnings.append(
                f"Repeated scope ({count} rows): {scope_id}. Confirm the rows "
                "represent distinct rooms or work areas rather than a duplicate."
            )
    for rule_name, bundle, components in OVERLAP_RULES:
        overlaps = sorted(selected.intersection(components))
        if bundle in selected and overlaps:
            warnings.append(
                f"Possible double count ({rule_name}): {bundle} overlaps with "
                f"{', '.join(overlaps)}. Confirm bundle inclusions before use."
            )
    if "exterior__roof_tear_off" in selected and "exterior__roof_overlay" in selected:
        warnings.append(
            "Possible double count (roof method): tear-off and overlay are both selected; "
            "confirm that they represent separate roof areas."
        )
    return warnings


def resolve_scope_line(
    line: ScopeLineInput,
    *,
    catalog: ScopeCatalog,
    median_price_table: VerifiedMedianArtifact | None,
    project_contingency_rate: float,
    state: str,
    finish_level: str = "standard",
    geographic_multiplier: float = 1.0,
    geographic_provenance: str | None = None,
    market_benchmarks: MarketBenchmarkCatalog | None = None,
    market_state_indices: Mapping[str, float] | None = None,
    recorded_at: datetime | None = None,
) -> ScopeEstimateLine:
    """Resolve one editable line through the accepted hierarchy."""

    entry = catalog.get(line.scope_id)
    if line.unit != entry.unit:
        raise ValueError(f"scope {line.scope_id} requires unit={entry.unit!r}")
    family = construction_family_for(entry.category, entry.scope_name)
    catalog_subcategory = construction_subcategory_for(entry.material_class, entry.scope_id)
    rule = geography_construction_rule(
        state=state,
        construction_family=family,
        catalog_subcategory=catalog_subcategory,
    )
    selected_construction = line.construction_subcategory
    if line.construction_confirmed:
        if not selected_construction:
            raise ValueError("confirmed construction requires a subcategory")
        if selected_construction not in rule.applicable_subcategories:
            raise ValueError(
                f"construction {selected_construction!r} is not applicable to {family} in {state}"
            )
    median_frame = median_price_table.frame if median_price_table is not None else None
    summary = _select_starting_summary(
        median_frame,
        scope_id=line.scope_id,
        construction_subcategory=selected_construction,
        construction_confirmed=line.construction_confirmed,
        job_type=line.job_type,
    )
    if summary is None:
        hierarchy = "static_catalog_prior"
        median = entry.static_unit_cost
        p10 = entry.static_low_cost
        p90 = entry.static_high_cost
        count = 1
        confidence = 1.0
        composition = {"static_catalog_prior": 1}
    else:
        hierarchy = summary.fallback_level
        median = summary.median_unit_cost
        p10 = summary.p10_unit_cost
        p90 = summary.p90_unit_cost
        count = summary.observation_count
        confidence = summary.mapping_confidence_mean
        composition = summary.source_composition
    quantity_scale = line.quantity / entry.basis_quantity
    base = median * quantity_scale * line.construction_factor
    finish_factor, finish_provenance = finish_adjustment_for_entry(
        finish_level=finish_level,
        metadata=entry.metadata,
    )
    finish_adjusted = base * finish_factor
    # The property-level resolver is the sole geographic authority.  The old
    # per-line region input remains readable for snapshot compatibility but is
    # never compounded with the governed precedence result.
    applied_region_factor = geographic_multiplier
    resolved = finish_adjusted * applied_region_factor
    range_factor = line.construction_factor * finish_factor * applied_region_factor
    low = p10 * quantity_scale * range_factor if p10 is not None else None
    high = p90 * quantity_scale * range_factor if p90 is not None else None
    market_comparison = compare_with_market_benchmark(
        benchmark=(market_benchmarks.get(line.scope_id) if market_benchmarks else None),
        quantity=line.quantity,
        unit=line.unit,
        estimate_amount=resolved,
        state=state,
        state_indices=market_state_indices or {},
    )
    override = None
    effective = resolved
    if line.manual_override_amount is not None:
        override = ManualOverride(
            original_resolved_amount=resolved,
            override_amount=line.manual_override_amount,
            reason=line.manual_override_reason or "",
            recorded_at=recorded_at or datetime.now(timezone.utc),
        )
        effective = line.manual_override_amount
        if resolved > 0:
            ratio = effective / resolved
            low = low * ratio if low is not None else None
            high = high * ratio if high is not None else None
    contingency_rate = (
        line.contingency_rate_override
        if line.contingency_rate_override is not None
        else project_contingency_rate
    )
    warnings: list[str] = []
    if not line.construction_confirmed and selected_construction:
        warnings.append("Construction is a geographic suggestion and remains unconfirmed; broader fallback used.")
    if low is None or high is None:
        warnings.append("No complete low/high source range is available for this row.")
    if not math.isclose(line.applicable_region_factor, 1.0):
        warnings.append(
            "Legacy line-level region factor was ignored; deterministic property "
            "geographic precedence supplies the only geographic multiplier."
        )
    if not math.isclose(finish_factor, 1.0):
        warnings.append(
            "Non-standard finish adjustment uses provisional catalog material-share "
            "engineering assumptions; validate against a written bid."
        )
    if market_comparison is not None and market_comparison.position != "within_market_range":
        warnings.append(
            "Calculated allowance is outside the comparable public market guardrail; "
            "review scope inclusions and obtain a local bid."
        )
    return ScopeEstimateLine(
        line_id=line.line_id,
        category=entry.category,
        scope_id=entry.scope_id,
        scope_name=entry.scope_name,
        construction_family=family,
        construction_subcategory=selected_construction,
        construction_confirmed=line.construction_confirmed,
        job_type=line.job_type,
        quantity=line.quantity,
        basis_quantity=entry.basis_quantity,
        unit=line.unit,
        labor_material_composition=line.labor_material_composition,
        selected_hierarchy_level=hierarchy,
        normalized_median_unit_cost=median,
        construction_factor=line.construction_factor,
        finish_level=_normalize_finish_level(finish_level),
        finish_factor=finish_factor,
        finish_factor_provenance=finish_provenance,
        finish_adjusted_scope_allowance=finish_adjusted,
        applicable_region_factor=applied_region_factor,
        region_factor_provenance=geographic_provenance or "geographic_default",
        legacy_line_region_factor_ignored=(
            line.applicable_region_factor
            if not math.isclose(line.applicable_region_factor, 1.0)
            else None
        ),
        resolved_median_allowance=resolved,
        base_scope_allowance=base,
        low_allowance=low,
        high_allowance=high,
        contingency_rate=contingency_rate,
        contingency_amount=effective * contingency_rate,
        evidence=LineEvidence(
            hierarchy_level=hierarchy,
            observation_count=count,
            median_unit_cost=median,
            p10_unit_cost=p10,
            p90_unit_cost=p90,
            mapping_confidence=confidence,
            source_composition=composition,
            evidence_role=_evidence_role(composition),
            retrieval_as_of=datetime.now(timezone.utc).date().isoformat(),
            catalog_version=catalog.version,
            median_artifact_version=(
                CATALOG_FALLBACK_MEDIAN_VERSION
                if median_price_table is None
                else median_price_table.artifact_version
            ),
        ),
        manual_override=override,
        manual_override_amount=line.manual_override_amount,
        effective_scope_allowance=effective,
        market_benchmark=market_comparison,
        notes=line.notes,
        warnings=warnings,
    )


def calculate_property_estimate(
    request: PropertyEstimateInput,
    *,
    catalog: ScopeCatalog,
    median_price_table: VerifiedMedianArtifact | None = None,
    market_benchmarks: MarketBenchmarkCatalog | None = None,
    now: datetime | None = None,
) -> PropertyEstimate:
    """Calculate one property basket; all authoritative totals live here."""

    if median_price_table is not None and not isinstance(median_price_table, VerifiedMedianArtifact):
        raise ValueError("median pricing requires a SHA-verified artifact wrapper")

    timestamp = now or datetime.now(timezone.utc)
    suggested, reason = suggest_contingency(
        year_built=request.property_year_built,
        scope_inputs=request.scope_lines,
        inspection_completeness=request.inspection_completeness,
        structural_work=request.structural_work,
        as_of_year=timestamp.year,
    )
    selected = request.selected_contingency_rate
    selected_rate = suggested if selected is None else selected
    market_load_warning: str | None = None
    if market_benchmarks is None:
        try:
            market_benchmarks = load_market_benchmarks()
        except (FileNotFoundError, ValueError) as exc:
            market_benchmarks = None
            market_load_warning = (
                "Public market guardrail was unavailable; no benchmark range was "
                f"used ({exc})."
            )
    try:
        market_state_indices = load_national_relative_state_indices()
    except (FileNotFoundError, ValueError):
        market_state_indices = {}
    geographic_adjustment = resolve_geographic_adjustment(
        zip_code=request.property_zip,
        state=request.state,
    )
    geographic_provenance = (
        f"{geographic_adjustment.geography_level}:{geographic_adjustment.selected_geography}:"
        f"{geographic_adjustment.version}"
    )
    lines = [
        resolve_scope_line(
            line,
            catalog=catalog,
            median_price_table=median_price_table,
            project_contingency_rate=selected_rate,
            state=request.state,
            finish_level=request.finish_level,
            geographic_multiplier=geographic_adjustment.multiplier,
            geographic_provenance=geographic_provenance,
            market_benchmarks=market_benchmarks,
            market_state_indices=market_state_indices,
            recorded_at=timestamp,
        )
        for line in request.scope_lines
    ]
    market_summary = summarize_market_references(
        [line.market_benchmark for line in lines],
        scope_ids=[line.scope_id for line in lines],
    )
    category_values: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for line in lines:
        category_values[line.category][0] += line.effective_scope_allowance
        category_values[line.category][1] += line.contingency_amount
    categories = [
        CategorySubtotal(
            category=category,
            before_contingency=values[0],
            contingency=values[1],
            final=values[0] + values[1],
        )
        for category, values in sorted(category_values.items())
    ]
    before = sum(line.effective_scope_allowance for line in lines)
    contingency = sum(line.contingency_amount for line in lines)
    final = before + contingency
    missing = [
        line.line_id
        for line in lines
        if line.low_allowance is None or line.high_allowance is None
    ]
    complete = not missing
    low = (
        sum((line.low_allowance or 0) * (1 + line.contingency_rate) for line in lines)
        if complete and lines
        else None
    )
    high = (
        sum((line.high_allowance or 0) * (1 + line.contingency_rate) for line in lines)
        if complete and lines
        else None
    )
    warnings = [warning for line in lines for warning in line.warnings]
    warnings[0:0] = scope_overlap_warnings(request.scope_lines)
    if market_load_warning:
        warnings.insert(0, market_load_warning)
    elif market_summary.below_market_line_count:
        warnings.insert(
            0,
            f"{market_summary.below_market_line_count} comparable scope row(s) fall "
            "below public market guardrails; this may reflect investor-delivery "
            "pricing or missing inclusions and requires review.",
        )
    if market_summary.covered_line_count and not market_summary.complete:
        warnings.insert(
            0,
            "Public market reference coverage is partial; its aggregated range "
            "applies only to covered rows and is not a whole-property range.",
        )
    if geographic_adjustment.warning:
        warnings.insert(0, geographic_adjustment.warning)
    if missing:
        warnings.insert(
            0,
            f"Aggregated planning range is incomplete; {len(missing)} row(s) lack low/high evidence.",
        )
    estimate_id = request.property_estimate_id or f"pe_{uuid.uuid4().hex[:20]}"
    median_version = (
        CATALOG_FALLBACK_MEDIAN_VERSION
        if median_price_table is None
        else median_price_table.artifact_version
    )
    return PropertyEstimate(
        property_estimate_id=estimate_id,
        name=request.name,
        property_id=request.property_id,
        project_id=request.project_id,
        property_zip=request.property_zip,
        state=request.state,
        property_square_feet=request.property_square_feet,
        property_year_built=request.property_year_built,
        finish_level=request.finish_level,
        estimate_mode=request.estimate_mode,
        contingency_policy=ContingencyPolicy(
            suggested_rate=suggested,
            suggested_reason=reason,
            selected_rate=selected_rate,
            user_replaced_suggestion=selected is not None and not math.isclose(selected, suggested),
            inspection_completeness=request.inspection_completeness,
            structural_work=request.structural_work,
        ),
        scope_lines=lines,
        photos=request.photos,
        created_at=timestamp,
        updated_at=timestamp,
        pricing_policy_version=PROPERTY_PRICING_POLICY_VERSION,
        finish_adjustment_policy_version=FINISH_ADJUSTMENT_POLICY_VERSION,
        geographic_policy_version=GEOGRAPHIC_PRECEDENCE_VERSION,
        market_benchmark_version=MARKET_BENCHMARK_VERSION,
        catalog_version=catalog.version,
        geographic_adjustment=geographic_adjustment,
        market_reference_summary=market_summary,
        median_artifact_version=median_version,
        total_before_contingency=before,
        contingency_dollars=contingency,
        final_planning_allowance=final,
        planning_low=low,
        planning_high=high,
        range_complete=complete,
        range_missing_line_ids=missing,
        category_subtotals=categories,
        largest_three_categories=sorted(
            categories, key=lambda item: item.final, reverse=True
        )[:3],
        scope_count=len(lines),
        cost_per_property_square_foot=(
            final / request.property_square_feet
            if request.property_square_feet is not None
            else None
        ),
        important_warnings=list(dict.fromkeys(warnings)),
    )


def add_scope(lines: list[ScopeLineInput], line: ScopeLineInput) -> list[ScopeLineInput]:
    return [*lines, line]


def duplicate_scope(lines: list[ScopeLineInput], line_id: str) -> list[ScopeLineInput]:
    result = list(lines)
    index = next(i for i, line in enumerate(result) if line.line_id == line_id)
    duplicate = result[index].model_copy(
        update={"line_id": f"line_{uuid.uuid4().hex[:16]}"}, deep=True
    )
    result.insert(index + 1, duplicate)
    return result


def edit_scope(
    lines: list[ScopeLineInput], line_id: str, **updates: Any
) -> list[ScopeLineInput]:
    return [
        ScopeLineInput.model_validate({**line.model_dump(), **updates})
        if line.line_id == line_id
        else line
        for line in lines
    ]


def remove_scope(lines: list[ScopeLineInput], line_id: str) -> list[ScopeLineInput]:
    return [line for line in lines if line.line_id != line_id]


def reorder_scope(
    lines: list[ScopeLineInput], line_id: str, new_index: int
) -> list[ScopeLineInput]:
    result = list(lines)
    old_index = next(i for i, line in enumerate(result) if line.line_id == line_id)
    line = result.pop(old_index)
    result.insert(max(0, min(new_index, len(result))), line)
    return result


class QuickEstimateAnswers(BaseModel):
    kitchen_action: str = "none"
    bathrooms_to_remodel: int = Field(default=0, ge=0, le=20)
    bathroom_action: str = "fixtures_only"
    flooring_type: str | None = None
    flooring_quantity: float = Field(default=0, ge=0)
    paint_quantity: float = Field(default=0, ge=0)
    roof_action: str = "none"
    roof_quantity: float = Field(default=0, ge=0)
    hvac_action: str = "none"
    plumbing_action: str = "none"
    electrical_action: str = "none"


def build_quick_scope_basket(answers: QuickEstimateAnswers) -> list[ScopeLineInput]:
    """Translate quick answers into visible controlled scopes, never hidden pricing."""

    lines: list[ScopeLineInput] = []
    if answers.kitchen_action == "full_replacement":
        lines.append(ScopeLineInput(scope_id="kitchen__full_replacement", quantity=1, unit="job", job_type="full_replacement"))
    if answers.bathrooms_to_remodel:
        bathroom_scope = {
            "fixtures_only": "bathroom__vanity_toilet_mirror_light",
            "full_replacement": "bathroom__full_replacement",
        }.get(answers.bathroom_action)
        if bathroom_scope is None:
            raise ValueError("bathroom_action must be fixtures_only or full_replacement")
        lines.append(
            ScopeLineInput(
                scope_id=bathroom_scope,
                quantity=answers.bathrooms_to_remodel,
                unit="job",
                job_type=(
                    "full_replacement"
                    if answers.bathroom_action == "full_replacement"
                    else "new_installation"
                ),
            )
        )
    flooring_ids = {
        "lvp": "flooring__luxury_vinyl_plank",
        "laminate": "flooring__laminate",
        "carpet": "flooring__carpet",
        "hardwood_refinish": "flooring__refinish_hardwood",
        "sheet_vinyl": "flooring__sheet_vinyl",
    }
    flooring_subcategories = {
        "lvp": "luxury_vinyl_plank",
        "laminate": "laminate",
        "carpet": "carpet",
        "hardwood_refinish": "hardwood",
        "sheet_vinyl": "sheet_vinyl",
    }
    if answers.flooring_type in flooring_ids and answers.flooring_quantity > 0:
        lines.append(ScopeLineInput(scope_id=flooring_ids[answers.flooring_type], construction_subcategory=flooring_subcategories[answers.flooring_type], construction_confirmed=True, quantity=answers.flooring_quantity, unit="sqft", job_type="refinishing" if answers.flooring_type == "hardwood_refinish" else "new_installation"))
    if answers.paint_quantity > 0:
        lines.append(ScopeLineInput(scope_id="paint__ceilings_walls_doors_trim", quantity=answers.paint_quantity, unit="sqft", job_type="maintenance"))
    if answers.hvac_action == "replace":
        lines.append(ScopeLineInput(scope_id="mechanical__furnace_and_ac", quantity=1, unit="job", job_type="new_installation"))
    if answers.roof_action == "replace" and answers.roof_quantity > 0:
        lines.append(ScopeLineInput(scope_id="exterior__roof_tear_off", quantity=answers.roof_quantity, unit="sqft", job_type="full_replacement"))
    if answers.plumbing_action == "stack_replacement":
        lines.append(ScopeLineInput(scope_id="plumbing__stack_replacement", quantity=1, unit="job", job_type="full_replacement"))
    if answers.electrical_action == "panel":
        lines.append(ScopeLineInput(scope_id="electrical__panel", quantity=1, unit="job", job_type="new_installation"))
    return lines


def _snapshot_geography_identifiers(
    snapshot_json: str,
) -> tuple[str | None, str | None, str | None]:
    """Extract queryable identity columns without rewriting the frozen snapshot."""

    try:
        payload = json.loads(snapshot_json)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("property estimate snapshot is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("property estimate snapshot JSON must be an object")
    raw_state = str(payload.get("state") or "").strip().upper()
    state_code = raw_state if len(raw_state) == 2 and raw_state.isalpha() else None
    geography = payload.get("geographic_adjustment")
    geography_payload = geography if isinstance(geography, dict) else {}
    county = geography_payload.get("zip_county")
    county_payload = county if isinstance(county, dict) else {}
    raw_county_fips = str(county_payload.get("county_fips") or "").strip()
    county_fips = (
        raw_county_fips.zfill(5)
        if raw_county_fips.isdigit() and len(raw_county_fips) <= 5
        else None
    )
    raw_zone_id = str(geography_payload.get("pricing_zone_id") or "").strip()
    pricing_zone_id = raw_zone_id or None
    if pricing_zone_id is None and geography_payload.get("geography_level") == (
        "florida_county_zone"
    ):
        selected = str(geography_payload.get("selected_geography") or "")
        pricing_zone_id = next(
            (
                zone_id
                for zone_id, display_name in FLORIDA_PRICING_ZONES.items()
                if display_name == selected
            ),
            None,
        )
    return state_code, county_fips, pricing_zone_id


def _snapshot_override_delta_rows(
    snapshot_id: str,
    property_estimate_id: str,
    snapshot_json: str,
) -> list[tuple[object, ...]]:
    """Extract immutable line-override deltas from one frozen estimate snapshot."""

    payload = json.loads(snapshot_json)
    if not isinstance(payload, dict):
        raise ValueError("property estimate snapshot JSON must be an object")
    state_code, county_fips, pricing_zone_id = _snapshot_geography_identifiers(
        snapshot_json
    )
    rows: list[tuple[object, ...]] = []
    scope_lines = payload.get("scope_lines")
    if not isinstance(scope_lines, list):
        return rows
    for raw_line in scope_lines:
        if not isinstance(raw_line, dict):
            continue
        override = raw_line.get("manual_override")
        if not isinstance(override, dict):
            continue
        original_amount = float(override["original_resolved_amount"])
        override_amount = float(override["override_amount"])
        if not math.isfinite(original_amount) or not math.isfinite(override_amount):
            raise ValueError("manual override amounts must be finite")
        provenance = str(override.get("provenance") or "manual_override")
        recorded_at = str(override.get("recorded_at") or "")
        fallback_identity = "|".join(
            (
                property_estimate_id,
                str(raw_line.get("line_id") or ""),
                str(raw_line.get("scope_id") or ""),
                f"{original_amount:.12g}",
                f"{override_amount:.12g}",
                str(override.get("reason") or ""),
                recorded_at,
                provenance,
            )
        )
        rows.append(
            (
                str(
                    override.get("override_event_id")
                    or f"legacy_mo_{hashlib.sha256(fallback_identity.encode()).hexdigest()[:24]}"
                ),
                property_estimate_id,
                str(raw_line.get("line_id") or ""),
                str(raw_line.get("scope_id") or ""),
                state_code,
                county_fips,
                pricing_zone_id,
                original_amount,
                override_amount,
                override_amount - original_amount,
                str(override.get("reason") or ""),
                recorded_at,
                provenance,
                _OVERRIDE_EVENT_AMOUNT_BASIS,
            )
        )
    return rows


def _insert_override_event(
    connection: sqlite3.Connection,
    event_row: tuple[object, ...],
) -> None:
    """Insert one event idempotently, rejecting identifier/payload collisions."""

    if len(event_row) != len(_OVERRIDE_EVENT_COLUMNS):
        raise ValueError("override event row does not match the governed schema")
    columns = ", ".join(_OVERRIDE_EVENT_COLUMNS)
    placeholders = ", ".join("?" for _ in _OVERRIDE_EVENT_COLUMNS)
    connection.execute(
        f"INSERT INTO property_estimate_override_events ({columns}) "
        f"VALUES ({placeholders}) "
        "ON CONFLICT(override_event_id) DO NOTHING",
        event_row,
    )
    stored = connection.execute(
        f"SELECT {columns} FROM property_estimate_override_events "
        "WHERE override_event_id=?",
        (event_row[0],),
    ).fetchone()
    if stored is None:
        raise RuntimeError("override event insert did not persist a row")
    differing_fields = [
        column
        for index, column in enumerate(_OVERRIDE_EVENT_COLUMNS)
        if stored[column] != event_row[index]
    ]
    if differing_fields:
        raise ValueError(
            f"override_event_id {event_row[0]!r} conflicts with an existing "
            "governed payload; differing fields: " + ", ".join(differing_fields)
        )


class PropertyEstimateStore:
    """SQLite store of immutable estimate snapshots and mutable name pointers."""

    def __init__(self, path: str | Path = DEFAULT_PROPERTY_STORE) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _migrate(self) -> None:
        with self._connect() as connection:
            existing_tables = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            existing_version: int | None = None
            if "schema_migrations" in existing_tables:
                raw_version = connection.execute(
                    "SELECT MAX(version) FROM schema_migrations"
                ).fetchone()[0]
                existing_version = int(raw_version) if raw_version is not None else None
            elif existing_tables:
                raise ValueError(
                    "nonempty property estimate store has no schema version; use "
                    "an explicit reviewed migration"
                )
            if existing_version not in {None, 1, 2, PERSISTENCE_SCHEMA_VERSION}:
                raise ValueError(
                    f"property estimate store schema {existing_version!r} cannot "
                    f"be silently upgraded to v{PERSISTENCE_SCHEMA_VERSION}"
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS property_estimate_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    property_estimate_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    state_code TEXT,
                    county_fips TEXT,
                    pricing_zone_id TEXT
                );
                CREATE TABLE IF NOT EXISTS property_estimate_heads (
                    property_estimate_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS property_estimate_override_events (
                    override_event_id TEXT PRIMARY KEY,
                    property_estimate_id TEXT NOT NULL,
                    line_id TEXT NOT NULL,
                    scope_id TEXT NOT NULL,
                    state_code TEXT,
                    county_fips TEXT,
                    pricing_zone_id TEXT,
                    original_amount REAL NOT NULL,
                    override_amount REAL NOT NULL,
                    delta_amount REAL NOT NULL,
                    reason TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    provenance TEXT NOT NULL,
                    amount_basis TEXT NOT NULL DEFAULT 'line_pre_contingency'
                );
                """
            )
            event_columns = {
                str(row[1])
                for row in connection.execute(
                    "PRAGMA table_info(property_estimate_override_events)"
                ).fetchall()
            }
            if "amount_basis" not in event_columns:
                connection.execute(
                    "ALTER TABLE property_estimate_override_events ADD COLUMN "
                    "amount_basis TEXT NOT NULL DEFAULT 'line_pre_contingency'"
                )
            snapshot_columns = {
                str(row[1])
                for row in connection.execute(
                    "PRAGMA table_info(property_estimate_snapshots)"
                ).fetchall()
            }
            for column in ("state_code", "county_fips", "pricing_zone_id"):
                if column not in snapshot_columns:
                    connection.execute(
                        f"ALTER TABLE property_estimate_snapshots ADD COLUMN {column} TEXT"
                    )
            for row in connection.execute(
                "SELECT snapshot_id, property_estimate_id, snapshot_json "
                "FROM property_estimate_snapshots"
            ).fetchall():
                state_code, county_fips, pricing_zone_id = (
                    _snapshot_geography_identifiers(str(row["snapshot_json"]))
                )
                connection.execute(
                    "UPDATE property_estimate_snapshots SET state_code=?, "
                    "county_fips=?, pricing_zone_id=? WHERE snapshot_id=?",
                    (state_code, county_fips, pricing_zone_id, row["snapshot_id"]),
                )
                for delta_row in _snapshot_override_delta_rows(
                    str(row["snapshot_id"]),
                    str(row["property_estimate_id"]),
                    str(row["snapshot_json"]),
                ):
                    _insert_override_event(connection, delta_row)
            connection.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_property_estimate_snapshot_state
                    ON property_estimate_snapshots(state_code);
                CREATE INDEX IF NOT EXISTS idx_property_estimate_snapshot_county
                    ON property_estimate_snapshots(county_fips);
                CREATE INDEX IF NOT EXISTS idx_property_estimate_snapshot_zone
                    ON property_estimate_snapshots(pricing_zone_id);
                CREATE INDEX IF NOT EXISTS idx_property_override_delta_state_zone
                    ON property_estimate_override_events(state_code, pricing_zone_id);
                CREATE INDEX IF NOT EXISTS idx_property_override_delta_estimate
                    ON property_estimate_override_events(property_estimate_id);
                """
            )
            connection.execute(
                "INSERT OR REPLACE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (PERSISTENCE_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )

    def save(self, estimate: PropertyEstimate) -> str:
        snapshot_id = f"pes_{uuid.uuid4().hex[:20]}"
        payload = estimate.model_dump_json()
        timestamp = datetime.now(timezone.utc).isoformat()
        county = estimate.geographic_adjustment.zip_county
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO property_estimate_snapshots "
                "(snapshot_id, property_estimate_id, name, created_at, snapshot_json, "
                "state_code, county_fips, pricing_zone_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    snapshot_id,
                    estimate.property_estimate_id,
                    estimate.name,
                    timestamp,
                    payload,
                    estimate.state,
                    county.county_fips if county else None,
                    estimate.geographic_adjustment.pricing_zone_id,
                ),
            )
            for delta_row in _snapshot_override_delta_rows(
                snapshot_id, estimate.property_estimate_id, payload
            ):
                _insert_override_event(connection, delta_row)
            connection.execute(
                "INSERT INTO property_estimate_heads VALUES (?, ?, ?, ?) "
                "ON CONFLICT(property_estimate_id) DO UPDATE SET name=excluded.name, snapshot_id=excluded.snapshot_id, updated_at=excluded.updated_at",
                (estimate.property_estimate_id, estimate.name, snapshot_id, timestamp),
            )
        return snapshot_id

    def load(self, property_estimate_id: str, snapshot_id: str | None = None) -> PropertyEstimate:
        with self._connect() as connection:
            if snapshot_id is None:
                head = connection.execute(
                    "SELECT snapshot_id FROM property_estimate_heads WHERE property_estimate_id=?",
                    (property_estimate_id,),
                ).fetchone()
                if head is None:
                    raise KeyError(property_estimate_id)
                snapshot_id = str(head["snapshot_id"])
            row = connection.execute(
                "SELECT snapshot_json FROM property_estimate_snapshots WHERE snapshot_id=? AND property_estimate_id=?",
                (snapshot_id, property_estimate_id),
            ).fetchone()
        if row is None:
            raise KeyError(snapshot_id)
        return PropertyEstimate.model_validate_json(row["snapshot_json"])

    def list_estimates(self) -> list[dict[str, str]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT h.property_estimate_id, h.name, h.snapshot_id, h.updated_at, "
                "s.state_code, s.county_fips, s.pricing_zone_id "
                "FROM property_estimate_heads AS h "
                "JOIN property_estimate_snapshots AS s ON s.snapshot_id=h.snapshot_id "
                "ORDER BY h.updated_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_override_deltas(
        self, property_estimate_id: str | None = None
    ) -> list[dict[str, object]]:
        """Return immutable user line deltas for audit and later learning."""

        query = "SELECT * FROM property_estimate_override_events"
        parameters: tuple[str, ...] = ()
        if property_estimate_id is not None:
            query += " WHERE property_estimate_id=?"
            parameters = (property_estimate_id,)
        query += " ORDER BY recorded_at, override_event_id, line_id"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    def duplicate(self, property_estimate_id: str, *, name: str | None = None) -> PropertyEstimate:
        original = self.load(property_estimate_id)
        timestamp = datetime.now(timezone.utc)
        duplicate = original.model_copy(
            update={
                "property_estimate_id": f"pe_{uuid.uuid4().hex[:20]}",
                "name": name or f"Copy of {original.name}",
                "created_at": timestamp,
                "updated_at": timestamp,
            },
            deep=True,
        )
        for line in duplicate.scope_lines:
            if line.manual_override is not None:
                line.manual_override.override_event_id = f"mo_{uuid.uuid4().hex[:20]}"
                line.manual_override.recorded_at = timestamp
                line.manual_override.provenance = "copied_override"
        self.save(duplicate)
        return duplicate

    def rename(self, property_estimate_id: str, name: str) -> PropertyEstimate:
        original = self.load(property_estimate_id)
        renamed = original.model_copy(
            update={"name": name, "updated_at": datetime.now(timezone.utc)}, deep=True
        )
        self.save(renamed)
        return renamed


def property_estimate_csv(estimate: PropertyEstimate) -> str:
    """Return a reconciliation-ready itemized CSV export."""

    output = io.StringIO()
    fields = [
        "property_estimate_id", "property_id", "project_id", "property_zip", "state",
        "line_id", "category", "scope_id", "scope_name", "construction_subcategory",
        "job_type", "quantity", "basis_quantity", "unit", "normalized_median_unit_cost",
        "base_scope_allowance", "finish_level", "finish_factor",
        "finish_adjusted_scope_allowance", "geographic_identity_factor",
        "geographic_identity_allocations", "provisional_benchmark_overlay_factor",
        "provisional_benchmark_overlay_status", "learned_market_effect_status",
        "learned_market_effect_weight", "learned_market_effect_labor_factor",
        "learned_market_effect_nonlabor_factor", "geographic_multiplier",
        "geography_level", "selected_geography", "pricing_zone_id",
        "county_fips", "county_name", "county_state_code",
        "county_crosswalk_version", "county_allocation_ratio",
        "county_resolution_method", "county_ambiguity_flag", "geography_source",
        "geography_source_url",
        "geography_source_year", "geography_inflation_adjustment_method",
        "geography_effective_date", "geography_validation_status",
        "geography_version", "geography_fallback_reason", "baseline_geography",
        "baseline_price_source_geography", "baseline_validation_status",
        "resolved_median_allowance", "manual_override_amount", "effective_scope_allowance",
        "contingency_rate", "contingency_amount", "line_final", "low_allowance",
        "high_allowance", "hierarchy_level", "evidence_role", "source_composition",
        "market_low", "market_central", "market_high", "market_position",
        "market_source_name", "market_source_url", "market_source_year",
        "market_retrieval_date", "market_inflation_adjustment_method",
        "market_validation_status",
        "mapping_confidence", "override_reason", "calculation_version", "taxonomy_version",
        "catalog_version", "median_artifact_version", "contingency_policy_version",
        "pricing_policy_version", "finish_adjustment_policy_version",
        "geographic_policy_version", "market_benchmark_version",
        "application_version", "product_contract_version",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    county = estimate.geographic_adjustment.zip_county
    for line in estimate.scope_lines:
        writer.writerow(
            {
                "property_estimate_id": estimate.property_estimate_id,
                "property_id": estimate.property_id or "",
                "project_id": estimate.project_id or "",
                "property_zip": estimate.property_zip,
                "state": estimate.state,
                "line_id": line.line_id,
                "category": line.category,
                "scope_id": line.scope_id,
                "scope_name": line.scope_name,
                "construction_subcategory": line.construction_subcategory or "",
                "job_type": line.job_type or "",
                "quantity": line.quantity,
                "basis_quantity": (
                    line.basis_quantity if line.basis_quantity is not None else ""
                ),
                "unit": line.unit,
                "normalized_median_unit_cost": line.normalized_median_unit_cost,
                "base_scope_allowance": line.base_scope_allowance,
                "finish_level": line.finish_level,
                "finish_factor": line.finish_factor,
                "finish_adjusted_scope_allowance": line.finish_adjusted_scope_allowance,
                "geographic_identity_factor": (
                    estimate.geographic_adjustment.geographic_identity_factor
                ),
                "geographic_identity_allocations": json.dumps(
                    [
                        item.model_dump(mode="json")
                        for item in (county.memberships if county else ())
                    ],
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "provisional_benchmark_overlay_factor": (
                    estimate.geographic_adjustment.multiplier
                ),
                "provisional_benchmark_overlay_status": (
                    "research_comparison_only"
                ),
                "learned_market_effect_status": (
                    estimate.geographic_adjustment.learned_market_effect_status
                ),
                "learned_market_effect_weight": (
                    estimate.geographic_adjustment.learned_market_effect_weight
                ),
                "learned_market_effect_labor_factor": (
                    estimate.geographic_adjustment.learned_market_effect_labor_factor
                ),
                "learned_market_effect_nonlabor_factor": (
                    estimate.geographic_adjustment.learned_market_effect_nonlabor_factor
                ),
                "geographic_multiplier": estimate.geographic_adjustment.multiplier,
                "geography_level": estimate.geographic_adjustment.geography_level,
                "selected_geography": estimate.geographic_adjustment.selected_geography,
                "pricing_zone_id": estimate.geographic_adjustment.pricing_zone_id or "",
                "county_fips": county.county_fips if county else "",
                "county_name": county.county_name if county else "",
                "county_state_code": county.state_code if county else "",
                "county_crosswalk_version": county.crosswalk_version if county else "",
                "county_allocation_ratio": county.allocation_ratio if county else "",
                "county_resolution_method": county.resolution_method if county else "",
                "county_ambiguity_flag": county.ambiguity_flag if county else "",
                "geography_source": estimate.geographic_adjustment.source,
                "geography_source_url": estimate.geographic_adjustment.source_url or "",
                "geography_source_year": estimate.geographic_adjustment.source_year,
                "geography_inflation_adjustment_method": (
                    estimate.geographic_adjustment.inflation_adjustment_method
                ),
                "geography_effective_date": estimate.geographic_adjustment.effective_date,
                "geography_validation_status": (
                    estimate.geographic_adjustment.validation_status
                ),
                "geography_version": estimate.geographic_adjustment.version,
                "geography_fallback_reason": estimate.geographic_adjustment.fallback_reason or "",
                "baseline_geography": estimate.geographic_adjustment.baseline_geography,
                "baseline_price_source_geography": (
                    estimate.geographic_adjustment.baseline_price_source_geography
                ),
                "baseline_validation_status": (
                    estimate.geographic_adjustment.baseline_validation_status
                ),
                "resolved_median_allowance": line.resolved_median_allowance,
                "manual_override_amount": line.manual_override_amount or "",
                "effective_scope_allowance": line.effective_scope_allowance,
                "contingency_rate": line.contingency_rate,
                "contingency_amount": line.contingency_amount,
                "line_final": line.effective_scope_allowance + line.contingency_amount,
                "low_allowance": line.low_allowance or "",
                "high_allowance": line.high_allowance or "",
                "hierarchy_level": line.selected_hierarchy_level,
                "evidence_role": line.evidence.evidence_role.value,
                "source_composition": json.dumps(line.evidence.source_composition, sort_keys=True),
                "market_low": line.market_benchmark.market_low if line.market_benchmark else "",
                "market_central": line.market_benchmark.market_central if line.market_benchmark else "",
                "market_high": line.market_benchmark.market_high if line.market_benchmark else "",
                "market_position": line.market_benchmark.position if line.market_benchmark else "",
                "market_source_name": line.market_benchmark.source_name if line.market_benchmark else "",
                "market_source_url": line.market_benchmark.source_url if line.market_benchmark else "",
                "market_source_year": line.market_benchmark.source_year if line.market_benchmark else "",
                "market_retrieval_date": line.market_benchmark.retrieval_date if line.market_benchmark else "",
                "market_inflation_adjustment_method": (
                    line.market_benchmark.inflation_adjustment_method
                    if line.market_benchmark
                    else ""
                ),
                "market_validation_status": (
                    line.market_benchmark.validation_status
                    if line.market_benchmark
                    else ""
                ),
                "mapping_confidence": line.evidence.mapping_confidence,
                "override_reason": line.manual_override.reason if line.manual_override else "",
                "calculation_version": estimate.calculation_version,
                "taxonomy_version": estimate.taxonomy_version,
                "catalog_version": estimate.catalog_version,
                "median_artifact_version": estimate.median_artifact_version,
                "contingency_policy_version": estimate.contingency_policy.policy_version,
                "pricing_policy_version": estimate.pricing_policy_version,
                "finish_adjustment_policy_version": estimate.finish_adjustment_policy_version,
                "geographic_policy_version": estimate.geographic_policy_version,
                "market_benchmark_version": estimate.market_benchmark_version,
                "application_version": estimate.application_version,
                "product_contract_version": estimate.product_contract_version,
            }
        )
    for subtotal in estimate.category_subtotals:
        writer.writerow(
            {
                "property_estimate_id": estimate.property_estimate_id,
                "category": f"CATEGORY_SUBTOTAL:{subtotal.category}",
                "effective_scope_allowance": subtotal.before_contingency,
                "contingency_amount": subtotal.contingency,
                "line_final": subtotal.final,
                "calculation_version": estimate.calculation_version,
                "taxonomy_version": estimate.taxonomy_version,
                "catalog_version": estimate.catalog_version,
                "median_artifact_version": estimate.median_artifact_version,
                "contingency_policy_version": estimate.contingency_policy.policy_version,
                "pricing_policy_version": estimate.pricing_policy_version,
                "finish_adjustment_policy_version": estimate.finish_adjustment_policy_version,
                "geographic_policy_version": estimate.geographic_policy_version,
                "market_benchmark_version": estimate.market_benchmark_version,
                "application_version": estimate.application_version,
                "product_contract_version": estimate.product_contract_version,
            }
        )
    writer.writerow(
        {
            "property_estimate_id": estimate.property_estimate_id,
            "category": "PROPERTY_TOTAL",
            "effective_scope_allowance": estimate.total_before_contingency,
            "contingency_amount": estimate.contingency_dollars,
            "line_final": estimate.final_planning_allowance,
            "low_allowance": estimate.planning_low or "",
            "high_allowance": estimate.planning_high or "",
            "calculation_version": estimate.calculation_version,
            "taxonomy_version": estimate.taxonomy_version,
            "catalog_version": estimate.catalog_version,
            "median_artifact_version": estimate.median_artifact_version,
            "contingency_policy_version": estimate.contingency_policy.policy_version,
            "pricing_policy_version": estimate.pricing_policy_version,
            "finish_adjustment_policy_version": estimate.finish_adjustment_policy_version,
            "geographic_policy_version": estimate.geographic_policy_version,
            "market_benchmark_version": estimate.market_benchmark_version,
            "application_version": estimate.application_version,
            "product_contract_version": estimate.product_contract_version,
        }
    )
    return output.getvalue()


class ScopeAmountComparison(BaseModel):
    line_id: str
    scope_id: str
    category: str = "Uncategorized"
    catalog_or_median_allowance: float
    manual_underwriting_override: float | None = None
    contractor_bid: float | None = None
    approved_estimate: float | None = None
    invoice: float | None = None
    receipt_supported_actual: float | None = None
    final_paid_amount: float | None = None

    def variance_from_original(self, amount_name: str) -> float | None:
        value = getattr(self, amount_name)
        return None if value is None else value - self.catalog_or_median_allowance


class PropertyComparison(BaseModel):
    property_estimate_id: str
    version_contract: dict[str, str]
    compared_version_contracts: list[dict[str, str]] = Field(default_factory=list)
    scope_amounts: list[ScopeAmountComparison]

    @model_validator(mode="after")
    def reject_unlike_versions(self) -> "PropertyComparison":
        mismatches = self.version_mismatches()
        if mismatches:
            raise ValueError(f"comparison version mismatch: {mismatches}")
        return self

    def version_mismatches(self) -> list[dict[str, tuple[str | None, str | None]]]:
        result = []
        for other in self.compared_version_contracts:
            names = set(self.version_contract) | set(other)
            difference = {
                name: (self.version_contract.get(name), other.get(name))
                for name in names
                if self.version_contract.get(name) != other.get(name)
            }
            if difference:
                result.append(difference)
        return result
    def totals(self) -> dict[str, float]:
        names = (
            "catalog_or_median_allowance", "manual_underwriting_override",
            "contractor_bid", "approved_estimate", "invoice",
            "receipt_supported_actual", "final_paid_amount",
        )
        return {
            name: sum(float(getattr(row, name) or 0) for row in self.scope_amounts)
            for name in names
        }

    def category_totals(self) -> dict[str, dict[str, float]]:
        """Return provenance-separated totals by category."""

        names = (
            "catalog_or_median_allowance", "manual_underwriting_override",
            "contractor_bid", "approved_estimate", "invoice",
            "receipt_supported_actual", "final_paid_amount",
        )
        result: dict[str, dict[str, float]] = {}
        for row in self.scope_amounts:
            bucket = result.setdefault(row.category, {name: 0.0 for name in names})
            for name in names:
                bucket[name] += float(getattr(row, name) or 0)
        return result


def property_version_contract(estimate: PropertyEstimate) -> dict[str, str]:
    return {
        "schema_version": estimate.schema_version,
        "calculation_policy_version": estimate.calculation_version,
        "pricing_policy_version": estimate.pricing_policy_version,
        "finish_adjustment_policy_version": estimate.finish_adjustment_policy_version,
        "geographic_policy_version": estimate.geographic_policy_version,
        "geographic_adjustment_version": estimate.geographic_adjustment.version,
        "market_benchmark_version": estimate.market_benchmark_version,
        "taxonomy_version": estimate.taxonomy_version,
        "catalog_version": estimate.catalog_version,
        "median_artifact_version": estimate.median_artifact_version,
        "contingency_policy_version": estimate.contingency_policy.policy_version,
        "application_version": estimate.application_version,
    }


class UnderwritingInput(BaseModel):
    purchase_price: float = Field(ge=0)
    holding_costs: float = Field(default=0, ge=0)
    financing_costs: float = Field(default=0, ge=0)
    selling_costs: float = Field(default=0, ge=0)
    arv: float = Field(gt=0)
    target_profit_rate: float = Field(default=0.30, ge=0, le=1)


class UnderwritingSummary(BaseModel):
    rehab_allowance: float
    total_project_cost: float
    projected_profit: float
    return_on_cost: float | None
    maximum_allowable_offer: float


def calculate_underwriting(
    estimate: PropertyEstimate, inputs: UnderwritingInput
) -> UnderwritingSummary:
    """Consume, but never alter, the property rehab allowance."""

    total = (
        inputs.purchase_price + estimate.final_planning_allowance
        + inputs.holding_costs + inputs.financing_costs + inputs.selling_costs
    )
    profit = inputs.arv - total
    nonpurchase = (
        estimate.final_planning_allowance + inputs.holding_costs
        + inputs.financing_costs + inputs.selling_costs
    )
    return UnderwritingSummary(
        rehab_allowance=estimate.final_planning_allowance,
        total_project_cost=total,
        projected_profit=profit,
        return_on_cost=profit / total if total > 0 else None,
        maximum_allowable_offer=inputs.arv * (1 - inputs.target_profit_rate) - nonpurchase,
    )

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
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from decimal import Decimal
from typing import Any, Iterable, Literal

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


PROPERTY_ESTIMATE_SCHEMA_VERSION = "property-estimate.v1"
PROPERTY_CALCULATION_VERSION = "scope-basket-calculation.v1"
CONTINGENCY_POLICY_VERSION = "transparent-contingency.v1"
CATALOG_FALLBACK_MEDIAN_VERSION = "catalog-fallback.no-median-artifact"
MEDIAN_ARTIFACT_VERSION = CATALOG_FALLBACK_MEDIAN_VERSION
PROPERTY_APPLICATION_VERSION = "realbooks-property-estimator.v1.1"
PROPERTY_PRODUCT_CONTRACT_VERSION = "property-product-contract.v2"
PERSISTENCE_SCHEMA_VERSION = 1
FINGERPRINT_SCHEMA_VERSION = "estimate-input-fingerprint.v1"
DEFAULT_PROPERTY_STORE = Path("outputs/property_estimates/property_estimates.sqlite")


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


class EstimateInputFingerprint(BaseModel):
    """Transport-neutral binding between normalized inputs and a calculation."""

    fingerprint_schema_version: Literal["estimate-input-fingerprint.v1"] = (
        FINGERPRINT_SCHEMA_VERSION
    )
    canonical_payload: dict[str, object]
    canonical_input_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class StaleEstimateError(ValueError):
    """Raised when a downstream command receives inputs unlike its snapshot."""

    def __init__(
        self,
        *,
        expected_sha256: str,
        observed_sha256: str,
        changed_fields: Iterable[str] = (),
    ) -> None:
        self.expected_sha256 = expected_sha256
        self.observed_sha256 = observed_sha256
        self.changed_fields = tuple(sorted(set(changed_fields)))
        detail = ", ".join(self.changed_fields) or "normalized governed inputs"
        super().__init__(f"Estimate is stale ({detail} changed); recalculate before continuing.")


class PhotoReference(BaseModel):
    """Safe photo metadata. Paths and image contents are deliberately excluded."""

    photo_id: str = Field(default_factory=lambda: f"photo_{uuid.uuid4().hex[:16]}")
    room_or_system: str | None = Field(default=None, max_length=128)
    scope_line_id: str | None = Field(default=None, max_length=64)
    caption: str | None = Field(default=None, max_length=500)
    captured_at: datetime | None = None
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ManualOverride(BaseModel):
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
    unit: str
    labor_material_composition: str
    selected_hierarchy_level: str
    normalized_median_unit_cost: float
    construction_factor: float
    applicable_region_factor: float
    region_factor_provenance: str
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
    calculated_at: datetime | None = None
    fingerprint_schema_version: str | None = None
    canonical_input_sha256: str | None = None
    canonical_input_payload: dict[str, object] | None = None
    complete_version_contract: dict[str, str] | None = None
    schema_version: str = PROPERTY_ESTIMATE_SCHEMA_VERSION
    calculation_version: str = PROPERTY_CALCULATION_VERSION
    taxonomy_version: str = CONSTRUCTION_TAXONOMY_VERSION
    median_artifact_version: str = MEDIAN_ARTIFACT_VERSION
    application_version: str = PROPERTY_APPLICATION_VERSION
    product_contract_version: str = PROPERTY_PRODUCT_CONTRACT_VERSION
    catalog_version: str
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

    @field_validator("property_zip", mode="before")
    @classmethod
    def preserve_zip(cls, value: object) -> str:
        return "" if value is None else str(value).strip()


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


def _canonical_number(value: float | int) -> str:
    """Return a JSON-safe base-10 number string without binary-float artifacts."""

    decimal = Decimal(str(value))
    if not decimal.is_finite():
        raise ValueError("canonical numeric inputs must be finite")
    normalized = format(decimal.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return "0" if normalized in {"-0", ""} else normalized


def canonical_serialize(payload: dict[str, object]) -> bytes:
    """Serialize canonical payload as deterministic UTF-8 JSON.

    Numbers in governed input builders are normalized to base-10 strings. Mapping
    keys are sorted, explicit nulls remain present, and list order is preserved.
    """

    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _input_version_contract(
    *, catalog_version: str, median_artifact_version: str
) -> dict[str, str]:
    return {
        "schema_version": PROPERTY_ESTIMATE_SCHEMA_VERSION,
        "calculation_policy_version": PROPERTY_CALCULATION_VERSION,
        "taxonomy_version": CONSTRUCTION_TAXONOMY_VERSION,
        "catalog_version": catalog_version,
        "median_artifact_version": median_artifact_version,
        "contingency_policy_version": CONTINGENCY_POLICY_VERSION,
        "application_version": PROPERTY_APPLICATION_VERSION,
        "product_contract_version": PROPERTY_PRODUCT_CONTRACT_VERSION,
    }


def estimate_input_fingerprint(
    request: PropertyEstimateInput,
    *,
    catalog_version: str,
    median_artifact_version: str = CATALOG_FALLBACK_MEDIAN_VERSION,
    as_of_year: int | None = None,
) -> EstimateInputFingerprint:
    """Build the one authoritative fingerprint for a normalized estimate request."""

    suggested_rate, suggested_reason = suggest_contingency(
        year_built=request.property_year_built,
        scope_inputs=request.scope_lines,
        inspection_completeness=request.inspection_completeness,
        structural_work=request.structural_work,
        as_of_year=as_of_year,
    )
    payload: dict[str, object] = {
        "property": {
            "property_id": request.property_id,
            "project_id": request.project_id,
            "estimate_mode": request.estimate_mode.value,
            "property_zip": request.property_zip,
            "state": request.state,
            "property_square_feet": None if request.property_square_feet is None else _canonical_number(request.property_square_feet),
            "property_year_built": request.property_year_built,
            "finish_level": request.finish_level,
            "inspection_completeness": request.inspection_completeness.value,
            "structural_work": request.structural_work,
        },
        "ordered_basket": [
            {
                "line_id": line.line_id,
                "scope_id": line.scope_id,
                "construction_subcategory": line.construction_subcategory,
                "construction_confirmed": line.construction_confirmed,
                "job_type": line.job_type,
                "quantity": _canonical_number(line.quantity),
                "unit": line.unit,
                "labor_material_composition": line.labor_material_composition,
                "construction_factor": _canonical_number(line.construction_factor),
                "applicable_region_factor": _canonical_number(line.applicable_region_factor),
                "region_factor_provenance": line.region_factor_provenance,
                "contingency_rate_override": None if line.contingency_rate_override is None else _canonical_number(line.contingency_rate_override),
                "manual_override_amount": None if line.manual_override_amount is None else _canonical_number(line.manual_override_amount),
                "manual_override_reason": line.manual_override_reason,
                "notes": line.notes,
            }
            for line in request.scope_lines
        ],
        "contingency": {
            "selected_rate": None if request.selected_contingency_rate is None else _canonical_number(request.selected_contingency_rate),
            "suggested_rate": _canonical_number(suggested_rate),
            "suggested_reason": suggested_reason,
            "inspection_completeness": request.inspection_completeness.value,
            "structural_work": request.structural_work,
        },
        "version_contract": _input_version_contract(
            catalog_version=catalog_version,
            median_artifact_version=median_artifact_version,
        ),
    }
    digest = hashlib.sha256(canonical_serialize(payload)).hexdigest()
    return EstimateInputFingerprint(canonical_payload=payload, canonical_input_sha256=digest)


def fingerprint_changed_fields(
    stored: dict[str, object], current: dict[str, object], prefix: str = ""
) -> tuple[str, ...]:
    """Return deterministic dotted paths whose canonical values differ."""

    paths: list[str] = []
    keys = sorted(set(stored) | set(current))
    for key in keys:
        path = f"{prefix}.{key}" if prefix else key
        left, right = stored.get(key), current.get(key)
        if isinstance(left, dict) and isinstance(right, dict):
            paths.extend(fingerprint_changed_fields(left, right, path))
        elif left != right:
            paths.append(path)
    return tuple(paths)


def require_fresh_estimate(
    estimate: PropertyEstimate, current_fingerprint: EstimateInputFingerprint
) -> None:
    """Reject legacy-unverifiable and stale snapshots at service boundaries."""

    if not estimate.canonical_input_sha256 or estimate.canonical_input_payload is None:
        raise ValueError("Legacy estimate has no verifiable input fingerprint; recalculate first.")
    if estimate.canonical_input_sha256 != current_fingerprint.canonical_input_sha256:
        raise StaleEstimateError(
            expected_sha256=estimate.canonical_input_sha256,
            observed_sha256=current_fingerprint.canonical_input_sha256,
            changed_fields=fingerprint_changed_fields(
                estimate.canonical_input_payload, current_fingerprint.canonical_payload
            ),
        )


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


def resolve_scope_line(
    line: ScopeLineInput,
    *,
    catalog: ScopeCatalog,
    median_price_table: VerifiedMedianArtifact | None,
    project_contingency_rate: float,
    state: str,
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
    combined_factor = line.construction_factor * line.applicable_region_factor
    resolved = median * quantity_scale * combined_factor
    low = p10 * quantity_scale * combined_factor if p10 is not None else None
    high = p90 * quantity_scale * combined_factor if p90 is not None else None
    override = None
    effective = resolved
    if line.manual_override_amount is not None:
        override = ManualOverride(
            original_resolved_amount=resolved,
            override_amount=line.manual_override_amount,
            reason=line.manual_override_reason or "",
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
        unit=line.unit,
        labor_material_composition=line.labor_material_composition,
        selected_hierarchy_level=hierarchy,
        normalized_median_unit_cost=median,
        construction_factor=line.construction_factor,
        applicable_region_factor=line.applicable_region_factor,
        region_factor_provenance=line.region_factor_provenance,
        resolved_median_allowance=resolved,
        base_scope_allowance=resolved,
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
        notes=line.notes,
        warnings=warnings,
    )


def calculate_property_estimate(
    request: PropertyEstimateInput,
    *,
    catalog: ScopeCatalog,
    median_price_table: VerifiedMedianArtifact | None = None,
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
    lines = [
        resolve_scope_line(
            line,
            catalog=catalog,
            median_price_table=median_price_table,
            project_contingency_rate=selected_rate,
            state=request.state,
        )
        for line in request.scope_lines
    ]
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
    fingerprint = estimate_input_fingerprint(
        request, catalog_version=catalog.version, median_artifact_version=median_version,
        as_of_year=timestamp.year,
    )
    version_contract = _input_version_contract(
        catalog_version=catalog.version, median_artifact_version=median_version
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
        calculated_at=timestamp,
        fingerprint_schema_version=fingerprint.fingerprint_schema_version,
        canonical_input_sha256=fingerprint.canonical_input_sha256,
        canonical_input_payload=fingerprint.canonical_payload,
        complete_version_contract=version_contract,
        catalog_version=catalog.version,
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
        lines.append(ScopeLineInput(scope_id="bathroom__vanity_toilet_mirror_light", quantity=answers.bathrooms_to_remodel, unit="job", job_type="new_installation"))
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


class PropertyEstimateStore:
    """SQLite store of immutable estimate snapshots and mutable name pointers."""

    def __init__(self, path: str | Path = DEFAULT_PROPERTY_STORE) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _migrate(self) -> None:
        with self._connect() as connection:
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
                    snapshot_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS property_estimate_heads (
                    property_estimate_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (PERSISTENCE_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )

    def save(self, estimate: PropertyEstimate) -> str:
        snapshot_id = f"pes_{uuid.uuid4().hex[:20]}"
        payload = estimate.model_dump_json()
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO property_estimate_snapshots VALUES (?, ?, ?, ?, ?)",
                (snapshot_id, estimate.property_estimate_id, estimate.name, timestamp, payload),
            )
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
                "SELECT property_estimate_id, name, snapshot_id, updated_at FROM property_estimate_heads ORDER BY updated_at DESC"
            ).fetchall()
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
        "job_type", "quantity", "unit", "normalized_median_unit_cost",
        "resolved_median_allowance", "manual_override_amount", "effective_scope_allowance",
        "contingency_rate", "contingency_amount", "line_final", "low_allowance",
        "high_allowance", "hierarchy_level", "evidence_role", "source_composition",
        "mapping_confidence", "override_reason", "calculation_version", "taxonomy_version",
        "catalog_version", "median_artifact_version", "contingency_policy_version",
        "application_version", "product_contract_version",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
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
                "unit": line.unit,
                "normalized_median_unit_cost": line.normalized_median_unit_cost,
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
                "mapping_confidence": line.evidence.mapping_confidence,
                "override_reason": line.manual_override.reason if line.manual_override else "",
                "calculation_version": estimate.calculation_version,
                "taxonomy_version": estimate.taxonomy_version,
                "catalog_version": estimate.catalog_version,
                "median_artifact_version": estimate.median_artifact_version,
                "contingency_policy_version": estimate.contingency_policy.policy_version,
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
    return estimate.complete_version_contract or {
        "schema_version": estimate.schema_version,
        "calculation_policy_version": estimate.calculation_version,
        "taxonomy_version": estimate.taxonomy_version,
        "catalog_version": estimate.catalog_version,
        "median_artifact_version": estimate.median_artifact_version,
        "contingency_policy_version": estimate.contingency_policy.policy_version,
        "application_version": estimate.application_version,
        "product_contract_version": estimate.product_contract_version,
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

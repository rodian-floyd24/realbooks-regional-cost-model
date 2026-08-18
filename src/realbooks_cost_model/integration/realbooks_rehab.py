"""Validate and adapt canonical RealBooks rehab exports without redefining ORM models.

The classes in this module are transport contracts, not SQLAlchemy replacements.
They preserve canonical source fields while keeping estimator derivations,
governed mapping evidence, and proposed future production fields in separate
nested records.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimateInput,
    ScopeLineInput,
)


SCHEMA_VERSION = "realbooks-rehab-export.v1"
CROSSWALK_COLUMNS = (
    "catalog_version",
    "scope_id",
    "rehab_category_uid",
    "rehab_category_name",
    "rehab_property_uid",
    "rehab_property_name",
    "rehab_property_display_name",
    "rehab_property_unit",
    "mapping_status",
    "mapping_confidence",
    "mapping_method",
    "manual_review_required",
    "reviewed_by",
    "reviewed_at",
    "effective_from",
    "effective_to",
    "source_hash",
    "notes",
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class CanonicalRecord(BaseModel):
    """Fields supplied by the shared SQLAlchemy ``SoftDeleteMixin``."""

    model_config = ConfigDict(extra="forbid")

    create_timestamp: datetime | None
    update_timestamp: datetime | None
    delete_timestamp: datetime | None
    is_archived: StrictBool

    @property
    def is_active(self) -> bool:
        return self.delete_timestamp is None and self.is_archived is False


class ProjectRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    account_id: StrictInt = Field(gt=0)
    asset_id: StrictInt = Field(gt=0)
    project_name: str = Field(min_length=1)
    project_budget_total: float = Field(allow_inf_nan=False)
    project_room_breakout: StrictBool
    project_id: StrictInt | None = Field(gt=0)
    project_status_id: StrictInt | None = Field(gt=0)
    file_ids: Any | None = None


class AssetRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    account_id: StrictInt = Field(gt=0)
    entity_id: StrictInt = Field(gt=0)
    address_1: str = Field(min_length=1)
    address_2: str | None
    display_name: str = Field(min_length=1)
    city: str = Field(min_length=1)
    state: str = Field(min_length=1)
    zip: str = Field(min_length=1)
    purchase_price: float = Field(allow_inf_nan=False)
    purchase_date: date | datetime
    estimated_rehab_cost: float | None
    arv: float | None
    property_tax: float | None
    in_service_date: date | datetime | None
    insurance_amount: float | None
    status_code_id: StrictInt | None = Field(gt=0)
    asset_type: str = Field(min_length=1)
    file_ids: Any | None
    asset_metadata: Any | None
    property_type: str | None
    year_built: StrictInt | None
    square_footage: float | None = Field(default=None, allow_inf_nan=False)
    number_of_bedrooms: StrictInt | None
    number_of_bathrooms: float | None = Field(default=None, allow_inf_nan=False)
    number_of_units: StrictInt | None
    number_of_stories: StrictInt | None
    garage_type: str | None
    garage_cars: StrictInt | None
    acquisition_method: str | None
    land_value: Decimal | None
    building_value: Decimal | None
    personal_property_value: Decimal | None
    not_allocated_separately: StrictBool | None


class RehabRegionRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    name: str = Field(min_length=1)
    is_default: StrictBool


class RehabCategoryRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    name: str = Field(min_length=1)
    display_name: str | None
    description: str | None


class RehabPropertyRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    category_id: StrictInt = Field(gt=0)
    name: str = Field(min_length=1)
    display_name: str | None
    cost_type: Literal["fixed", "per_sqft", "per_unit"]
    unit: str = Field(min_length=1)
    typical_cost: Decimal | None


class RehabCalculationRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    project_id: StrictInt = Field(gt=0)
    account_id: StrictInt = Field(gt=0)
    calculation_name: str | None
    region_id: StrictInt = Field(gt=0)
    estimated_duration_months: float | None = Field(default=None, allow_inf_nan=False)
    misc_percentage: Decimal | None
    holding_costs: Any | None
    finance_costs: Any | None


class RehabCalculationItemRecord(CanonicalRecord):
    uid: StrictInt = Field(gt=0)
    calculation_id: StrictInt = Field(gt=0)
    category_name: str | None
    property_name: str | None
    property_display_name: str | None
    typical_cost: Decimal | None
    quantity: Decimal | None
    notes: str | None


class SourceIdentity(BaseModel):
    """Governed export identity; it is not a production-model field."""

    model_config = ConfigDict(extra="forbid")

    rehab_calculation_item_uid: StrictInt = Field(gt=0)
    source_record_id: str = Field(min_length=1)
    source_row: StrictInt | None = Field(default=None, ge=1)
    governed_scope_id: str | None = None
    scope_mapping_method: str | None = None
    scope_mapping_reviewed_by: str | None = None
    scope_mapping_reviewed_at: datetime | None = None

    @model_validator(mode="after")
    def require_reviewed_scope_evidence(self) -> "SourceIdentity":
        evidence = (
            self.scope_mapping_method,
            self.scope_mapping_reviewed_by,
            self.scope_mapping_reviewed_at,
        )
        if self.governed_scope_id is None:
            if any(value is not None for value in evidence):
                raise ValueError("scope mapping evidence requires governed_scope_id")
            return self
        if any(value in {None, ""} for value in evidence):
            raise ValueError("governed_scope_id requires complete review evidence")
        method = (self.scope_mapping_method or "").lower().replace("-", "_")
        if "name_only" in method:
            raise ValueError("name-only evidence cannot map a historical item to a scope")
        return self


class ItemUnitAssertion(BaseModel):
    """Optional sidecar assertion used only to detect unit conflicts."""

    model_config = ConfigDict(extra="forbid")

    rehab_calculation_item_uid: StrictInt = Field(gt=0)
    reported_unit: str = Field(min_length=1)
    evidence_reference: str = Field(min_length=1)


class CanonicalRealBooksRehabExport(BaseModel):
    """Transport-neutral snapshot of the canonical production tables."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[SCHEMA_VERSION]
    catalog_version: str = Field(min_length=1)
    source_system: str = Field(min_length=1)
    source_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    exported_at: datetime
    projects: list[ProjectRecord]
    assets: list[AssetRecord]
    rehab_regions: list[RehabRegionRecord]
    rehab_categories: list[RehabCategoryRecord]
    rehab_properties: list[RehabPropertyRecord]
    rehab_calculations: list[RehabCalculationRecord]
    rehab_calculation_items: list[RehabCalculationItemRecord]
    source_identities: list[SourceIdentity]
    item_unit_assertions: list[ItemUnitAssertion] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_snapshot_identity(self) -> "CanonicalRealBooksRehabExport":
        collections: tuple[tuple[str, Iterable[CanonicalRecord]], ...] = (
            ("projects", self.projects),
            ("assets", self.assets),
            ("rehab_regions", self.rehab_regions),
            ("rehab_categories", self.rehab_categories),
            ("rehab_properties", self.rehab_properties),
            ("rehab_calculations", self.rehab_calculations),
            ("rehab_calculation_items", self.rehab_calculation_items),
        )
        for name, records in collections:
            uids = [getattr(record, "uid") for record in records]
            duplicates = sorted(uid for uid, count in Counter(uids).items() if count > 1)
            if duplicates:
                raise ValueError(f"{name} contains duplicate uid values: {duplicates}")
        item_uids = {item.uid for item in self.rehab_calculation_items}
        identity_uids = [identity.rehab_calculation_item_uid for identity in self.source_identities]
        if len(identity_uids) != len(set(identity_uids)):
            raise ValueError("source_identities contains duplicate item identities")
        source_record_ids = [identity.source_record_id for identity in self.source_identities]
        if len(source_record_ids) != len(set(source_record_ids)):
            raise ValueError("source_identities contains duplicate source_record_id values")
        source_rows = [
            identity.source_row
            for identity in self.source_identities
            if identity.source_row is not None
        ]
        if len(source_rows) != len(set(source_rows)):
            raise ValueError("source_identities contains duplicate non-null source_row values")
        if set(identity_uids) != item_uids:
            missing = sorted(item_uids - set(identity_uids))
            extra = sorted(set(identity_uids) - item_uids)
            raise ValueError(
                f"source identities must cover every item exactly; missing={missing}, extra={extra}"
            )
        assertion_uids = [row.rehab_calculation_item_uid for row in self.item_unit_assertions]
        if len(assertion_uids) != len(set(assertion_uids)):
            raise ValueError("item_unit_assertions contains duplicate item UIDs")
        unknown = sorted(set(assertion_uids) - item_uids)
        if unknown:
            raise ValueError(f"unit assertions reference unknown items: {unknown}")
        return self


class CrosswalkMappingStatus(StrEnum):
    approved = "approved"
    quarantined = "quarantined"
    unmatched = "unmatched"
    rejected = "rejected"


class ScopePropertyCrosswalkEntry(BaseModel):
    """Approved identity mapping from estimator scope to production UIDs."""

    model_config = ConfigDict(extra="forbid")

    catalog_version: str = Field(min_length=1)
    scope_id: str = Field(min_length=1)
    rehab_category_uid: StrictInt | None = Field(default=None, gt=0)
    rehab_category_name: str | None = None
    rehab_property_uid: StrictInt | None = Field(default=None, gt=0)
    rehab_property_name: str | None = None
    rehab_property_display_name: str | None = None
    rehab_property_unit: str | None = None
    mapping_status: CrosswalkMappingStatus
    mapping_confidence: Decimal | None = Field(default=None, ge=0, le=1)
    mapping_method: str = Field(min_length=1)
    manual_review_required: StrictBool
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    effective_from: date
    effective_to: date | None = None
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    notes: str | None = None

    @model_validator(mode="after")
    def enforce_approved_identity(self) -> "ScopePropertyCrosswalkEntry":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        if self.mapping_status is CrosswalkMappingStatus.approved:
            required = {
                "rehab_category_uid": self.rehab_category_uid,
                "rehab_category_name": self.rehab_category_name,
                "rehab_property_uid": self.rehab_property_uid,
                "rehab_property_name": self.rehab_property_name,
                "rehab_property_unit": self.rehab_property_unit,
                "mapping_confidence": self.mapping_confidence,
                "reviewed_by": self.reviewed_by,
                "reviewed_at": self.reviewed_at,
            }
            missing = sorted(key for key, value in required.items() if value in {None, ""})
            if missing:
                raise ValueError(f"approved mapping is missing governed identity fields: {missing}")
            if self.manual_review_required:
                raise ValueError("approved mappings cannot still require manual review")
            if "name_only" in self.mapping_method.lower().replace("-", "_"):
                raise ValueError("name-only evidence cannot approve production identity")
        return self


class ScopePropertyCrosswalk:
    """Validated collection keyed by ``(catalog_version, scope_id)``."""

    def __init__(self, entries: Iterable[ScopePropertyCrosswalkEntry]) -> None:
        self.entries = list(entries)
        self._by_key: dict[tuple[str, str], ScopePropertyCrosswalkEntry] = {}
        approved_property_keys: set[tuple[str, int]] = set()
        for entry in self.entries:
            key = (entry.catalog_version, entry.scope_id)
            if key in self._by_key:
                raise ValueError(f"duplicate crosswalk key: {key}")
            self._by_key[key] = entry
            if (
                entry.mapping_status is CrosswalkMappingStatus.approved
                and entry.rehab_property_uid is not None
            ):
                property_key = (entry.catalog_version, entry.rehab_property_uid)
                if property_key in approved_property_keys:
                    raise ValueError(
                        "one production RehabProperty UID cannot approve multiple scopes "
                        f"within a catalog version: {property_key}"
                    )
                approved_property_keys.add(property_key)

    def get_effective(
        self, *, catalog_version: str, scope_id: str, as_of: date
    ) -> ScopePropertyCrosswalkEntry | None:
        entry = self._by_key.get((catalog_version, scope_id))
        if entry is None or entry.effective_from > as_of:
            return None
        if entry.effective_to is not None and as_of > entry.effective_to:
            return None
        return entry


class DispositionStatus(StrEnum):
    admitted = "admitted"
    quarantined = "quarantined"
    unmatched = "unmatched"
    rejected = "rejected"


class CrosswalkIntegrityError(ValueError):
    """Raised when approved crosswalk lineage does not match its export."""


class CanonicalGraphIntegrityError(ValueError):
    """Raised when an unreferenced export record violates the canonical graph."""


class DispositionReason(StrEnum):
    admitted = "admitted"
    source_item_inactive = "source_item_inactive"
    missing_calculation_link = "missing_calculation_link"
    calculation_inactive = "calculation_inactive"
    missing_project_link = "missing_project_link"
    project_inactive = "project_inactive"
    missing_asset_link = "missing_asset_link"
    asset_inactive = "asset_inactive"
    missing_region_link = "missing_region_link"
    region_inactive = "region_inactive"
    tenant_mismatch = "tenant_mismatch"
    no_governed_scope_mapping = "no_governed_scope_mapping"
    mapping_quarantined = "mapping_quarantined"
    mapping_rejected = "mapping_rejected"
    crosswalk_reference_missing = "crosswalk_reference_missing"
    category_inactive = "category_inactive"
    property_inactive = "property_inactive"
    property_category_mismatch = "property_category_mismatch"
    crosswalk_source_mismatch = "crosswalk_source_mismatch"
    unit_conflict = "unit_conflict"
    missing_quantity = "missing_quantity"
    invalid_quantity = "invalid_quantity"
    missing_typical_cost = "missing_typical_cost"
    negative_system_allowance = "negative_system_allowance"
    estimator_mapping_invalid = "estimator_mapping_invalid"


class CanonicalSourceLineage(BaseModel):
    """Unchanged canonical fields and export identity for one admitted item."""

    source_record_id: str
    source_row: int | None
    source_file_sha256: str
    project: ProjectRecord
    asset: AssetRecord
    rehab_region: RehabRegionRecord
    rehab_category: RehabCategoryRecord
    rehab_property: RehabPropertyRecord
    rehab_calculation: RehabCalculationRecord
    rehab_calculation_item: RehabCalculationItemRecord


class DerivedEstimateHeader(BaseModel):
    """Estimator-facing header derived from Project, Asset, and RehabCalculation."""

    property_estimate_id: str
    property_id: str
    project_id: str
    name: str
    property_zip: str
    state: str
    derivation: Literal["Project+Asset+RehabCalculation"] = (
        "Project+Asset+RehabCalculation"
    )


class DerivedEstimatorFields(BaseModel):
    """Fields used by the prototype but absent from the canonical item table."""

    estimate_header: DerivedEstimateHeader
    scope_line_input: ScopeLineInput
    system_allowance: Decimal
    allowance_basis: Literal["flat_job", "per_normalized_unit"]
    cost_evidence_stage: Literal["system_allowance"] = "system_allowance"


class GovernedSidecarEvidence(BaseModel):
    """Reviewed identity evidence kept outside production source tables."""

    catalog_version: str
    scope_id: str
    crosswalk_source_hash: str
    mapping_confidence: Decimal
    mapping_method: str
    reviewed_by: str
    reviewed_at: datetime
    item_scope_mapping_method: str
    item_scope_mapping_reviewed_by: str
    item_scope_mapping_reviewed_at: datetime
    unit_assertion_reference: str | None


class ProposedFutureProductionFields(BaseModel):
    """Explicitly non-canonical fields proposed for a future production migration."""

    status: Literal["proposed_not_in_canonical_schema"] = (
        "proposed_not_in_canonical_schema"
    )
    scope_id: str
    controlled_unit: str
    cost_evidence_stage: Literal["system_allowance"] = "system_allowance"


class AdmittedRehabRecord(BaseModel):
    canonical_realbooks_fields: CanonicalSourceLineage
    derived_estimator_fields: DerivedEstimatorFields
    governed_sidecar_evidence: GovernedSidecarEvidence
    proposed_future_production_fields: ProposedFutureProductionFields


class CanonicalRecordReference(BaseModel):
    """Identifier and timestamps retained for any resolved canonical parent."""

    uid: int
    create_timestamp: datetime | None
    update_timestamp: datetime | None
    delete_timestamp: datetime | None
    is_archived: bool


class ResolvedRelationshipLineage(BaseModel):
    """Best-available parent lineage retained even for non-admitted items."""

    rehab_calculation: CanonicalRecordReference | None = None
    project: CanonicalRecordReference | None = None
    asset: CanonicalRecordReference | None = None
    rehab_region: CanonicalRecordReference | None = None
    rehab_category: CanonicalRecordReference | None = None
    rehab_property: CanonicalRecordReference | None = None


class IngestionDisposition(BaseModel):
    status: DispositionStatus
    reason_codes: list[DispositionReason]
    source_record_id: str
    source_row: int | None
    rehab_calculation_item_uid: int
    raw_category_name: str | None
    raw_property_name: str | None
    raw_property_display_name: str | None
    raw_notes: str | None
    canonical_item: RehabCalculationItemRecord
    resolved_relationship_lineage: ResolvedRelationshipLineage


class DispositionCounts(BaseModel):
    admitted: int = 0
    quarantined: int = 0
    unmatched: int = 0
    rejected: int = 0
    total: int = 0


class RehabIngestionResult(BaseModel):
    schema_version: str = SCHEMA_VERSION
    source_file_sha256: str
    dispositions: list[IngestionDisposition]
    admitted_records: list[AdmittedRehabRecord]
    property_estimates: list[PropertyEstimateInput]
    counts: DispositionCounts


class RealBooksRehabAdapter:
    """Validate canonical relationships and emit explicit row dispositions."""

    def __init__(self, crosswalk: ScopePropertyCrosswalk) -> None:
        self.crosswalk = crosswalk

    def ingest(self, export: CanonicalRealBooksRehabExport) -> RehabIngestionResult:
        projects = {row.uid: row for row in export.projects}
        assets = {row.uid: row for row in export.assets}
        regions = {row.uid: row for row in export.rehab_regions}
        categories = {row.uid: row for row in export.rehab_categories}
        properties = {row.uid: row for row in export.rehab_properties}
        calculations = {row.uid: row for row in export.rehab_calculations}
        identities = {
            row.rehab_calculation_item_uid: row for row in export.source_identities
        }
        assertions = {
            row.rehab_calculation_item_uid: row for row in export.item_unit_assertions
        }
        self._validate_crosswalk_dependency(
            export=export,
            categories=categories,
            properties=properties,
        )

        dispositions: list[IngestionDisposition] = []
        admitted: list[AdmittedRehabRecord] = []
        for item in sorted(export.rehab_calculation_items, key=lambda value: value.uid):
            identity = identities[item.uid]
            status, reasons, record = self._adapt_item(
                export=export,
                item=item,
                identity=identity,
                unit_assertion=assertions.get(item.uid),
                projects=projects,
                assets=assets,
                regions=regions,
                categories=categories,
                properties=properties,
                calculations=calculations,
            )
            dispositions.append(
                IngestionDisposition(
                    status=status,
                    reason_codes=reasons,
                    source_record_id=identity.source_record_id,
                    source_row=identity.source_row,
                    rehab_calculation_item_uid=item.uid,
                    raw_category_name=item.category_name,
                    raw_property_name=item.property_name,
                    raw_property_display_name=item.property_display_name,
                    raw_notes=item.notes,
                    canonical_item=item,
                    resolved_relationship_lineage=self._resolved_relationship_lineage(
                        export=export,
                        item=item,
                        identity=identity,
                        projects=projects,
                        assets=assets,
                        regions=regions,
                        categories=categories,
                        properties=properties,
                        calculations=calculations,
                    ),
                )
            )
            if record is not None:
                admitted.append(record)

        self._validate_unreferenced_snapshot_records(
            export=export,
            dispositions=dispositions,
            projects=projects,
            assets=assets,
            regions=regions,
            categories=categories,
            calculations=calculations,
        )
        estimates = self._build_property_estimates(admitted)
        status_counts = Counter(row.status for row in dispositions)
        counts = DispositionCounts(
            admitted=status_counts[DispositionStatus.admitted],
            quarantined=status_counts[DispositionStatus.quarantined],
            unmatched=status_counts[DispositionStatus.unmatched],
            rejected=status_counts[DispositionStatus.rejected],
            total=len(dispositions),
        )
        return RehabIngestionResult(
            source_file_sha256=export.source_file_sha256,
            dispositions=dispositions,
            admitted_records=admitted,
            property_estimates=estimates,
            counts=counts,
        )

    def _resolved_relationship_lineage(
        self,
        *,
        export: CanonicalRealBooksRehabExport,
        item: RehabCalculationItemRecord,
        identity: SourceIdentity,
        projects: Mapping[int, ProjectRecord],
        assets: Mapping[int, AssetRecord],
        regions: Mapping[int, RehabRegionRecord],
        categories: Mapping[int, RehabCategoryRecord],
        properties: Mapping[int, RehabPropertyRecord],
        calculations: Mapping[int, RehabCalculationRecord],
    ) -> ResolvedRelationshipLineage:
        calculation = calculations.get(item.calculation_id)
        project = projects.get(calculation.project_id) if calculation else None
        asset = assets.get(project.asset_id) if project else None
        region = regions.get(calculation.region_id) if calculation else None
        mapping = (
            self.crosswalk.get_effective(
                catalog_version=export.catalog_version,
                scope_id=identity.governed_scope_id,
                as_of=export.exported_at.date(),
            )
            if identity.governed_scope_id is not None
            else None
        )
        category = categories.get(mapping.rehab_category_uid or -1) if mapping else None
        rehab_property = (
            properties.get(mapping.rehab_property_uid or -1) if mapping else None
        )
        return ResolvedRelationshipLineage(
            rehab_calculation=_record_reference(calculation),
            project=_record_reference(project),
            asset=_record_reference(asset),
            rehab_region=_record_reference(region),
            rehab_category=_record_reference(category),
            rehab_property=_record_reference(rehab_property),
        )

    @staticmethod
    def _validate_unreferenced_snapshot_records(
        *,
        export: CanonicalRealBooksRehabExport,
        dispositions: Iterable[IngestionDisposition],
        projects: Mapping[int, ProjectRecord],
        assets: Mapping[int, AssetRecord],
        regions: Mapping[int, RehabRegionRecord],
        categories: Mapping[int, RehabCategoryRecord],
        calculations: Mapping[int, RehabCalculationRecord],
    ) -> None:
        """Fail closed on graph defects that cannot receive an item disposition.

        Item-reachable records retain the adapter's row-level disposition
        behavior.  Every other exported canonical record must still be active,
        and Project, RehabCalculation, and RehabProperty relationships must
        resolve with the required tenant equality.
        """

        rows = list(dispositions)
        referenced = {
            "project": {
                row.resolved_relationship_lineage.project.uid
                for row in rows
                if row.resolved_relationship_lineage.project is not None
            },
            "asset": {
                row.resolved_relationship_lineage.asset.uid
                for row in rows
                if row.resolved_relationship_lineage.asset is not None
            },
            "region": {
                row.resolved_relationship_lineage.rehab_region.uid
                for row in rows
                if row.resolved_relationship_lineage.rehab_region is not None
            },
            "category": {
                row.resolved_relationship_lineage.rehab_category.uid
                for row in rows
                if row.resolved_relationship_lineage.rehab_category is not None
            },
            "property": {
                row.resolved_relationship_lineage.rehab_property.uid
                for row in rows
                if row.resolved_relationship_lineage.rehab_property is not None
            },
            "calculation": {
                row.resolved_relationship_lineage.rehab_calculation.uid
                for row in rows
                if row.resolved_relationship_lineage.rehab_calculation is not None
            },
        }

        def require_active(kind: str, record: CanonicalRecord) -> None:
            if not record.is_active:
                uid = getattr(record, "uid")
                raise CanonicalGraphIntegrityError(
                    f"unreferenced {kind} uid {uid} is archived or soft-deleted"
                )

        for project in export.projects:
            if project.uid in referenced["project"]:
                continue
            require_active("Project", project)
            asset = assets.get(project.asset_id)
            if asset is None:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced Project uid {project.uid} references missing "
                    f"Asset uid {project.asset_id}"
                )
            require_active("Asset", asset)
            if project.account_id != asset.account_id:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced Project uid {project.uid} and Asset uid "
                    f"{asset.uid} have different account_id values"
                )

        for calculation in export.rehab_calculations:
            if calculation.uid in referenced["calculation"]:
                continue
            require_active("RehabCalculation", calculation)
            project = projects.get(calculation.project_id)
            if project is None:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced RehabCalculation uid {calculation.uid} references "
                    f"missing Project uid {calculation.project_id}"
                )
            require_active("Project", project)
            region = regions.get(calculation.region_id)
            if region is None:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced RehabCalculation uid {calculation.uid} references "
                    f"missing RehabRegion uid {calculation.region_id}"
                )
            require_active("RehabRegion", region)
            asset = assets.get(project.asset_id)
            if asset is None:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced RehabCalculation uid {calculation.uid} reaches "
                    f"missing Asset uid {project.asset_id}"
                )
            require_active("Asset", asset)
            if not (
                calculation.account_id == project.account_id == asset.account_id
            ):
                raise CanonicalGraphIntegrityError(
                    f"unreferenced RehabCalculation uid {calculation.uid}, Project "
                    f"uid {project.uid}, and Asset uid {asset.uid} have different "
                    "account_id values"
                )

        for rehab_property in export.rehab_properties:
            if rehab_property.uid in referenced["property"]:
                continue
            require_active("RehabProperty", rehab_property)
            category = categories.get(rehab_property.category_id)
            if category is None:
                raise CanonicalGraphIntegrityError(
                    f"unreferenced RehabProperty uid {rehab_property.uid} references "
                    f"missing RehabCategory uid {rehab_property.category_id}"
                )
            require_active("RehabCategory", category)

        active_only_collections = (
            ("Asset", export.assets, referenced["asset"]),
            ("RehabRegion", export.rehab_regions, referenced["region"]),
            ("RehabCategory", export.rehab_categories, referenced["category"]),
        )
        for kind, records, referenced_uids in active_only_collections:
            for record in records:
                if record.uid not in referenced_uids:
                    require_active(kind, record)

    def _validate_crosswalk_dependency(
        self,
        *,
        export: CanonicalRealBooksRehabExport,
        categories: Mapping[int, RehabCategoryRecord],
        properties: Mapping[int, RehabPropertyRecord],
    ) -> None:
        """Validate approved mapping provenance and otherwise-unused UID rows.

        A mapping's ``source_hash`` identifies the canonical export from which
        its production UIDs and labels were reviewed.  Used mappings retain
        row-level rejected dispositions for relationship defects; unused
        approved mappings are checked here so fabricated or stale UIDs cannot
        hide outside the item-reachable graph.
        """

        used_keys = {
            (export.catalog_version, identity.governed_scope_id)
            for identity in export.source_identities
            if identity.governed_scope_id is not None
        }
        for mapping in self.crosswalk.entries:
            if (
                mapping.catalog_version != export.catalog_version
                or mapping.mapping_status is not CrosswalkMappingStatus.approved
                or mapping.effective_from > export.exported_at.date()
                or (
                    mapping.effective_to is not None
                    and export.exported_at.date() > mapping.effective_to
                )
            ):
                continue
            if mapping.source_hash != export.source_file_sha256:
                raise CrosswalkIntegrityError(
                    "approved crosswalk source_hash does not match the canonical export"
                )
            if (mapping.catalog_version, mapping.scope_id) in used_keys:
                continue
            category = categories.get(mapping.rehab_category_uid or -1)
            rehab_property = properties.get(mapping.rehab_property_uid or -1)
            if category is None or rehab_property is None:
                raise CrosswalkIntegrityError(
                    "unused approved crosswalk mapping references a missing production UID"
                )
            if (
                not category.is_active
                or not rehab_property.is_active
                or rehab_property.category_id != category.uid
                or (
                    category.name,
                    rehab_property.name,
                    rehab_property.display_name,
                    rehab_property.unit,
                )
                != (
                    mapping.rehab_category_name,
                    mapping.rehab_property_name,
                    mapping.rehab_property_display_name,
                    mapping.rehab_property_unit,
                )
            ):
                raise CrosswalkIntegrityError(
                    "unused approved crosswalk mapping does not match active export records"
                )

    def _adapt_item(
        self,
        *,
        export: CanonicalRealBooksRehabExport,
        item: RehabCalculationItemRecord,
        identity: SourceIdentity,
        unit_assertion: ItemUnitAssertion | None,
        projects: Mapping[int, ProjectRecord],
        assets: Mapping[int, AssetRecord],
        regions: Mapping[int, RehabRegionRecord],
        categories: Mapping[int, RehabCategoryRecord],
        properties: Mapping[int, RehabPropertyRecord],
        calculations: Mapping[int, RehabCalculationRecord],
    ) -> tuple[
        DispositionStatus,
        list[DispositionReason],
        AdmittedRehabRecord | None,
    ]:
        if not item.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.source_item_inactive)
        calculation = calculations.get(item.calculation_id)
        if calculation is None:
            return self._stop(DispositionStatus.rejected, DispositionReason.missing_calculation_link)
        if not calculation.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.calculation_inactive)
        project = projects.get(calculation.project_id)
        if project is None:
            return self._stop(DispositionStatus.rejected, DispositionReason.missing_project_link)
        if not project.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.project_inactive)
        asset = assets.get(project.asset_id)
        if asset is None:
            return self._stop(DispositionStatus.rejected, DispositionReason.missing_asset_link)
        if not asset.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.asset_inactive)
        region = regions.get(calculation.region_id)
        if region is None:
            return self._stop(DispositionStatus.rejected, DispositionReason.missing_region_link)
        if not region.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.region_inactive)
        if not (calculation.account_id == project.account_id == asset.account_id):
            return self._stop(DispositionStatus.rejected, DispositionReason.tenant_mismatch)

        if identity.governed_scope_id is None:
            return self._stop(
                DispositionStatus.unmatched,
                DispositionReason.no_governed_scope_mapping,
            )
        mapping = self.crosswalk.get_effective(
            catalog_version=export.catalog_version,
            scope_id=identity.governed_scope_id,
            as_of=export.exported_at.date(),
        )
        if mapping is None:
            return self._stop(
                DispositionStatus.unmatched,
                DispositionReason.no_governed_scope_mapping,
            )
        if mapping.mapping_status is CrosswalkMappingStatus.quarantined:
            return self._stop(
                DispositionStatus.quarantined,
                DispositionReason.mapping_quarantined,
            )
        if mapping.mapping_status is CrosswalkMappingStatus.unmatched:
            return self._stop(
                DispositionStatus.unmatched,
                DispositionReason.no_governed_scope_mapping,
            )
        if mapping.mapping_status is CrosswalkMappingStatus.rejected:
            return self._stop(
                DispositionStatus.rejected,
                DispositionReason.mapping_rejected,
            )

        category = categories.get(mapping.rehab_category_uid or -1)
        rehab_property = properties.get(mapping.rehab_property_uid or -1)
        if category is None or rehab_property is None:
            return self._stop(
                DispositionStatus.rejected,
                DispositionReason.crosswalk_reference_missing,
            )
        if not category.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.category_inactive)
        if not rehab_property.is_active:
            return self._stop(DispositionStatus.rejected, DispositionReason.property_inactive)
        if rehab_property.category_id != category.uid:
            return self._stop(
                DispositionStatus.rejected,
                DispositionReason.property_category_mismatch,
            )
        expected_mapping = (
            category.name,
            rehab_property.name,
            rehab_property.display_name,
            rehab_property.unit,
        )
        observed_mapping = (
            mapping.rehab_category_name,
            mapping.rehab_property_name,
            mapping.rehab_property_display_name,
            mapping.rehab_property_unit,
        )
        if observed_mapping != expected_mapping:
            return self._stop(
                DispositionStatus.rejected,
                DispositionReason.crosswalk_source_mismatch,
            )
        if unit_assertion is not None and unit_assertion.reported_unit != rehab_property.unit:
            return self._stop(
                DispositionStatus.quarantined,
                DispositionReason.unit_conflict,
            )
        if item.quantity is None:
            return self._stop(DispositionStatus.quarantined, DispositionReason.missing_quantity)
        if item.quantity <= 0:
            return self._stop(DispositionStatus.rejected, DispositionReason.invalid_quantity)
        if item.typical_cost is None:
            return self._stop(
                DispositionStatus.quarantined,
                DispositionReason.missing_typical_cost,
            )
        if item.typical_cost < 0:
            return self._stop(
                DispositionStatus.quarantined,
                DispositionReason.negative_system_allowance,
            )

        header = DerivedEstimateHeader(
            property_estimate_id=f"realbooks_rehab_calculation:{calculation.uid}",
            property_id=str(asset.uid),
            project_id=str(project.uid),
            name=calculation.calculation_name or project.project_name,
            property_zip=asset.zip,
            state=asset.state.upper(),
        )
        try:
            scope_line = ScopeLineInput(
                line_id=f"realbooks_rehab_item:{item.uid}",
                scope_id=mapping.scope_id,
                construction_subcategory=rehab_property.display_name,
                construction_confirmed=True,
                job_type=rehab_property.cost_type,
                quantity=float(item.quantity),
                unit=rehab_property.unit,
                labor_material_composition="unknown",
                notes=item.notes,
            )
            # Validate estimator location/year constraints now instead of failing later.
            PropertyEstimateInput(
                property_estimate_id=header.property_estimate_id,
                name=header.name,
                property_id=header.property_id,
                project_id=header.project_id,
                property_zip=header.property_zip,
                state=header.state,
                property_square_feet=asset.square_footage,
                property_year_built=asset.year_built,
                scope_lines=[scope_line],
            )
        except ValueError:
            return self._stop(
                DispositionStatus.quarantined,
                DispositionReason.estimator_mapping_invalid,
            )

        record = AdmittedRehabRecord(
            canonical_realbooks_fields=CanonicalSourceLineage(
                source_record_id=identity.source_record_id,
                source_row=identity.source_row,
                source_file_sha256=export.source_file_sha256,
                project=project,
                asset=asset,
                rehab_region=region,
                rehab_category=category,
                rehab_property=rehab_property,
                rehab_calculation=calculation,
                rehab_calculation_item=item,
            ),
            derived_estimator_fields=DerivedEstimatorFields(
                estimate_header=header,
                scope_line_input=scope_line,
                system_allowance=item.typical_cost,
                allowance_basis=(
                    "flat_job"
                    if rehab_property.cost_type == "fixed" or rehab_property.unit == "job"
                    else "per_normalized_unit"
                ),
            ),
            governed_sidecar_evidence=GovernedSidecarEvidence(
                catalog_version=mapping.catalog_version,
                scope_id=mapping.scope_id,
                crosswalk_source_hash=mapping.source_hash,
                mapping_confidence=mapping.mapping_confidence,
                mapping_method=mapping.mapping_method,
                reviewed_by=mapping.reviewed_by,
                reviewed_at=mapping.reviewed_at,
                item_scope_mapping_method=identity.scope_mapping_method,
                item_scope_mapping_reviewed_by=identity.scope_mapping_reviewed_by,
                item_scope_mapping_reviewed_at=identity.scope_mapping_reviewed_at,
                unit_assertion_reference=(
                    unit_assertion.evidence_reference if unit_assertion else None
                ),
            ),
            proposed_future_production_fields=ProposedFutureProductionFields(
                scope_id=mapping.scope_id,
                controlled_unit=rehab_property.unit,
            ),
        )
        return DispositionStatus.admitted, [DispositionReason.admitted], record

    @staticmethod
    def _stop(
        status: DispositionStatus, reason: DispositionReason
    ) -> tuple[DispositionStatus, list[DispositionReason], None]:
        return status, [reason], None

    @staticmethod
    def _build_property_estimates(
        records: Iterable[AdmittedRehabRecord],
    ) -> list[PropertyEstimateInput]:
        grouped: dict[int, list[AdmittedRehabRecord]] = defaultdict(list)
        for record in records:
            calculation_uid = (
                record.canonical_realbooks_fields.rehab_calculation.uid
            )
            grouped[calculation_uid].append(record)
        estimates: list[PropertyEstimateInput] = []
        for calculation_uid in sorted(grouped):
            rows = sorted(
                grouped[calculation_uid],
                key=lambda row: row.canonical_realbooks_fields.rehab_calculation_item.uid,
            )
            first = rows[0]
            asset = first.canonical_realbooks_fields.asset
            header = first.derived_estimator_fields.estimate_header
            estimates.append(
                PropertyEstimateInput(
                    property_estimate_id=header.property_estimate_id,
                    name=header.name,
                    property_id=header.property_id,
                    project_id=header.project_id,
                    property_zip=header.property_zip,
                    state=header.state,
                    property_square_feet=asset.square_footage,
                    property_year_built=asset.year_built,
                    scope_lines=[row.derived_estimator_fields.scope_line_input for row in rows],
                )
            )
        return estimates


def _blank_to_none(value: str | None) -> str | None:
    return None if value is None or value == "" else value


def _record_reference(
    record: CanonicalRecord | None,
) -> CanonicalRecordReference | None:
    if record is None:
        return None
    return CanonicalRecordReference(
        uid=record.uid,  # type: ignore[attr-defined]
        create_timestamp=record.create_timestamp,
        update_timestamp=record.update_timestamp,
        delete_timestamp=record.delete_timestamp,
        is_archived=record.is_archived,
    )


def _parse_bool(value: str | None, *, field: str) -> bool | None:
    value = _blank_to_none(value)
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise ValueError(f"{field} must be true/false or 1/0")


def load_scope_property_crosswalk(path: str | Path) -> ScopePropertyCrosswalk:
    """Load the versioned production-UID crosswalk without inferring mappings."""

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"RealBooks scope/property crosswalk not found: {source}")
    with source.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("crosswalk has no header")
        missing = sorted(set(CROSSWALK_COLUMNS) - set(reader.fieldnames))
        if missing:
            raise ValueError(f"crosswalk missing required columns: {missing}")
        entries: list[ScopePropertyCrosswalkEntry] = []
        for row_number, row in enumerate(reader, start=2):
            try:
                entries.append(
                    ScopePropertyCrosswalkEntry(
                        catalog_version=row["catalog_version"],
                        scope_id=row["scope_id"],
                        rehab_category_uid=(
                            int(row["rehab_category_uid"])
                            if row["rehab_category_uid"]
                            else None
                        ),
                        rehab_category_name=_blank_to_none(row["rehab_category_name"]),
                        rehab_property_uid=(
                            int(row["rehab_property_uid"])
                            if row["rehab_property_uid"]
                            else None
                        ),
                        rehab_property_name=_blank_to_none(row["rehab_property_name"]),
                        rehab_property_display_name=_blank_to_none(
                            row["rehab_property_display_name"]
                        ),
                        rehab_property_unit=_blank_to_none(row["rehab_property_unit"]),
                        mapping_status=row["mapping_status"],
                        mapping_confidence=(
                            Decimal(row["mapping_confidence"])
                            if row["mapping_confidence"]
                            else None
                        ),
                        mapping_method=row["mapping_method"],
                        manual_review_required=_parse_bool(
                            row["manual_review_required"],
                            field="manual_review_required",
                        ),
                        reviewed_by=_blank_to_none(row["reviewed_by"]),
                        reviewed_at=_blank_to_none(row["reviewed_at"]),
                        effective_from=row["effective_from"],
                        effective_to=_blank_to_none(row["effective_to"]),
                        source_hash=row["source_hash"],
                        notes=_blank_to_none(row["notes"]),
                    )
                )
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid crosswalk row {row_number}: {exc}") from exc
    return ScopePropertyCrosswalk(entries)


_FLAT_MODELS: dict[str, type[CanonicalRecord]] = {
    "project": ProjectRecord,
    "asset": AssetRecord,
    "rehab_region": RehabRegionRecord,
    "rehab_category": RehabCategoryRecord,
    "rehab_property": RehabPropertyRecord,
    "rehab_calculation": RehabCalculationRecord,
    "rehab_calculation_item": RehabCalculationItemRecord,
}
_INT_FIELDS = {
    "uid",
    "account_id",
    "asset_id",
    "entity_id",
    "project_id",
    "project_status_id",
    "status_code_id",
    "year_built",
    "number_of_bedrooms",
    "number_of_units",
    "number_of_stories",
    "garage_cars",
    "category_id",
    "region_id",
    "calculation_id",
}
_BOOL_FIELDS = {
    "is_archived",
    "project_room_breakout",
    "is_default",
    "not_allocated_separately",
}
_FLOAT_FIELDS = {
    "project_budget_total",
    "purchase_price",
    "estimated_rehab_cost",
    "arv",
    "property_tax",
    "insurance_amount",
    "square_footage",
    "number_of_bathrooms",
    "estimated_duration_months",
}
_DECIMAL_FIELDS = {
    "land_value",
    "building_value",
    "personal_property_value",
    "typical_cost",
    "misc_percentage",
    "quantity",
}
_JSON_FIELDS = {"file_ids", "asset_metadata", "holding_costs", "finance_costs"}


def flat_export_columns() -> tuple[str, ...]:
    columns = [
        "schema_version",
        "catalog_version",
        "source_system",
        "source_file_sha256",
        "exported_at",
        "source_record_id",
        "source_row",
        "governed_scope_id",
        "scope_mapping_method",
        "scope_mapping_reviewed_by",
        "scope_mapping_reviewed_at",
        "reported_item_unit",
        "unit_evidence_reference",
    ]
    for prefix, model in _FLAT_MODELS.items():
        columns.extend(f"{prefix}_{name}" for name in model.model_fields)
    return tuple(columns)


def _parse_flat_model(
    row: Mapping[str, str], prefix: str, model: type[CanonicalRecord]
) -> CanonicalRecord:
    values: dict[str, Any] = {}
    for field_name in model.model_fields:
        column = f"{prefix}_{field_name}"
        raw = _blank_to_none(row.get(column))
        if field_name in _INT_FIELDS:
            values[field_name] = int(raw) if raw is not None else None
        elif field_name in _BOOL_FIELDS:
            values[field_name] = _parse_bool(raw, field=column)
        elif field_name in _FLOAT_FIELDS:
            values[field_name] = float(raw) if raw is not None else None
        elif field_name in _DECIMAL_FIELDS:
            values[field_name] = Decimal(raw) if raw is not None else None
        elif field_name in _JSON_FIELDS:
            values[field_name] = json.loads(raw) if raw is not None else None
        else:
            values[field_name] = raw
    return model.model_validate(values)


def _load_flat_export(path: Path) -> CanonicalRealBooksRehabExport:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("flattened RealBooks export has no header")
        missing = sorted(set(flat_export_columns()) - set(reader.fieldnames))
        if missing:
            raise ValueError(f"flattened RealBooks export missing columns: {missing}")
        rows = list(reader)
    if not rows:
        raise ValueError("flattened RealBooks export contains no data rows")
    constants = {
        name: {row[name] for row in rows}
        for name in (
            "schema_version",
            "catalog_version",
            "source_system",
            "source_file_sha256",
            "exported_at",
        )
    }
    inconsistent = sorted(name for name, values in constants.items() if len(values) != 1)
    if inconsistent:
        raise ValueError(f"flattened export has inconsistent snapshot fields: {inconsistent}")

    entities: dict[str, dict[int, CanonicalRecord]] = {
        prefix: {} for prefix in _FLAT_MODELS
    }
    identities: list[SourceIdentity] = []
    assertions: list[ItemUnitAssertion] = []
    for row_number, row in enumerate(rows, start=2):
        parsed: dict[str, CanonicalRecord] = {}
        for prefix, model in _FLAT_MODELS.items():
            try:
                record = _parse_flat_model(row, prefix, model)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"invalid flattened export row {row_number}, entity {prefix}: {exc}"
                ) from exc
            parsed[prefix] = record
            uid = getattr(record, "uid")
            existing = entities[prefix].get(uid)
            if existing is not None and existing != record:
                raise ValueError(
                    f"conflicting repeated {prefix} uid {uid} at row {row_number}"
                )
            entities[prefix][uid] = record
        item_uid = getattr(parsed["rehab_calculation_item"], "uid")
        identities.append(
            SourceIdentity(
                rehab_calculation_item_uid=item_uid,
                source_record_id=row["source_record_id"],
                source_row=int(row["source_row"]) if row["source_row"] else None,
                governed_scope_id=_blank_to_none(row["governed_scope_id"]),
                scope_mapping_method=_blank_to_none(row["scope_mapping_method"]),
                scope_mapping_reviewed_by=_blank_to_none(
                    row["scope_mapping_reviewed_by"]
                ),
                scope_mapping_reviewed_at=_blank_to_none(
                    row["scope_mapping_reviewed_at"]
                ),
            )
        )
        if row["reported_item_unit"]:
            assertions.append(
                ItemUnitAssertion(
                    rehab_calculation_item_uid=item_uid,
                    reported_unit=row["reported_item_unit"],
                    evidence_reference=row["unit_evidence_reference"],
                )
            )
    return CanonicalRealBooksRehabExport(
        schema_version=next(iter(constants["schema_version"])),
        catalog_version=next(iter(constants["catalog_version"])),
        source_system=next(iter(constants["source_system"])),
        source_file_sha256=next(iter(constants["source_file_sha256"])),
        exported_at=next(iter(constants["exported_at"])),
        projects=list(entities["project"].values()),
        assets=list(entities["asset"].values()),
        rehab_regions=list(entities["rehab_region"].values()),
        rehab_categories=list(entities["rehab_category"].values()),
        rehab_properties=list(entities["rehab_property"].values()),
        rehab_calculations=list(entities["rehab_calculation"].values()),
        rehab_calculation_items=list(entities["rehab_calculation_item"].values()),
        source_identities=identities,
        item_unit_assertions=assertions,
    )


def load_rehab_export(path: str | Path) -> CanonicalRealBooksRehabExport:
    """Read a separated JSON snapshot or a flattened CSV export."""

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(
            "Authorized private RealBooks rehab export is required but missing: "
            f"{source}"
        )
    if source.suffix.lower() == ".json":
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid RealBooks export JSON: {exc}") from exc
        return CanonicalRealBooksRehabExport.model_validate(payload)
    if source.suffix.lower() == ".csv":
        return _load_flat_export(source)
    raise ValueError("RealBooks rehab export must be .json or flattened .csv")


__all__ = [
    "AdmittedRehabRecord",
    "AssetRecord",
    "CanonicalGraphIntegrityError",
    "CanonicalRealBooksRehabExport",
    "CrosswalkMappingStatus",
    "DispositionReason",
    "DispositionStatus",
    "ProjectRecord",
    "RealBooksRehabAdapter",
    "RehabCalculationItemRecord",
    "RehabCalculationRecord",
    "RehabCategoryRecord",
    "RehabIngestionResult",
    "RehabPropertyRecord",
    "RehabRegionRecord",
    "ScopePropertyCrosswalk",
    "ScopePropertyCrosswalkEntry",
    "flat_export_columns",
    "load_rehab_export",
    "load_scope_property_crosswalk",
]

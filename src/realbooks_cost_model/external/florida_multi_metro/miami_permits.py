"""City of Miami permit normalization for Florida multi-metro support.

Source: "Building Permits Since 2014" on the City of Miami open-data GIS hub
(ArcGIS FeatureServer; verified live 2026-07-11). Permit valuations are
applicant-declared benchmark observations — never invoice truth, never
training labels (same governance as ``orlando_permits``).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.orlando_permits import (
    PERMIT_VALUATION_LIMITATION,
    normalize_scope,
    parse_money,
)
from realbooks_cost_model.external.florida_multi_metro.schemas import PermitBenchmarkObservation

MIAMI_PERMITS_FEATURESERVER = (
    "https://services1.arcgis.com/CvuPhqcTQpZPT9qY/arcgis/rest/services/"
    "Building_Permits_Since_2014/FeatureServer/0/query"
)


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def parse_esri_date(value: Any) -> date | None:
    """ArcGIS dates arrive as epoch milliseconds (or ISO strings on exports)."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def is_residential_miami(row: Mapping[str, Any]) -> bool:
    """City of Miami rows carry an explicit PropertyType classification."""
    property_type = str(_first_present(row, "PropertyType", "property_type") or "").strip().lower()
    return property_type == "residential"


def normalize_miami_permit_row(row: Mapping[str, Any]) -> PermitBenchmarkObservation:
    """Normalize one City of Miami FeatureServer permit row.

    Field notes (verified 2026-07-11): ``IssuedDate``/``FirstSubmissionDate``
    are epoch millis; ``TotalCost``/``RemodelingCost`` are currency strings;
    ``PropertyType`` is an explicit Residential/Commercial classification;
    ``ScopeofWork`` + ``WorkItems`` carry the scope vocabulary;
    ``FolioNumber`` is the parcel folio.
    """
    valuation = parse_money(
        _first_present(row, "TotalCost", "RemodelingCost", "NewAdditionCost", "declared_valuation")
    )
    scope_of_work = _first_present(row, "ScopeofWork", "scope_of_work")
    work_items = _first_present(row, "WorkItems", "work_items")
    folio = _first_present(row, "FolioNumber", "folio_number", "parcel_id")

    return PermitBenchmarkObservation(
        source_id="miami_permits",
        jurisdiction="City of Miami",
        metro="Miami-Fort Lauderdale-West Palm Beach, FL",
        county="Miami-Dade",
        city="Miami",
        permit_number=str(_first_present(row, "PermitNumber", "permit_number") or "unknown"),
        parcel_id=str(folio) if folio is not None else None,
        address_raw=(
            str(_first_present(row, "DeliveryAddress", "address"))
            if _first_present(row, "DeliveryAddress", "address") is not None
            else None
        ),
        issued_date=parse_esri_date(_first_present(row, "IssuedDate", "issued_date")),
        application_date=parse_esri_date(
            _first_present(row, "FirstSubmissionDate", "application_date")
        ),
        final_date=parse_esri_date(
            _first_present(row, "BuildingFinalLastInspDate", "final_date")
        ),
        work_type=str(scope_of_work) if scope_of_work is not None else None,
        permit_type=(
            str(_first_present(row, "BuildingPermitStatusDescription", "permit_type"))
            if _first_present(row, "BuildingPermitStatusDescription", "permit_type") is not None
            else None
        ),
        description=str(work_items) if work_items is not None else None,
        declared_valuation=valuation,
        normalized_scope_category=normalize_scope(scope_of_work, work_items),
        residential_flag=is_residential_miami(row),
        geographic_precision="address_or_folio_as_reported",
        limitations=(
            PERMIT_VALUATION_LIMITATION,
            "Permit scope is aggregate and may not match RealBooks line-item categories.",
        ),
    )

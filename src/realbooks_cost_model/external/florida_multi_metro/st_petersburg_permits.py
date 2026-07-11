"""City of St. Petersburg permit normalization (Tampa CBSA 45300).

Source: DSD "PermitsExternal" ArcGIS MapServer, Renovation layer (verified
live 2026-07-11). Known, honestly-stated limitation: the published window is
2019–2021 only, and the city is one municipality within the
Tampa-St. Petersburg-Clearwater metro. City of Tampa's own feed (CivicData
CKAN) rejects automated access, and Hillsborough County publishes no permit
layers — St. Petersburg is the metro's automatable source today.

Permit valuations are applicant-declared benchmark observations — never
invoice truth, never training labels.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.orlando_permits import (
    PERMIT_VALUATION_LIMITATION,
    normalize_scope,
    parse_money,
)
from realbooks_cost_model.external.florida_multi_metro.schemas import PermitBenchmarkObservation

ST_PETERSBURG_PERMITS_MAPSERVER = (
    "https://egis.stpete.org/arcgis/rest/services/ServicesDSD/PermitsExternal/MapServer"
)
# Layer ids on the PermitsExternal service (2019-2021 vintage).
RENOVATION_LAYER = 4

WINDOW_LIMITATION = (
    "Published window is 2019-2021 renovations for one municipality in the "
    "Tampa CBSA; not current-market and not metro-wide."
)


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def parse_yymmdd(value: Any) -> date | None:
    """St. Pete dates arrive as 'YYMMDD' strings (e.g. '190104' = 2019-01-04)."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    if len(text) == 6 and text.isdigit():
        try:
            return datetime.strptime(text, "%y%m%d").date()
        except ValueError:
            return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def is_residential_st_petersburg(row: Mapping[str, Any]) -> bool:
    """Classify from the application descriptors.

    'NONRESID...' contains the substring 'resid', so the non-residential
    check must run first.
    """
    text = " ".join(
        str(v).lower()
        for v in (
            _first_present(row, "APPLICATIONDESC", "application_desc"),
            _first_present(row, "APPLICATIONTYPE", "application_type"),
            _first_present(row, "PERMITDESCRIPTION", "permit_description"),
        )
        if v is not None
    )
    if "nonresid" in text or "commercial" in text:
        return False
    return any(term in text for term in ("resid", "single family", "duplex", "townhouse"))


def normalize_st_petersburg_permit_row(row: Mapping[str, Any]) -> PermitBenchmarkObservation:
    """Normalize one St. Petersburg PermitsExternal renovation row."""
    issue = parse_yymmdd(_first_present(row, "PERMITISSUEDATE", "permit_issue_date"))
    application_desc = _first_present(row, "APPLICATIONDESC", "application_desc")
    permit_desc = _first_present(row, "PERMITDESCRIPTION", "permit_description")
    parcel = _first_present(row, "PIN", "STRAP", "parcel_id")
    address = _first_present(row, "ADDRESS", "address")

    return PermitBenchmarkObservation(
        source_id="st_petersburg_permits",
        jurisdiction="City of St. Petersburg",
        metro="Tampa-St. Petersburg-Clearwater, FL",
        county="Pinellas",
        city="St. Petersburg",
        permit_number=str(
            _first_present(row, "APPLICATIONPARAM", "APPLICATIONNUMBER", "permit_number")
            or "unknown"
        ),
        parcel_id=str(parcel) if parcel is not None else None,
        address_raw=str(address) if address is not None else None,
        issued_date=issue,
        application_date=None,  # not published on this layer
        final_date=None,
        work_type=str(permit_desc) if permit_desc is not None else None,
        permit_type=(
            str(_first_present(row, "PERMITTYPE", "permit_type"))
            if _first_present(row, "PERMITTYPE", "permit_type") is not None
            else None
        ),
        description=str(application_desc) if application_desc is not None else None,
        declared_valuation=parse_money(
            _first_present(row, "CONSTRUCTIONVALUE", "construction_value", "valuation")
        ),
        normalized_scope_category=normalize_scope(permit_desc, application_desc),
        residential_flag=is_residential_st_petersburg(row),
        geographic_precision="address_or_parcel_as_reported",
        limitations=(
            PERMIT_VALUATION_LIMITATION,
            WINDOW_LIMITATION,
        ),
    )

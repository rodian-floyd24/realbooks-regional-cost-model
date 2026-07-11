"""Orlando permit normalization for Florida multi-metro support.

Permit valuations are applicant-declared benchmark observations. They are not
invoice truth and must not be admitted as direct training labels.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any, Mapping
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from realbooks_cost_model.external.florida_multi_metro.schemas import PermitBenchmarkObservation

ORLANDO_PERMITS_API = "https://data.cityoforlando.net/resource/ryhf-m453.json"
PERMIT_VALUATION_LIMITATION = (
    "Declared permit valuation is applicant/self-reported and not invoice truth."
)

SCOPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("roofing", ("roof", "reroof")),
    ("hvac", ("hvac", "mechanical", "air conditioning", "a/c")),
    ("electrical", ("electric", "electrical", "panel")),
    ("plumbing", ("plumb", "water heater", "sewer")),
    ("kitchen", ("kitchen",)),
    ("bathroom", ("bath", "shower", "toilet")),
    ("flooring", ("floor", "tile", "laminate")),
    ("windows_doors", ("window", "door")),
    ("drywall", ("drywall", "sheetrock")),
    ("renovation", ("renov", "remodel", "alteration", "repair")),
)


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def parse_money(value: Any) -> float:
    """Parse a source currency/number value into a non-negative float."""

    if value in (None, ""):
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    cleaned = re.sub(r"[^0-9.\-]", "", str(value))
    if cleaned in ("", "-", "."):
        return 0.0
    return max(float(cleaned), 0.0)


def parse_date(value: Any) -> date | None:
    """Parse Socrata/date-like values without assuming a single source column name."""

    if value in (None, ""):
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:26], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def normalize_scope(*values: Any) -> str:
    """Map free-text permit descriptors to a coarse rehab-like scope."""

    text = " ".join(str(value).lower() for value in values if value not in (None, ""))
    for scope, keywords in SCOPE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return scope
    return "other"


def is_residential(row: Mapping[str, Any]) -> bool:
    """Infer whether a permit row appears residential."""

    text = " ".join(str(value).lower() for value in row.values() if value not in (None, ""))
    non_residential_terms = ("commercial", "office", "retail", "industrial", "warehouse")
    if any(term in text for term in non_residential_terms):
        return False
    residential_terms = ("residential", "single family", "duplex", "townhouse", "condo", "apartment")
    return any(term in text for term in residential_terms)


def normalize_orlando_permit_row(row: Mapping[str, Any]) -> PermitBenchmarkObservation:
    """Normalize one City of Orlando open-data permit row."""

    # Key candidates cover both the fixture vocabulary and the live Socrata
    # schema as of 2026-07-10 (permit_address, issue_permit_date, worktype,
    # application_type, project_name — the dataset renamed fields since the
    # adapter was first written).
    permit_number = _first_present(row, "permit_number", "permit", "permit_num", "record_id", "id")
    parcel_id = _first_present(row, "parcel_id", "parcel", "parcel_number", "tax_parcel")
    address = _first_present(row, "address", "site_address", "full_address", "permit_address", "location")
    issued = parse_date(_first_present(row, "issued_date", "issue_date", "date_issued", "issue_permit_date"))
    applied = parse_date(_first_present(row, "application_date", "applied_date", "date_applied", "processed_date"))
    finaled = parse_date(_first_present(row, "final_date", "completed_date", "closed_date"))
    work_type = _first_present(row, "work_type", "workclass", "work_class", "work_description", "worktype")
    permit_type = _first_present(row, "permit_type", "type", "permit_category", "application_type")
    description = _first_present(row, "description", "project_description", "scope_of_work", "project_name")
    valuation = parse_money(
        _first_present(row, "declared_valuation", "valuation", "estimated_cost", "job_value", "value")
    )
    scope = normalize_scope(work_type, permit_type, description)

    return PermitBenchmarkObservation(
        source_id="orlando_permits",
        jurisdiction="City of Orlando",
        metro="Orlando-Kissimmee-Sanford, FL",
        county="Orange",
        city="Orlando",
        permit_number=str(permit_number or "unknown"),
        parcel_id=str(parcel_id) if parcel_id is not None else None,
        address_raw=str(address) if address is not None else None,
        issued_date=issued,
        application_date=applied,
        final_date=finaled,
        work_type=str(work_type) if work_type is not None else None,
        permit_type=str(permit_type) if permit_type is not None else None,
        description=str(description) if description is not None else None,
        declared_valuation=valuation,
        normalized_scope_category=scope,
        residential_flag=is_residential(row),
        geographic_precision="address_or_parcel_as_reported",
        limitations=(
            PERMIT_VALUATION_LIMITATION,
            "Permit scope is aggregate and may not match RealBooks line-item categories.",
        ),
    )


def fetch_orlando_permit_sample(limit: int = 25, timeout: int = 20) -> list[dict[str, Any]]:
    """Fetch a small optional live metadata/sample payload from Orlando Socrata.

    This helper is intentionally not used by tests and does not write raw data.
    """

    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500 for guarded sample fetches.")
    query = urlencode({"$limit": limit})
    request = Request(f"{ORLANDO_PERMITS_API}?{query}", headers={"User-Agent": "realbooks-prototype/0.1"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - public open-data endpoint
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Expected Orlando Socrata API to return a JSON list.")
    return [dict(item) for item in payload]

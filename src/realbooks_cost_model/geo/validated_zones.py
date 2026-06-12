from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import load_zip_crosswalk, summarize_zip_crosswalk
from realbooks_cost_model.geo.taxonomy import GeoValidationStatus
from realbooks_cost_model.geo.zipcodes import normalize_zip_code
from realbooks_cost_model.models.credibility import classify_support


@dataclass(frozen=True)
class ValidatedZoneAssignment:
    """Validation-aware geographic assignment result for K5 MVP zones."""

    zip_code: str
    county: str | None
    state: str | None
    cbsa_code: str | None
    cbsa_name: str | None
    proposed_zone_id: str | None
    current_zone_id: str | None
    assignment_method: str
    geographic_validation_status: str
    support_class: str
    warnings: list[str] = field(default_factory=list)
    source_name: str = ""
    source_vintage: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return asdict(self)


def assign_validated_zone(
    zip_code: str | int,
    current_zone_id: str | None = None,
    transaction_count: int = 0,
    crosswalk: pd.DataFrame | None = None,
) -> ValidatedZoneAssignment:
    """Assign validation metadata for a ZIP without replacing provisional zones."""
    normalized_zip = normalize_zip_code(zip_code)
    summary = summarize_zip_crosswalk(load_zip_crosswalk() if crosswalk is None else crosswalk)
    match = summary[summary["zip_code"] == normalized_zip]
    if match.empty:
        return ValidatedZoneAssignment(
            zip_code=normalized_zip,
            county=None,
            state=None,
            cbsa_code=None,
            cbsa_name=None,
            proposed_zone_id=None,
            current_zone_id=current_zone_id,
            assignment_method="unsupported_zip",
            geographic_validation_status="insufficient_reference_data",
            support_class=classify_support(transaction_count),
            warnings=["ZIP not found in authoritative/documented crosswalk.", "Manual review required."],
            source_name="none",
            source_vintage="none",
        )
    row = match.iloc[0]
    is_multi = bool(row["is_multi_county_zip"])
    warnings = ["Current zone is provisional and not statistically validated."]
    if is_multi:
        warnings.append("ZIP crosses multiple counties; estimate uses primary observed county.")
    assignment_method = "authoritative_zip_multi_county" if is_multi else "authoritative_zip_exact"
    status = (
        GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING.value
        if is_multi
        else GeoValidationStatus.ADMINISTRATIVELY_VALIDATED.value
    )
    return ValidatedZoneAssignment(
        zip_code=normalized_zip,
        county=row["primary_county"],
        state=row["state"],
        cbsa_code=str(row["cbsa_values"]).split(";")[0] if row["cbsa_values"] else None,
        cbsa_name=str(row["cbsa_names"]).split(";")[0] if row["cbsa_names"] else None,
        proposed_zone_id=current_zone_id,
        current_zone_id=current_zone_id,
        assignment_method=assignment_method,
        geographic_validation_status=status,
        support_class=classify_support(transaction_count),
        warnings=warnings,
        source_name=row["source_name"],
        source_vintage=row["source_vintage"],
    )

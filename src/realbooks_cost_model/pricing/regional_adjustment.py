"""Governed geographic adjustments around the Sarasota operational anchor.

Geography selects one scalar only.  It never changes catalog prices, scope
quantities, construction factors, or median-artifact contents.  The underlying
catalog is a St. Louis/Midwest investor prior transferred to Sarasota without
local validation; the anchor is a policy reference, not observed local truth.
"""

from __future__ import annotations

import csv
from datetime import date
import math
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CROSSWALK_PATH = REPOSITORY_ROOT / "data/reference/k5_zip_county_cbsa_crosswalk.csv"
DEFAULT_FLORIDA_ZONES_PATH = REPOSITORY_ROOT / "data/reference/florida_county_pricing_zones.v1.csv"
DEFAULT_FLORIDA_COUNTY_IDENTITY_PATH = (
    REPOSITORY_ROOT / "data/reference/florida_county_identity_2010.csv"
)
DEFAULT_STATE_MULTIPLIERS_PATH = (
    REPOSITORY_ROOT / "data/reference/florida_rebased_state_multipliers.v1.csv"
)

BASELINE_GEOGRAPHY = "Sarasota County, Florida"
BASELINE_PRICE_SOURCE_GEOGRAPHY = "St. Louis / Midwest investor prior"
BASELINE_VALIDATION_STATUS = "unvalidated_geographic_transfer"
BASELINE_VERSION = "regional-pricing-baseline.v1"
CROSSWALK_SCHEMA_VERSION = "prototype-zip-county-resolution.v1"
DEFAULT_CROSSWALK_VERSION = "prototype_static_subset"
FLORIDA_ZONE_VERSION = "florida-county-pricing-zones.v1"
STATE_MULTIPLIER_VERSION = "florida-rebased-state-multipliers.v1"
GEOGRAPHIC_PRECEDENCE_VERSION = "geographic-precedence.v1"
FLORIDA_PRICING_ZONES = {
    "fl_miami_fort_lauderdale": "Miami/Fort Lauderdale",
    "fl_southwest": "Southwest Florida",
    "fl_tampa_bay": "Tampa Bay",
    "fl_orlando_central": "Orlando/Central Florida",
    "fl_jacksonville_northeast": "Jacksonville/Northeast Florida",
    "fl_gainesville_north_central": "Gainesville/North Central Florida",
    "fl_panhandle": "Panhandle",
}


class ZipCountyResolution(BaseModel):
    zip_code: str
    county_fips: str = Field(pattern=r"^\d{5}$")
    county_name: str = Field(min_length=1)
    state_code: str = Field(pattern=r"^[A-Z]{2}$")
    crosswalk_version: str = Field(min_length=1)
    allocation_ratio: float = Field(ge=0, le=1)
    resolution_method: str = Field(
        default="highest_residential_or_address_ratio", min_length=1
    )
    ambiguity_flag: bool

    @field_validator("zip_code", mode="before")
    @classmethod
    def preserve_zip(cls, value: object) -> str:
        return str(value).strip().zfill(5)

    @field_validator("county_fips", mode="before")
    @classmethod
    def preserve_county_fips(cls, value: object) -> str:
        return str(value).strip().zfill(5)

    @field_validator("state_code", mode="before")
    @classmethod
    def normalize_state_code(cls, value: object) -> str:
        return str(value).strip().upper()


class GeographicAdjustment(BaseModel):
    selected_geography: str
    pricing_zone_id: str | None = None
    geography_level: str
    multiplier: float = Field(gt=0)
    source: str
    source_url: str | None = None
    source_year: str
    inflation_adjustment_method: str
    fallback_reason: str | None = None
    baseline_geography: str = BASELINE_GEOGRAPHY
    baseline_price_source_geography: str = BASELINE_PRICE_SOURCE_GEOGRAPHY
    baseline_validation_status: str = BASELINE_VALIDATION_STATUS
    effective_date: date
    version: str
    validation_status: str
    source_index: float | None = Field(default=None, gt=0)
    baseline_index: float | None = Field(default=None, gt=0)
    zip_county: ZipCountyResolution | None = None
    warning: str | None = None

    @model_validator(mode="after")
    def validate_current_florida_zone_identity(self) -> "GeographicAdjustment":
        if self.geography_level != "florida_county_zone":
            return self
        expected_name = FLORIDA_PRICING_ZONES.get(self.pricing_zone_id or "")
        if expected_name != self.selected_geography:
            raise ValueError(
                "Florida county-zone adjustment requires a governed zone ID/name"
            )
        if self.zip_county is None or self.zip_county.state_code != "FL":
            raise ValueError(
                "Florida county-zone adjustment requires resolved Florida county provenance"
            )
        return self


class StateMultiplierRecord(BaseModel):
    """One self-contained, governed state benchmark adjustment."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    state: str = Field(pattern=r"^[A-Z]{2}$")
    multiplier: float = Field(gt=0, allow_inf_nan=False)
    baseline_geography: str
    source: str
    source_url: str
    source_year: str
    inflation_adjustment_method: str
    effective_date: date
    version: str
    validation_status: str
    source_index: float = Field(gt=0, allow_inf_nan=False)
    baseline_index: float = Field(gt=0, allow_inf_nan=False)
    cost_role: str
    eligible_for_training_truth: bool
    notes: str

    @field_validator("eligible_for_training_truth", mode="before")
    @classmethod
    def parse_boolean(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in {"false", "0", "no"}:
            return False
        if normalized in {"true", "1", "yes"}:
            return True
        raise ValueError("eligible_for_training_truth must be a boolean")

    @model_validator(mode="after")
    def validate_governance(self) -> "StateMultiplierRecord":
        if self.baseline_geography != BASELINE_GEOGRAPHY:
            raise ValueError("state multiplier baseline geography must be Sarasota")
        if self.version != STATE_MULTIPLIER_VERSION:
            raise ValueError(f"unsupported state multiplier version {self.version!r}")
        if self.validation_status != "provisional_benchmark_adjustment":
            raise ValueError("state multipliers must remain provisional benchmarks")
        if self.cost_role != "benchmark_prior" or self.eligible_for_training_truth:
            raise ValueError("state multiplier rows cannot be transaction truth")
        if not math.isclose(
            self.multiplier,
            self.source_index / self.baseline_index,
            rel_tol=1e-8,
            abs_tol=1e-8,
        ):
            raise ValueError("state multiplier does not reproduce source/base rebasing")
        return self


class FloridaCountyZoneRecord(BaseModel):
    """One technically reviewed county-to-zone mapping awaiting stakeholder review."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    county_fips: str = Field(pattern=r"^12\d{3}$")
    county_name: str
    state_code: str = Field(pattern=r"^FL$")
    pricing_zone: str
    pricing_zone_id: str
    multiplier: float = Field(gt=0, allow_inf_nan=False)
    baseline_geography: str
    source: str
    effective_date: date
    version: str
    technical_review_status: str
    stakeholder_review_status: str
    technical_review_notes: str
    technical_reviewed_by: str
    technical_reviewed_at: date
    technical_review_decision_id: str

    @model_validator(mode="after")
    def validate_governance(self) -> "FloridaCountyZoneRecord":
        if self.version != FLORIDA_ZONE_VERSION:
            raise ValueError(f"unsupported Florida zone version {self.version!r}")
        if self.technical_review_status != "complete":
            raise ValueError("Florida county assignments must complete technical review")
        if self.stakeholder_review_status != "pending":
            raise ValueError(
                "Florida county assignments must remain stakeholder-review pending"
            )
        if self.baseline_geography != BASELINE_GEOGRAPHY:
            raise ValueError("Florida county zone baseline must be Sarasota")
        expected_name = FLORIDA_PRICING_ZONES.get(self.pricing_zone_id)
        if expected_name is None or expected_name != self.pricing_zone:
            raise ValueError("Florida pricing-zone ID and display name disagree")
        if not math.isclose(self.multiplier, 1.0):
            raise ValueError(
                "Florida county multipliers must remain 1.00 pending local validation"
            )
        if (
            not self.technical_reviewed_by
            or not self.technical_review_decision_id
        ):
            raise ValueError(
                "Florida county assignments require technical-review provenance"
            )
        return self


def resolve_zip_to_county(
    zip_code: str | int,
    *,
    crosswalk_path: str | Path = DEFAULT_CROSSWALK_PATH,
) -> ZipCountyResolution | None:
    """Select the largest ratio for a ZIP while retaining split-ZIP ambiguity."""
    try:
        normalized = normalize_zip_code(zip_code)
    except (TypeError, ValueError):
        return None
    if normalized is None:
        return None
    path = Path(crosswalk_path)
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.DictReader(handle) if str(row.get("zip_code", "")).zfill(5) == normalized]
    if not rows:
        return None
    operational_defaults = [
        row
        for row in rows
        if str(row.get("is_operational_default", "")).strip().lower()
        in {"true", "1", "yes"}
    ]
    if operational_defaults:
        selected = sorted(
            operational_defaults, key=lambda row: str(row.get("county_fips", ""))
        )[0]
        ratio_key = "allocation_ratio"
    elif any(str(row.get("allocation_ratio", "")).strip() for row in rows):
        ratio_key = "allocation_ratio"
        selected = sorted(
            rows,
            key=lambda row: (
                -float(row.get(ratio_key) or 0),
                str(row.get("county_fips", "")),
            ),
        )[0]
    else:
        use_residential = any(float(row.get("res_ratio") or 0) > 0 for row in rows)
        ratio_key = "res_ratio" if use_residential else "tot_ratio"
        if not any(float(row.get(ratio_key) or 0) > 0 for row in rows):
            ratio_key = "address_ratio"
        selected = sorted(
            rows,
            key=lambda row: (
                -float(row.get(ratio_key) or 0),
                str(row.get("county_fips", "")),
            ),
        )[0]
    is_default_subset = path.resolve() == DEFAULT_CROSSWALK_PATH.resolve()
    version = (
        DEFAULT_CROSSWALK_VERSION
        if is_default_subset
        else selected.get("crosswalk_version")
        or selected.get("source_vintage")
        or "unknown"
    )
    return ZipCountyResolution(
        zip_code=normalized,
        county_fips=str(selected["county_fips"]).zfill(5),
        county_name=str(selected.get("county_name") or selected.get("county") or "").removesuffix(" County"),
        state_code=str(selected.get("state_code") or selected.get("state") or "").upper(),
        crosswalk_version=version,
        allocation_ratio=float(selected.get(ratio_key) or 0),
        resolution_method=(
            "prototype_subset_highest_allocation_ratio"
            if is_default_subset
            else str(
                selected.get("resolution_method")
                or "highest_residential_or_address_ratio"
            )
        ),
        ambiguity_flag=(
            len(rows) > 1
            or str(selected.get("ambiguity_flag", "")).lower() == "true"
            or str(selected.get("is_multi_county_zip", "")).lower() == "true"
        ),
    )


def _read_rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_state_multipliers(
    path: str | Path = DEFAULT_STATE_MULTIPLIERS_PATH,
) -> dict[str, StateMultiplierRecord]:
    """Load the complete governed state table and reject duplicate states."""

    records: dict[str, StateMultiplierRecord] = {}
    for row in _read_rows(path):
        record = StateMultiplierRecord.model_validate(row)
        if record.state in records:
            raise ValueError(f"duplicate state multiplier: {record.state}")
        records[record.state] = record
    if not records:
        raise ValueError("state multiplier table cannot be empty")
    return records


def load_florida_county_zones(
    path: str | Path = DEFAULT_FLORIDA_ZONES_PATH,
    identity_path: str | Path = DEFAULT_FLORIDA_COUNTY_IDENTITY_PATH,
) -> dict[str, FloridaCountyZoneRecord]:
    """Load the technically reviewed 67-county table awaiting stakeholder review."""

    records: dict[str, FloridaCountyZoneRecord] = {}
    for row in _read_rows(path):
        record = FloridaCountyZoneRecord.model_validate(row)
        if record.county_fips in records:
            raise ValueError(f"duplicate Florida county FIPS: {record.county_fips}")
        records[record.county_fips] = record
    if len(records) != 67:
        raise ValueError(
            f"Florida county zone table must contain 67 counties; found {len(records)}"
        )
    present_zone_ids = {record.pricing_zone_id for record in records.values()}
    if present_zone_ids != set(FLORIDA_PRICING_ZONES):
        raise ValueError("Florida county zone table must use all seven governed zones")
    identity_rows = _read_rows(identity_path)
    official_identities = {
        str(row["county_fips"]).zfill(5): str(row["county_name"]).strip()
        for row in identity_rows
        if str(row.get("state_code", "")).strip().upper() == "FL"
        and str(row.get("census_geography_vintage", "")).strip() == "2010"
    }
    mapped_identities = {
        fips: record.county_name for fips, record in records.items()
    }
    if mapped_identities != official_identities:
        raise ValueError(
            "Florida county zones must exactly match the pinned 2010 Census identities"
        )
    return records


def _join_warnings(*warnings: str | None) -> str | None:
    """Join distinct warning fragments in a deterministic order."""
    distinct = list(dict.fromkeys(warning for warning in warnings if warning))
    return " ".join(distinct) or None


def resolve_geographic_adjustment(
    *,
    zip_code: str | int | None,
    state: str,
    crosswalk_path: str | Path = DEFAULT_CROSSWALK_PATH,
    florida_zones_path: str | Path = DEFAULT_FLORIDA_ZONES_PATH,
    state_multipliers_path: str | Path = DEFAULT_STATE_MULTIPLIERS_PATH,
) -> GeographicAdjustment:
    """Apply technically reviewed Florida county → state → 1.00 precedence."""
    state_code = state.strip().upper()
    county = resolve_zip_to_county(zip_code, crosswalk_path=crosswalk_path) if zip_code not in (None, "") else None
    state_mismatch = county is not None and county.state_code != state_code
    county_for_result = None if state_mismatch else county
    mismatch_warning = (
        f"ZIP/state mismatch: ZIP resolved to {county.state_code}, but estimate state is {state_code}; "
        "conflicting county metadata was omitted."
        if state_mismatch and county is not None
        else None
    )
    prototype_warning = (
        "County resolution uses the prototype default ZIP subset; coverage is incomplete."
        if county_for_result is not None
        and county_for_result.crosswalk_version == DEFAULT_CROSSWALK_VERSION
        else None
    )

    if state_code == "FL" and county_for_result is not None:
        zone = load_florida_county_zones(florida_zones_path).get(
            county_for_result.county_fips
        )
        if zone is not None:
            return GeographicAdjustment(
                selected_geography=zone.pricing_zone,
                pricing_zone_id=zone.pricing_zone_id,
                geography_level="florida_county_zone",
                multiplier=zone.multiplier,
                source=zone.source,
                effective_date=zone.effective_date,
                source_year="2026", inflation_adjustment_method="none; governed hold at frozen Sarasota baseline",
                version=zone.version,
                validation_status=(
                    "technical_review_complete_stakeholder_review_pending_"
                    "neutral_multiplier"
                ),
                zip_county=county_for_result,
                warning=_join_warnings(
                    prototype_warning,
                    "Florida county-zone mapping passed Codex-assisted technical "
                    "checks; stakeholder approval and local price validation are "
                    "pending, so its multiplier remains 1.00.",
                    "ZIP crosses county boundaries; highest allocation ratio selected."
                    if county_for_result.ambiguity_flag
                    else None,
                ),
            )
    multiplier_rows = load_state_multipliers(state_multipliers_path)
    row = multiplier_rows.get(state_code)
    if row is not None:
        source_index = row.source_index
        baseline_index = row.baseline_index
        return GeographicAdjustment(
            selected_geography=state_code,
            geography_level="state",
            multiplier=row.multiplier,
            source=row.source,
            source_url=row.source_url,
            effective_date=row.effective_date,
            version=row.version,
            source_year=row.source_year,
            inflation_adjustment_method=row.inflation_adjustment_method,
            validation_status=row.validation_status,
            source_index=source_index,
            baseline_index=baseline_index,
            zip_county=county_for_result,
            fallback_reason=(
                "No technically reviewed Florida county zone applies; stakeholder "
                "review remains pending and the Florida state benchmark was used."
                if state_code == "FL"
                else "Property is outside Florida; provisional state benchmark applied."
            ),
            warning=_join_warnings(
                mismatch_warning,
                prototype_warning,
                "State adjustment is provisional and does not imply county-level precision.",
            ),
        )
    reason = (
        "Florida ZIP could not be resolved to a technically reviewed county zone; "
        "stakeholder review remains pending."
        if state_code == "FL"
        else "No supported state multiplier was available."
    )
    return GeographicAdjustment(
        selected_geography="national_default", geography_level="default", multiplier=1.0,
        source="governed_default", effective_date=date(2026, 8, 12), version=GEOGRAPHIC_PRECEDENCE_VERSION,
        source_year="2026", inflation_adjustment_method="none; identity multiplier",
        validation_status="fallback", zip_county=county_for_result, fallback_reason=reason,
        warning=_join_warnings(
            mismatch_warning,
            prototype_warning,
            f"{reason} National/default multiplier 1.00 applied.",
        ),
    )

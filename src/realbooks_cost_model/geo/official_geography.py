"""Official/reference geography resolution utilities."""

from __future__ import annotations

from typing import Any

import pandas as pd

from realbooks_cost_model.geo.geography_schema import OfficialGeography
from realbooks_cost_model.geo.taxonomy import (
    GeoEntityType,
    GeoEvidenceSource,
    GeoPrecision,
    GeoPricingRole,
    GeoValidationStatus,
)
from realbooks_cost_model.geo.zipcodes import normalize_zip_code


def resolve_official_geography(
    zip_code: Any = None,
    geo_reference: pd.DataFrame | None = None,
    latitude: Any = None,
    longitude: Any = None,
    city: str | None = None,
    county: str | None = None,
    state: str | None = None,
    cbsa_code: str | None = None,
    cbsa_name: str | None = None,
    source: GeoEvidenceSource = GeoEvidenceSource.TRANSACTION_RECORD,
) -> OfficialGeography:
    """Resolve official/reference geography from sparse inputs.

    Missing address/coordinate layers are allowed; the MVP can still resolve
    from ZIP and broader reference geography.
    """
    normalized_zip = _zip_or_none(zip_code)
    row = _reference_row(geo_reference, normalized_zip)
    resolved_lat = _first_float(latitude, _row_value(row, "latitude"))
    resolved_lon = _first_float(longitude, _row_value(row, "longitude"))
    resolved_city = _first_text(city, _row_value(row, "city"), _row_value(row, "city_or_place"))
    resolved_county = _first_text(county, _row_value(row, "county_name"), _row_value(row, "county"), _row_value(row, "primary_county"))
    resolved_state = _first_text(
        state, _row_value(row, "state"), _row_value(row, "state_code")
    )
    resolved_cbsa_code = _first_text(cbsa_code, _row_value(row, "cbsa_code"))
    resolved_cbsa_name = _first_text(cbsa_name, _row_value(row, "cbsa_name"))
    precision = _precision(resolved_lat, resolved_lon, normalized_zip, resolved_city, resolved_county, resolved_cbsa_code, resolved_state)
    entity_type = _entity_type(precision)
    validation = (
        GeoValidationStatus.OFFICIAL_REFERENCE.value
        if row is not None
        else GeoValidationStatus.OBSERVED.value
    )
    warnings: list[str] = []
    if normalized_zip is not None and row is None and geo_reference is not None and not geo_reference.empty:
        warnings.append("ZIP not found in official/reference geography.")
    if _first_text(_row_value(row, "geography_kind")) == "census_zcta_approximation":
        warnings.append(
            "Resolved through a Census ZCTA approximation; exact USPS ZIP "
            "membership requires a validated HUD-USPS crosswalk."
        )
    return OfficialGeography(
        input_zip=str(zip_code) if zip_code is not None else None,
        normalized_zip=normalized_zip,
        latitude=resolved_lat,
        longitude=resolved_lon,
        city=resolved_city,
        county=resolved_county,
        state=resolved_state,
        cbsa_code=resolved_cbsa_code,
        cbsa_name=resolved_cbsa_name,
        geo_entity_type=entity_type.value,
        geo_precision=precision.value,
        geo_evidence_source=source.value,
        geo_pricing_role=GeoPricingRole.REFERENCE_GEOGRAPHY.value,
        geo_validation_status=validation,
        source_name=_first_text(_row_value(row, "source_name")),
        source_vintage=_first_text(_row_value(row, "source_vintage")),
        warnings=tuple(warnings),
    )


def _reference_row(geo_reference: pd.DataFrame | None, normalized_zip: str | None) -> pd.Series | None:
    if normalized_zip is None or geo_reference is None or geo_reference.empty or "zip_code" not in geo_reference.columns:
        return None
    reference = geo_reference.copy()
    reference["_normalized_zip"] = reference["zip_code"].map(_zip_or_none)
    rows = reference[reference["_normalized_zip"] == normalized_zip]
    if rows.empty:
        return None
    if "is_operational_default" in rows.columns:
        preferred = rows.loc[rows["is_operational_default"].map(_boolean_value)]
        if not preferred.empty:
            return preferred.sort_values("county_fips", kind="stable").iloc[0]
    if "allocation_ratio" in rows.columns:
        ranked = rows.assign(
            _ratio=pd.to_numeric(rows["allocation_ratio"], errors="coerce").fillna(-1)
        ).sort_values(["_ratio", "county_fips"], ascending=[False, True], kind="stable")
        return ranked.iloc[0]
    return rows.iloc[0]


def _zip_or_none(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None


def _row_value(row: pd.Series | None, column: str) -> Any:
    if row is None or column not in row.index:
        return None
    return row[column]


def _first_text(*values: Any) -> str | None:
    for value in values:
        if value is None or pd.isna(value):
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _first_float(*values: Any) -> float | None:
    for value in values:
        if value is None or pd.isna(value):
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _precision(
    latitude: float | None,
    longitude: float | None,
    zip_code: str | None,
    city: str | None,
    county: str | None,
    cbsa_code: str | None,
    state: str | None,
) -> GeoPrecision:
    if latitude is not None and longitude is not None:
        return GeoPrecision.COORDINATE
    if zip_code:
        return GeoPrecision.ZIP
    if city:
        return GeoPrecision.CITY
    if county:
        return GeoPrecision.COUNTY
    if cbsa_code:
        return GeoPrecision.CBSA
    if state:
        return GeoPrecision.STATE
    return GeoPrecision.UNKNOWN


def _entity_type(precision: GeoPrecision) -> GeoEntityType:
    return {
        GeoPrecision.COORDINATE: GeoEntityType.COORDINATE,
        GeoPrecision.ZIP: GeoEntityType.ZIP,
        GeoPrecision.CITY: GeoEntityType.CITY_PLACE,
        GeoPrecision.COUNTY: GeoEntityType.COUNTY,
        GeoPrecision.CBSA: GeoEntityType.CBSA,
        GeoPrecision.STATE: GeoEntityType.STATE,
    }.get(precision, GeoEntityType.UNKNOWN)


def _boolean_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or pd.isna(value):
        return False
    return str(value).strip().lower() in {"true", "1", "yes"}

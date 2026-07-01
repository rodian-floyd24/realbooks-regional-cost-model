"""Florida parcel context normalization."""

from __future__ import annotations

from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.schemas import ParcelContextRecord


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _float_or_none(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(str(value).replace(",", "").replace("$", ""))


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    return int(float(str(value).replace(",", "")))


def normalize_parcel_row(row: Mapping[str, Any]) -> ParcelContextRecord:
    """Normalize a parcel context row without making it a cost observation."""

    return ParcelContextRecord(
        source_id="fdor_parcels",
        parcel_id=str(_first_present(row, "parcel_id", "parcel", "folio", "strap") or "unknown"),
        county=str(_first_present(row, "county", "county_name")) if _first_present(row, "county", "county_name") else None,
        site_address=str(_first_present(row, "site_address", "address")) if _first_present(row, "site_address", "address") else None,
        land_use_code=str(_first_present(row, "land_use_code", "use_code")) if _first_present(row, "land_use_code", "use_code") else None,
        year_built=_int_or_none(_first_present(row, "year_built", "effective_year_built")),
        living_area=_float_or_none(_first_present(row, "living_area", "heated_area", "sqft")),
        assessed_value=_float_or_none(_first_present(row, "assessed_value", "assessed")),
        just_value=_float_or_none(_first_present(row, "just_value", "market_value")),
        improvement_value=_float_or_none(_first_present(row, "improvement_value", "building_value")),
        geometry_available=bool(_first_present(row, "geometry", "wkt", "latitude")),
        geographic_precision=str(_first_present(row, "geographic_precision", "geo_precision") or "parcel"),
    )

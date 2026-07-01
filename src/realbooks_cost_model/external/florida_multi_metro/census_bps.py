"""Census Building Permits Survey aggregate-context normalization."""

from __future__ import annotations

from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.schemas import AggregatePermitMarketContext


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _int_value(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    return int(float(str(value).replace(",", "")))


def _float_value(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(str(value).replace(",", "").replace("$", ""))


def normalize_bps_row(row: Mapping[str, Any]) -> AggregatePermitMarketContext:
    """Normalize a fixture or downloaded Census BPS aggregate row."""

    return AggregatePermitMarketContext(
        source_id="census_bps",
        year=_int_value(_first_present(row, "year", "YEAR")),
        month=_int_value(_first_present(row, "month", "MONTH"), default=0) or None,
        state=str(_first_present(row, "state", "STATE", "state_name") or "FL"),
        county=str(_first_present(row, "county", "COUNTY")) if _first_present(row, "county", "COUNTY") else None,
        cbsa=str(_first_present(row, "cbsa", "CBSA")) if _first_present(row, "cbsa", "CBSA") else None,
        place=str(_first_present(row, "place", "PLACE")) if _first_present(row, "place", "PLACE") else None,
        units_authorized=_int_value(_first_present(row, "units_authorized", "units", "UNITS")),
        construction_valuation=_float_value(_first_present(row, "construction_valuation", "valuation", "VALUE")),
        structure_type=str(_first_present(row, "structure_type", "building_type", "structure") or "residential"),
        geographic_grain=str(_first_present(row, "geographic_grain", "geo_grain") or "county"),
    )

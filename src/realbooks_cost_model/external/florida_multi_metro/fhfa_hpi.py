"""FHFA HPI demand-pressure index normalization."""

from __future__ import annotations

from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.schemas import DemandPressureIndexRecord


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def normalize_hpi_row(row: Mapping[str, Any], base_hpi: float | None = None) -> DemandPressureIndexRecord:
    """Normalize one FHFA HPI cell as demand-pressure context."""

    hpi_value = float(_first_present(row, "hpi_value", "hpi", "index_nsa", "index_sa"))
    base = base_hpi or hpi_value
    if base <= 0:
        raise ValueError("base_hpi must be positive.")
    return DemandPressureIndexRecord(
        source_id="fhfa_hpi",
        period=str(_first_present(row, "period", "date", "yrqtr", "year_quarter") or ""),
        geographic_grain=str(_first_present(row, "geographic_grain", "geo_type") or "metro"),
        geographic_value=str(_first_present(row, "geographic_value", "metro", "county", "place") or ""),
        hpi_value=hpi_value,
        relative_demand_pressure_index=hpi_value / base,
    )

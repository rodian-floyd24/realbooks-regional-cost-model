"""BLS OEWS labor-cost index normalization."""

from __future__ import annotations

from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.schemas import LaborCostIndexRecord

SUPPORTED_REHAB_OCCUPATIONS = {
    "47-2031": "Carpenters",
    "47-2051": "Cement Masons and Concrete Finishers",
    "47-2061": "Construction Laborers",
    "47-2073": "Operating Engineers and Other Construction Equipment Operators",
    "47-2111": "Electricians",
    "47-2141": "Painters, Construction and Maintenance",
    "47-2152": "Plumbers, Pipefitters, and Steamfitters",
    "47-2181": "Roofers",
    "47-3015": "Helpers--Pipelayers, Plumbers, Pipefitters, and Steamfitters",
    "49-9021": "Heating, Air Conditioning, and Refrigeration Mechanics and Installers",
}


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _float_or_none(value: Any) -> float | None:
    if value in (None, "", "*", "#"):
        return None
    return float(str(value).replace(",", "").replace("$", ""))


def normalize_oews_row(row: Mapping[str, Any], reference_wage: float | None = None) -> LaborCostIndexRecord:
    """Normalize one OEWS metro/occupation wage row."""

    occupation_code = str(_first_present(row, "occupation_code", "occ_code", "OCC_CODE") or "")
    occupation_title = str(
        _first_present(row, "occupation_title", "occ_title", "OCC_TITLE")
        or SUPPORTED_REHAB_OCCUPATIONS.get(occupation_code, "Unknown")
    )
    median_hourly_wage = _float_or_none(_first_present(row, "median_hourly_wage", "h_median", "H_MEDIAN"))
    mean_hourly_wage = _float_or_none(_first_present(row, "mean_hourly_wage", "h_mean", "H_MEAN"))
    wage_for_index = median_hourly_wage or mean_hourly_wage
    if wage_for_index is None:
        raise ValueError("OEWS rows require a median or mean hourly wage.")
    base = reference_wage or wage_for_index
    if base <= 0:
        raise ValueError("reference_wage must be positive.")

    return LaborCostIndexRecord(
        source_id="bls_oews",
        year=int(_first_present(row, "year", "reference_year", "YEAR")),
        metro=str(_first_present(row, "metro", "area_title", "AREA_TITLE") or ""),
        occupation_code=occupation_code,
        occupation_title=occupation_title,
        median_hourly_wage=median_hourly_wage,
        mean_hourly_wage=mean_hourly_wage,
        employment=_float_or_none(_first_present(row, "employment", "tot_emp", "TOT_EMP")),
        relative_labor_cost_index=wage_for_index / base,
    )

"""BLS PPI material/time index normalization."""

from __future__ import annotations

from typing import Any, Mapping

from realbooks_cost_model.external.florida_multi_metro.schemas import MaterialCostIndexRecord


def _first_present(row: Mapping[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def normalize_ppi_row(row: Mapping[str, Any], base_index: float | None = None) -> MaterialCostIndexRecord:
    """Normalize one PPI period into a relative material cost index."""

    index_value = float(_first_present(row, "index_value", "value", "VALUE"))
    base = base_index or index_value
    if base <= 0:
        raise ValueError("base_index must be positive.")
    return MaterialCostIndexRecord(
        source_id="bls_ppi",
        period=str(_first_present(row, "period", "date", "DATE") or ""),
        series_id=str(_first_present(row, "series_id", "SERIES_ID") or ""),
        series_name=str(_first_present(row, "series_name", "item_name", "ITEM_NAME") or ""),
        index_value=index_value,
        relative_material_cost_index=index_value / base,
    )

"""Build the Florida multi-metro external-source support report."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd
from pydantic import BaseModel

from realbooks_cost_model.external.florida_multi_metro.schemas import (
    FloridaMultiMetroCostRole,
    PermitBenchmarkObservation,
    SupportReportRow,
    SupportStatus,
)
from realbooks_cost_model.external.florida_multi_metro.source_registry import get_source, get_sources

DEFAULT_SUPPORT_REPORT_PATH = Path("outputs/reports/florida_multi_metro_support_report.csv")
LABOR_INTENSIVE_REHAB_SCOPES = {
    "bathroom",
    "drywall",
    "electrical",
    "flooring",
    "general_rehab",
    "hvac",
    "kitchen",
    "plumbing",
    "renovation",
    "roofing",
    "windows_doors",
}


def _record_metro(record: BaseModel) -> str:
    return str(getattr(record, "metro", None) or getattr(record, "geographic_value", None) or "statewide_or_national")


def _record_county(record: BaseModel) -> str | None:
    county = getattr(record, "county", None)
    return str(county) if county else None


def _record_dates(record: BaseModel) -> list[date]:
    values: list[date] = []
    for attribute in ("issued_date", "application_date", "final_date"):
        value = getattr(record, attribute, None)
        if isinstance(value, date):
            values.append(value)
    year = getattr(record, "year", None)
    month = getattr(record, "month", None) or 1
    if isinstance(year, int):
        values.append(date(year, int(month), 1))
    period = getattr(record, "period", None)
    if isinstance(period, str) and len(period) >= 4 and period[:4].isdigit():
        if "Q" in period.upper():
            quarter = int(period.upper().split("Q", maxsplit=1)[1][:1])
            values.append(date(int(period[:4]), (quarter - 1) * 3 + 1, 1))
        else:
            month_value = int(period[5:7]) if len(period) >= 7 and period[5:7].isdigit() else 1
            values.append(date(int(period[:4]), month_value, 1))
    return values


def _date_span_months(records: Sequence[PermitBenchmarkObservation]) -> int:
    dates = [value for record in records for value in _record_dates(record)]
    if not dates:
        return 0
    start = min(dates)
    end = max(dates)
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _minimum_support_met(permit_records: Sequence[PermitBenchmarkObservation]) -> bool:
    eligible = [
        record
        for record in permit_records
        if record.residential_flag
        and record.declared_valuation > 0
        and record.normalized_scope_category in LABOR_INTENSIVE_REHAB_SCOPES
    ]
    by_metro: dict[str, int] = defaultdict(int)
    scopes: set[str] = set()
    for record in eligible:
        by_metro[_record_metro(record)] += 1
        scopes.add(record.normalized_scope_category)

    return (
        len(by_metro) >= 3
        and len(eligible) >= 150
        and min(by_metro.values(), default=0) >= 30
        and len(scopes) >= 5
        and _date_span_months(eligible) >= 12
    )


def _source_status(
    source_id: str,
    records: Sequence[BaseModel],
    global_minimum_support_met: bool,
) -> SupportStatus:
    if not records:
        return SupportStatus.NOT_STARTED
    source = get_source(source_id)
    if source.cost_role == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION:
        if global_minimum_support_met:
            return SupportStatus.MEETS_MINIMUM_SUPPORT
        metros = {_record_metro(record) for record in records}
        return (
            SupportStatus.CANDIDATE_MULTI_METRO_SUPPORT
            if len(records) >= 30 and len(metros) >= 2
            else SupportStatus.BENCHMARK_ONLY
        )
    return SupportStatus.CONTEXT_ONLY


def build_support_report(records_by_source: Mapping[str, Sequence[BaseModel]]) -> pd.DataFrame:
    """Build a governed support report from already-normalized source records."""

    permit_records = [
        record
        for records in records_by_source.values()
        for record in records
        if isinstance(record, PermitBenchmarkObservation)
    ]
    global_minimum_support_met = _minimum_support_met(permit_records)
    rows: list[SupportReportRow] = []

    for source in get_sources():
        records = list(records_by_source.get(source.source_id, ()))
        grouped: dict[tuple[str, str | None], list[BaseModel]] = defaultdict(list)
        if records:
            for record in records:
                grouped[(_record_metro(record), _record_county(record))].append(record)
        else:
            grouped[("not_available", None)] = []

        for (metro, county), group in grouped.items():
            dates = [value for record in group for value in _record_dates(record)]
            scopes = {
                str(getattr(record, "normalized_scope_category"))
                for record in group
                if getattr(record, "normalized_scope_category", None)
            }
            rows.append(
                SupportReportRow(
                    metro=metro,
                    county=county,
                    source_id=source.source_id,
                    source_name=source.source_name,
                    cost_role=source.cost_role,
                    row_count=len(group),
                    distinct_scope_count=len(scopes),
                    date_min=min(dates) if dates else None,
                    date_max=max(dates) if dates else None,
                    has_declared_valuation=any(hasattr(record, "declared_valuation") for record in group),
                    has_property_context=source.cost_role == FloridaMultiMetroCostRole.PROPERTY_CONTEXT and bool(group),
                    has_labor_index=source.cost_role == FloridaMultiMetroCostRole.LABOR_COST_INDEX and bool(group),
                    has_material_index=source.cost_role == FloridaMultiMetroCostRole.MATERIAL_TIME_INDEX and bool(group),
                    has_demand_index=source.cost_role == FloridaMultiMetroCostRole.DEMAND_PRESSURE_INDEX and bool(group),
                    training_observation_eligible_count=sum(
                        1 for record in group if getattr(record, "training_observation_eligible", False)
                    ),
                    benchmark_observation_count=sum(
                        1
                        for record in group
                        if getattr(record, "cost_role", None)
                        == FloridaMultiMetroCostRole.EXTERNAL_BENCHMARK_OBSERVATION
                    ),
                    support_status=_source_status(source.source_id, records, global_minimum_support_met),
                    limitations="; ".join(source.known_limitations),
                )
            )

    return pd.DataFrame([row.model_dump(mode="json") for row in rows])


def write_support_report(
    report: pd.DataFrame,
    output_path: str | Path = DEFAULT_SUPPORT_REPORT_PATH,
) -> Path:
    """Write a support report CSV under the repo's generated-output tree."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(path, index=False)
    return path

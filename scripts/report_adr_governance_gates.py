#!/usr/bin/env python3
"""Recompute ADR governance gates from existing local snapshots, read-only.

The command writes nothing. Missing inputs produce ``NOT_COMPUTABLE`` instead
of a fabricated pass or failure.

Run: ``PYTHONPATH=src python scripts/report_adr_governance_gates.py``
"""

from __future__ import annotations

import ast
import hashlib
from datetime import date
from pathlib import Path

import pandas as pd

from realbooks_cost_model.evaluation.stage6_interaction import LABOR_INTENSIVE_SCOPES
from realbooks_cost_model.external.florida_multi_metro.build_support_report import (
    LABOR_INTENSIVE_REHAB_SCOPES,
    _date_span_months,
    _minimum_support_met,
)
from realbooks_cost_model.external.florida_multi_metro.schemas import (
    PermitBenchmarkObservation,
)


COMMAND = "PYTHONPATH=src python scripts/report_adr_governance_gates.py"
REAL_TRANSACTION_SOURCES = {
    "internal_realbooks",
    "live_transaction",
    "realbooks_transaction",
}
TRANSACTION_PATH = Path("data/processed/k5_canonical_transactions.csv")
PERMIT_PATHS = tuple(
    Path(f"data/external/florida_multi_metro/normalized_{source}_permits.csv")
    for source in ("orlando", "miami", "st_petersburg")
)


def _snapshot(paths: tuple[Path, ...]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return f"{date.today().isoformat()}/sha256:{digest.hexdigest()}"


def _metro_key(values: pd.Series) -> pd.Series:
    return values.fillna("NOT_RECORDED").astype(str).str.replace(r",.*$", "", regex=True)


def _format_counts(numerators: pd.Series, denominators: pd.Series) -> str:
    return ";".join(
        f"{metro}={int(numerators.get(metro, 0))}/{int(total)}"
        for metro, total in denominators.sort_index().items()
    )


def _identifiability_record() -> str:
    criterion = "at least 150 qualified labor-intensive real-transaction rows in each of at least 3 distinct Florida metros"
    if not TRANSACTION_PATH.is_file():
        return (
            "GATE_RECOMPUTED: gate=adr_0006_real_transaction_identifiability "
            f'criterion="{criterion}" snapshot=MISSING metro_counts=NOT_COMPUTABLE '
            f'command="{COMMAND}" verdict=NOT_COMPUTABLE'
        )

    frame = pd.read_csv(TRANSACTION_PATH, dtype={"zip_code": str})
    real = frame[frame["source_type"].astype(str).str.lower().isin(REAL_TRANSACTION_SOURCES)].copy()
    real["metro_key"] = _metro_key(real["metro_area"])
    qualified = real[real["service_category"].astype(str).isin(LABOR_INTENSIVE_SCOPES)]
    totals = real.groupby("metro_key").size()
    qualified_counts = qualified.groupby("metro_key").size()
    qualifying_metros = int((qualified_counts >= 150).sum())
    verdict = "MET" if qualifying_metros >= 3 else "NOT_MET"
    return (
        "GATE_RECOMPUTED: gate=adr_0006_real_transaction_identifiability "
        f'criterion="{criterion}" snapshot={_snapshot((TRANSACTION_PATH,))} '
        f'metro_counts="{_format_counts(qualified_counts, totals)}" '
        f'command="{COMMAND}" verdict={verdict}'
    )


def _revive_permit_row(row: dict[str, object]) -> PermitBenchmarkObservation:
    values: dict[str, object] = {}
    for field in PermitBenchmarkObservation.model_fields:
        if field not in row:
            continue
        value = row[field]
        if isinstance(value, float) and pd.isna(value):
            value = None
        elif field == "limitations" and isinstance(value, str):
            value = tuple(ast.literal_eval(value))
        elif field in {"parcel_id", "permit_number"} and value is not None:
            value = str(value)
        values[field] = value
    return PermitBenchmarkObservation(**values)


def _support_record() -> str:
    criterion = "at least 3 metros; at least 150 qualifying residential rehab-like permit benchmarks total; at least 30 per metro; at least 5 scopes; at least 12 months"
    if not all(path.is_file() for path in PERMIT_PATHS):
        return (
            "GATE_RECOMPUTED: gate=multi_metro_permit_benchmark_support "
            f'criterion="{criterion}" snapshot=MISSING metro_counts=NOT_COMPUTABLE '
            f'command="{COMMAND}" verdict=NOT_COMPUTABLE'
        )

    records = [
        _revive_permit_row(row)
        for path in PERMIT_PATHS
        for row in pd.read_csv(path).to_dict(orient="records")
    ]
    qualified = [
        record
        for record in records
        if record.residential_flag
        and record.declared_valuation > 0
        and record.normalized_scope_category in LABOR_INTENSIVE_REHAB_SCOPES
    ]
    totals = pd.Series([record.metro or "NOT_RECORDED" for record in records]).value_counts()
    qualified_counts = pd.Series(
        [record.metro or "NOT_RECORDED" for record in qualified]
    ).value_counts()
    scope_count = len({record.normalized_scope_category for record in qualified})
    month_span = _date_span_months(qualified)
    verdict = "MET" if _minimum_support_met(records) else "NOT_MET"
    return (
        "GATE_RECOMPUTED: gate=multi_metro_permit_benchmark_support "
        f'criterion="{criterion}" snapshot={_snapshot(PERMIT_PATHS)} '
        f'metro_counts="{_format_counts(qualified_counts, totals)}" '
        f'scope_count={scope_count} month_span={month_span} '
        f'command="{COMMAND}" verdict={verdict}'
    )


def main() -> int:
    print(_identifiability_record())
    print(_support_record())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

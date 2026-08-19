"""Deterministic reporting calculations for approved Insurance costbook rows.

This implements RealBooks' approved costbook methodology.  It does not provide
legal or tax advice, choose a depreciation class, or infer geography.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


REPORTING_CALCULATION_VERSION = "insurance-costbook-reporting.v1"
REPORTING_ROUNDING_POLICY_VERSION = "usd-cent-half-up.v1"
AUTHORIZED_TRAINING_ROLE = "authoritative_costbook_training_truth"
AUTHORIZED_REPORTING_ROLE = "authoritative_reporting_costbook"
AUTHORIZED_COSTBOOK_AUTHORITY = "RealBooks_Aaron"
CENT = Decimal("0.01")

REQUIRED_REPORTING_FIELDS = frozenset(
    {
        "source_record_id",
        "source_file_sha256",
        "source_sheet",
        "source_excel_row",
        "source_role",
        "reporting_source_role",
        "authority",
        "effective_period",
        "costbook_version",
        "reporting_eligible",
        "category_raw",
        "description_raw",
        "scope_id",
        "work_action",
        "adjustment_semantic",
        "normalized_unit",
        "material_cost_per_unit",
        "labor_cost_per_unit",
        "equipment_cost_per_unit",
        "lump_sum_cost",
        "currency",
        "geography_precision",
    }
)


class ReportingSafetyError(ValueError):
    """Raised when a reporting request violates lineage or policy controls."""


def _decimal(value: object, *, field: str) -> Decimal:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        raise ReportingSafetyError(f"{field} is required")
    text = str(value).strip()
    if not text:
        raise ReportingSafetyError(f"{field} is required")
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ReportingSafetyError(f"{field} is not a decimal: {value!r}") from exc
    if not result.is_finite():
        raise ReportingSafetyError(f"{field} must be finite")
    return result


def _optional_decimal(value: object, *, field: str) -> Decimal | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if not str(value).strip():
        return None
    return _decimal(value, field=field)


def _as_bool(value: object, *, field: str) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise ReportingSafetyError(f"{field} must be a boolean")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ReportingRequest:
    """Exact source-row request; no hierarchy or temporal fallback is allowed."""

    source_record_id: str
    quantity: Decimal
    report_period: str
    costbook_version: str
    expected_unit: str | None = None
    expected_scope_id: str | None = None
    geographic_multiplier: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.source_record_id.strip():
            raise ReportingSafetyError("source_record_id is required")
        if self.quantity <= 0 or not self.quantity.is_finite():
            raise ReportingSafetyError("quantity must be finite and greater than zero")
        if not self.report_period.strip() or not self.costbook_version.strip():
            raise ReportingSafetyError("report_period and costbook_version are required")
        if self.geographic_multiplier is not None:
            raise ReportingSafetyError(
                "geographic multipliers are not authorized for Insurance costbook reporting"
            )


@dataclass(frozen=True)
class ReportingComponent:
    component: str
    unit_amount: Decimal | None
    extended_amount: Decimal

    def as_dict(self) -> dict[str, str | None]:
        return {
            "component": self.component,
            "unit_amount": None if self.unit_amount is None else format(self.unit_amount, "f"),
            "extended_amount": format(self.extended_amount, ".2f"),
        }


@dataclass(frozen=True)
class ReportingResult:
    report_period: str
    costbook_version: str
    source_record_id: str
    scope_id: str | None
    work_action: str
    adjustment_semantic: str
    normalized_unit: str
    quantity: Decimal
    unit_cost: Decimal
    reported_amount: Decimal
    components: tuple[ReportingComponent, ...]
    lineage: Mapping[str, object]
    calculation_version: str = REPORTING_CALCULATION_VERSION
    rounding_policy_version: str = REPORTING_ROUNDING_POLICY_VERSION
    methodology_notice: str = (
        "RealBooks-approved costbook calculation; not legal or tax advice."
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "calculation_version": self.calculation_version,
            "adjustment_semantic": self.adjustment_semantic,
            "components": [component.as_dict() for component in self.components],
            "costbook_version": self.costbook_version,
            "lineage": dict(self.lineage),
            "methodology_notice": self.methodology_notice,
            "normalized_unit": self.normalized_unit,
            "quantity": format(self.quantity, "f"),
            "report_period": self.report_period,
            "reported_amount": format(self.reported_amount, ".2f"),
            "rounding_policy_version": self.rounding_policy_version,
            "scope_id": self.scope_id,
            "source_record_id": self.source_record_id,
            "unit_cost": format(self.unit_cost, ".2f"),
            "work_action": self.work_action,
        }


def select_reporting_row(frame: pd.DataFrame, request: ReportingRequest) -> dict[str, object]:
    """Select exactly one approved row at the requested costbook period/version."""

    missing = REQUIRED_REPORTING_FIELDS.difference(frame.columns)
    if missing:
        raise ReportingSafetyError(f"reporting table missing columns: {sorted(missing)}")
    if frame["source_role"].astype(str).str.lower().str.contains("synthetic").any():
        raise ReportingSafetyError("synthetic fallback is forbidden for reporting")

    match = frame.loc[frame["source_record_id"].astype(str).eq(request.source_record_id)].copy()
    if match.empty:
        raise ReportingSafetyError(f"source record not found: {request.source_record_id}")
    if len(match) != 1:
        raise ReportingSafetyError(f"source record is not unique: {request.source_record_id}")
    row = match.iloc[0].to_dict()
    if str(row["source_role"]) != AUTHORIZED_TRAINING_ROLE:
        raise ReportingSafetyError("row does not have the authorized training source role")
    if str(row["reporting_source_role"]) != AUTHORIZED_REPORTING_ROLE:
        raise ReportingSafetyError("row does not have the authorized reporting source role")
    if str(row["authority"]) != AUTHORIZED_COSTBOOK_AUTHORITY:
        raise ReportingSafetyError("row authority is not RealBooks_Aaron")
    if not _as_bool(row["reporting_eligible"], field="reporting_eligible"):
        raise ReportingSafetyError("row is not reporting eligible")
    if str(row["effective_period"]) != request.report_period:
        raise ReportingSafetyError(
            "no exact report-period match; temporal fallback is prohibited"
        )
    if str(row["costbook_version"]) != request.costbook_version:
        raise ReportingSafetyError("requested costbook version does not match the source row")
    if str(row["currency"]).upper() != "USD":
        raise ReportingSafetyError("reporting v1 supports only explicitly recorded USD rows")
    if str(row["geography_precision"]).lower() != "unknown":
        raise ReportingSafetyError("Insurance reporting rows must not carry invented geography")
    if request.expected_unit is not None and str(row["normalized_unit"]) != request.expected_unit:
        raise ReportingSafetyError("requested unit conflicts with the approved source row")
    if request.expected_scope_id is not None and str(row["scope_id"]) != request.expected_scope_id:
        raise ReportingSafetyError("requested scope conflicts with the approved source row")
    return row


def calculate_reporting_value(
    frame: pd.DataFrame,
    request: ReportingRequest,
) -> ReportingResult:
    """Calculate one traceable extended value with exact Decimal arithmetic."""

    row = select_reporting_row(frame, request)
    unit_cost = _decimal(row["lump_sum_cost"], field="lump_sum_cost")
    reported = _money(unit_cost * request.quantity)

    component_units: list[tuple[str, Decimal]] = []
    for component, field in (
        ("material", "material_cost_per_unit"),
        ("labor", "labor_cost_per_unit"),
        ("equipment", "equipment_cost_per_unit"),
    ):
        amount = _optional_decimal(row[field], field=field)
        if amount is not None:
            component_units.append((component, amount))

    components: list[ReportingComponent] = []
    if component_units:
        for component, amount in component_units:
            components.append(
                ReportingComponent(
                    component=component,
                    unit_amount=amount,
                    extended_amount=_money(amount * request.quantity),
                )
            )
        component_total = sum(
            (component.extended_amount for component in components), Decimal("0.00")
        )
        rounding_adjustment = reported - component_total
        if rounding_adjustment != Decimal("0.00"):
            components.append(
                ReportingComponent(
                    component="source_component_reconciliation_adjustment",
                    unit_amount=unit_cost
                    - sum((amount for _, amount in component_units), Decimal("0")),
                    extended_amount=rounding_adjustment,
                )
            )
    else:
        components.append(
            ReportingComponent(
                component="lump_sum_soft_cost",
                unit_amount=unit_cost,
                extended_amount=reported,
            )
        )

    reconciled = sum(
        (component.extended_amount for component in components), Decimal("0.00")
    )
    if reconciled != reported:
        raise ReportingSafetyError(
            f"report components do not reconcile: {reconciled} != {reported}"
        )

    lineage_payload = {
        "authority": str(row["authority"]),
        "calculation_version": REPORTING_CALCULATION_VERSION,
        "costbook_version": request.costbook_version,
        "reporting_source_role": str(row["reporting_source_role"]),
        "source_excel_row": int(row["source_excel_row"]),
        "source_file_sha256": str(row["source_file_sha256"]),
        "source_record_id": str(row["source_record_id"]),
        "source_role": str(row["source_role"]),
        "source_sheet": str(row["source_sheet"]),
    }
    lineage_id = hashlib.sha256(
        json.dumps(lineage_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    lineage = {
        **lineage_payload,
        "lineage_id": f"report_lineage_{lineage_id[:24]}",
    }

    scope = row["scope_id"]
    scope_id = None if scope is None or (isinstance(scope, float) and pd.isna(scope)) or not str(scope).strip() else str(scope)
    return ReportingResult(
        report_period=request.report_period,
        costbook_version=request.costbook_version,
        source_record_id=request.source_record_id,
        scope_id=scope_id,
        work_action=str(row["work_action"]),
        adjustment_semantic=str(row["adjustment_semantic"]),
        normalized_unit=str(row["normalized_unit"]),
        quantity=request.quantity,
        unit_cost=_money(unit_cost),
        reported_amount=reported,
        components=tuple(components),
        lineage=lineage,
    )


def serialize_reporting_result(result: ReportingResult) -> str:
    """Return a byte-stable, newline-terminated JSON representation."""

    return json.dumps(result.as_dict(), indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def write_reporting_result(result: ReportingResult, path: str | Path) -> None:
    """Write one deterministic result; callers choose an access-controlled path."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(serialize_reporting_result(result), encoding="utf-8")

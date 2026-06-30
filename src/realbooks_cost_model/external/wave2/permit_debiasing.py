"""Debiasing adapter for county permit declared valuations (Wave 2).

Declared permit valuations are systematically biased relative to actual rehab
cost (under-reporting to reduce fees, permitted-work skew). This adapter learns
a transparent multiplicative correction from matched
``(declared, receipt-derived actual)`` pairs and applies it to declared
valuations, promoting them to *weak* observations.

Design choices, all deliberately simple and auditable:

- The correction is the **median** ratio ``actual / declared`` (robust to
  outliers), computed globally and, where support allows, per work-class
  stratum.
- A stratum below ``min_support`` falls back to the global factor, and the
  fallback is recorded explicitly on every observation (never silent).
- A bias-adjusted observation is emitted with ``cost_role =
  weak_observed_project_cost`` and ``bias_adjusted=True`` so the standard
  guardrails admit it (still subject to the documented promotion gates).
  ``bias_adjusted`` asserts only that the correction was applied; it does not
  claim the result is unbiased.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from realbooks_cost_model.external.source_provenance import CostRole

DEFAULT_MIN_STRATUM_SUPPORT = 5
_GLOBAL_STRATUM = "__global__"


@dataclass(frozen=True)
class PermitDebiasingModel:
    """A fitted, transparent declared-to-actual correction."""

    global_factor: float
    stratum_factors: Mapping[str, float]
    stratum_support: Mapping[str, int]
    min_support: int
    stratum_key: str
    n_pairs: int
    method: str = "median_actual_over_declared"

    def factor_for(self, stratum: str | None) -> tuple[float, bool]:
        """Return ``(factor, used_global_fallback)`` for a stratum."""
        if stratum is not None and stratum in self.stratum_factors:
            return self.stratum_factors[stratum], False
        return self.global_factor, True


@dataclass
class BiasAdjustedPermitObservation:
    """A declared valuation bias-corrected into a weak observed project cost.

    ``bias_adjusted=True`` records that the median correction was applied; it
    does not claim the result is unbiased.
    """

    adjusted_cost: float
    declared_valuation: float
    adjustment_factor: float
    stratum: str | None
    used_global_fallback: bool
    permit_id: str | None = None
    source_id: str = "county_building_permits"
    cost_role: CostRole = CostRole.WEAK_OBSERVED_PROJECT_COST
    bias_adjusted: bool = True
    method: str = "median_actual_over_declared"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "adjusted_cost": self.adjusted_cost,
            "declared_valuation": self.declared_valuation,
            "adjustment_factor": self.adjustment_factor,
            "stratum": self.stratum,
            "used_global_fallback": self.used_global_fallback,
            "permit_id": self.permit_id,
            "source_id": self.source_id,
            "cost_role": self.cost_role.value,
            "bias_adjusted": self.bias_adjusted,
            "method": self.method,
            "warnings": list(self.warnings),
        }


def fit_permit_debiasing(
    pairs: Iterable[Mapping[str, Any]],
    *,
    min_support: int = DEFAULT_MIN_STRATUM_SUPPORT,
    stratum_key: str = "work_class",
) -> PermitDebiasingModel:
    """Fit a declared->actual correction from matched pairs.

    Each pair must provide a positive ``declared_valuation`` and a non-negative
    ``actual_cost`` (receipt-derived). Optional ``stratum_key`` groups pairs for
    per-stratum factors. Raises ``ValueError`` if no usable pairs are supplied.
    """
    global_ratios: list[float] = []
    stratum_ratios: dict[str, list[float]] = {}

    for index, pair in enumerate(pairs):
        declared = _require_positive(pair.get("declared_valuation"), "declared_valuation", index)
        actual = _require_nonnegative(pair.get("actual_cost"), "actual_cost", index)
        ratio = actual / declared
        global_ratios.append(ratio)
        stratum = pair.get(stratum_key)
        if stratum is not None:
            stratum_ratios.setdefault(str(stratum), []).append(ratio)

    if not global_ratios:
        raise ValueError("At least one matched (declared, actual) pair is required.")

    global_factor = float(median(global_ratios))
    stratum_factors: dict[str, float] = {}
    stratum_support: dict[str, int] = {_GLOBAL_STRATUM: len(global_ratios)}
    for stratum, ratios in stratum_ratios.items():
        stratum_support[stratum] = len(ratios)
        if len(ratios) >= min_support:
            stratum_factors[stratum] = float(median(ratios))

    return PermitDebiasingModel(
        global_factor=global_factor,
        stratum_factors=stratum_factors,
        stratum_support=stratum_support,
        min_support=min_support,
        stratum_key=stratum_key,
        n_pairs=len(global_ratios),
    )


def apply_permit_debiasing(
    record: Mapping[str, Any],
    model: PermitDebiasingModel,
) -> BiasAdjustedPermitObservation:
    """Apply a fitted model to one permit record (mapping or schema dump)."""
    declared = _require_positive(record.get("declared_valuation"), "declared_valuation", 0)
    stratum_raw = record.get(model.stratum_key)
    stratum = None if stratum_raw is None else str(stratum_raw)
    factor, used_fallback = model.factor_for(stratum)

    warnings: list[str] = []
    if used_fallback:
        warnings.append(
            f"No calibrated factor for stratum {stratum!r}; used global fallback "
            f"factor {factor:.4f}."
        )

    return BiasAdjustedPermitObservation(
        adjusted_cost=declared * factor,
        declared_valuation=declared,
        adjustment_factor=factor,
        stratum=stratum,
        used_global_fallback=used_fallback,
        permit_id=record.get("permit_id"),
        source_id=record.get("source_id", "county_building_permits"),
        method=model.method,
        warnings=warnings,
    )


def debias_permit_records(
    records: Iterable[Mapping[str, Any]],
    model: PermitDebiasingModel,
) -> list[BiasAdjustedPermitObservation]:
    """Apply a fitted model to many permit records."""
    return [apply_permit_debiasing(record, model) for record in records]


def _require_positive(value: Any, field_name: str, index: int) -> float:
    number = _require_number(value, field_name, index)
    if number <= 0:
        raise ValueError(f"{field_name} must be positive (pair {index}).")
    return number


def _require_nonnegative(value: Any, field_name: str, index: int) -> float:
    number = _require_number(value, field_name, index)
    if number < 0:
        raise ValueError(f"{field_name} cannot be negative (pair {index}).")
    return number


def _require_number(value: Any, field_name: str, index: int) -> float:
    if value is None:
        raise ValueError(f"{field_name} is required (pair {index}).")
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean (pair {index}).")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be numeric (pair {index}).") from exc

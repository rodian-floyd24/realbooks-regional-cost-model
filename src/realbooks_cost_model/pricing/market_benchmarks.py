"""Governed public-market guardrails for property scope allowances.

These records are benchmark priors, never observed RealBooks transactions and
never automatic replacements for the investor-delivery catalog.  Comparisons
are intentionally limited to rows with matching controlled scope and units.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Mapping

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MARKET_BENCHMARK_PATH = (
    REPOSITORY_ROOT / "data/reference/rehab_scope_market_benchmarks.v1.csv"
)
DEFAULT_STATE_INDEX_PATH = (
    REPOSITORY_ROOT / "data/reference/cost_to_renovate_state_multiplier_priors.csv"
)
MARKET_BENCHMARK_VERSION = "rehab-scope-market-benchmarks.v1"
MARKET_COMPARISON_POLICY_VERSION = "public-market-guardrail.v1"


class ScopeMarketBenchmark(BaseModel):
    """One source-stamped, unit-comparable public-market range."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    benchmark_version: str
    scope_id: str
    benchmark_name: str
    low_unit_cost: float = Field(ge=0, allow_inf_nan=False)
    central_unit_cost: float = Field(ge=0, allow_inf_nan=False)
    high_unit_cost: float = Field(ge=0, allow_inf_nan=False)
    central_method: str
    basis_quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    baseline_geography: str
    source_name: str
    source_url: HttpUrl
    source_year: int = Field(ge=2000, le=2200)
    retrieval_date: date
    inflation_adjustment_method: str
    validation_status: str
    cost_role: str
    eligible_for_training_truth: bool
    comparability_notes: str

    @field_validator("eligible_for_training_truth", mode="before")
    @classmethod
    def parse_training_flag(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in {"false", "0", "no"}:
            return False
        if normalized in {"true", "1", "yes"}:
            return True
        raise ValueError("eligible_for_training_truth must be a boolean")

    @model_validator(mode="after")
    def protect_benchmark_role(self) -> "ScopeMarketBenchmark":
        if not self.low_unit_cost <= self.central_unit_cost <= self.high_unit_cost:
            raise ValueError("benchmark costs must satisfy low <= central <= high")
        if self.cost_role != "benchmark_prior":
            raise ValueError("public market references must retain benchmark_prior role")
        if self.eligible_for_training_truth:
            raise ValueError("public market references cannot be training truth")
        if self.benchmark_version != MARKET_BENCHMARK_VERSION:
            raise ValueError(
                f"unsupported benchmark version {self.benchmark_version!r}"
            )
        return self


@dataclass(frozen=True)
class MarketBenchmarkCatalog:
    """Validated benchmark rows keyed by controlled scope identifier."""

    version: str
    entries: Mapping[str, ScopeMarketBenchmark]
    source_path: Path

    def get(self, scope_id: str) -> ScopeMarketBenchmark | None:
        return self.entries.get(scope_id)


class MarketBenchmarkComparison(BaseModel):
    """A comparable market range kept separate from the calculated allowance."""

    policy_version: str = MARKET_COMPARISON_POLICY_VERSION
    benchmark_version: str
    benchmark_name: str
    central_method: str
    scope_id: str
    unit: str
    estimate_amount: float = Field(ge=0, allow_inf_nan=False)
    market_low: float = Field(ge=0, allow_inf_nan=False)
    market_central: float = Field(ge=0, allow_inf_nan=False)
    market_high: float = Field(ge=0, allow_inf_nan=False)
    position: str
    nearest_bound_gap: float = Field(ge=0, allow_inf_nan=False)
    nearest_bound_gap_pct: float | None = None
    market_geography_factor: float = Field(gt=0, allow_inf_nan=False)
    market_geography_factor_source: str
    baseline_geography: str
    source_name: str
    source_url: str
    source_year: int
    retrieval_date: date
    inflation_adjustment_method: str
    validation_status: str
    cost_role: str = "benchmark_prior"
    comparability_notes: str


class MarketReferenceSummary(BaseModel):
    """Property-level coverage and range for only the comparable scope subset."""

    policy_version: str = MARKET_COMPARISON_POLICY_VERSION
    benchmark_version: str = MARKET_BENCHMARK_VERSION
    covered_line_count: int = Field(ge=0)
    total_line_count: int = Field(ge=0)
    coverage_rate: float = Field(ge=0, le=1)
    covered_estimate_subtotal: float = Field(ge=0, allow_inf_nan=False)
    market_low: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    market_central: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    market_high: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    below_market_line_count: int = Field(ge=0)
    within_market_line_count: int = Field(ge=0)
    above_market_line_count: int = Field(ge=0)
    missing_scope_ids: list[str] = Field(default_factory=list)
    complete: bool
    disclaimer: str = (
        "Public homeowner-market benchmarks are provisional guardrails, not "
        "locally validated prices or observed RealBooks transaction truth."
    )


def load_market_benchmarks(
    path: str | Path = DEFAULT_MARKET_BENCHMARK_PATH,
) -> MarketBenchmarkCatalog:
    """Load the manually reviewed reference table and reject silent drift."""

    source = Path(path)
    with source.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("market benchmark table cannot be empty")
    entries: dict[str, ScopeMarketBenchmark] = {}
    for raw in rows:
        benchmark = ScopeMarketBenchmark.model_validate(raw)
        if benchmark.scope_id in entries:
            raise ValueError(f"duplicate market benchmark scope_id: {benchmark.scope_id}")
        entries[benchmark.scope_id] = benchmark
    return MarketBenchmarkCatalog(
        version=MARKET_BENCHMARK_VERSION,
        entries=entries,
        source_path=source,
    )


def load_national_relative_state_indices(
    path: str | Path = DEFAULT_STATE_INDEX_PATH,
) -> dict[str, float]:
    """Return source-native state indices relative to its national baseline."""

    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    indices: dict[str, float] = {}
    for row in rows:
        state = str(row.get("state", "")).strip().upper()
        value = float(row.get("state_multiplier") or 0)
        if state and value > 0:
            indices[state] = value
    return indices


def compare_with_market_benchmark(
    *,
    benchmark: ScopeMarketBenchmark | None,
    quantity: float,
    unit: str,
    estimate_amount: float,
    state: str,
    state_indices: Mapping[str, float],
) -> MarketBenchmarkComparison | None:
    """Compare without allowing a public benchmark to mutate the estimate."""

    if benchmark is None or benchmark.unit != unit:
        return None
    state_code = state.strip().upper()
    national_baseline = "national" in benchmark.baseline_geography.lower()
    market_factor = state_indices.get(state_code, 1.0) if national_baseline else 1.0
    factor_source = (
        "CostToRenovate national-relative state benchmark index"
        if national_baseline and state_code in state_indices
        else "identity; no supported benchmark geography adjustment"
    )
    scale = quantity / benchmark.basis_quantity
    low = benchmark.low_unit_cost * scale * market_factor
    central = benchmark.central_unit_cost * scale * market_factor
    high = benchmark.high_unit_cost * scale * market_factor
    if estimate_amount < low:
        position = "below_market_range"
        gap = low - estimate_amount
        denominator = low
    elif estimate_amount > high:
        position = "above_market_range"
        gap = estimate_amount - high
        denominator = high
    else:
        position = "within_market_range"
        gap = 0.0
        denominator = central
    return MarketBenchmarkComparison(
        benchmark_version=benchmark.benchmark_version,
        benchmark_name=benchmark.benchmark_name,
        central_method=benchmark.central_method,
        scope_id=benchmark.scope_id,
        unit=unit,
        estimate_amount=estimate_amount,
        market_low=low,
        market_central=central,
        market_high=high,
        position=position,
        nearest_bound_gap=gap,
        nearest_bound_gap_pct=(gap / denominator if denominator > 0 else None),
        market_geography_factor=market_factor,
        market_geography_factor_source=factor_source,
        baseline_geography=benchmark.baseline_geography,
        source_name=benchmark.source_name,
        source_url=str(benchmark.source_url),
        source_year=benchmark.source_year,
        retrieval_date=benchmark.retrieval_date,
        inflation_adjustment_method=benchmark.inflation_adjustment_method,
        validation_status=benchmark.validation_status,
        comparability_notes=benchmark.comparability_notes,
    )


def summarize_market_references(
    comparisons: list[MarketBenchmarkComparison | None],
    *,
    scope_ids: list[str],
) -> MarketReferenceSummary:
    """Aggregate only covered rows and label incomplete coverage explicitly."""

    covered = [comparison for comparison in comparisons if comparison is not None]
    missing = [
        scope_id
        for scope_id, comparison in zip(scope_ids, comparisons, strict=True)
        if comparison is None
    ]
    total = len(comparisons)
    return MarketReferenceSummary(
        covered_line_count=len(covered),
        total_line_count=total,
        coverage_rate=(len(covered) / total if total else 0.0),
        covered_estimate_subtotal=sum(item.estimate_amount for item in covered),
        market_low=sum(item.market_low for item in covered) if covered else None,
        market_central=sum(item.market_central for item in covered) if covered else None,
        market_high=sum(item.market_high for item in covered) if covered else None,
        below_market_line_count=sum(
            item.position == "below_market_range" for item in covered
        ),
        within_market_line_count=sum(
            item.position == "within_market_range" for item in covered
        ),
        above_market_line_count=sum(
            item.position == "above_market_range" for item in covered
        ),
        missing_scope_ids=list(dict.fromkeys(missing)),
        complete=bool(covered) and not missing,
    )

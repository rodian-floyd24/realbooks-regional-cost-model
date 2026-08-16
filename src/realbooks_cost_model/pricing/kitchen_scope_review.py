"""Review-only kitchen decomposition and public-benchmark discrepancy report.

This module deliberately sits outside the property calculation path.  It reads
the frozen catalog, a governed inclusion checklist, and benchmark priors to
explain a pricing discrepancy.  It never writes to the catalog, changes a
scope quantity, or substitutes a public homeowner price for the investor-
delivery allowance.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from realbooks_cost_model.pricing.market_benchmarks import (
    MarketBenchmarkCatalog,
    MarketBenchmarkComparison,
    compare_with_market_benchmark,
    load_market_benchmarks,
    load_national_relative_state_indices,
)
from realbooks_cost_model.pricing.scope_catalog import ScopeCatalog, load_scope_catalog


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KITCHEN_DECOMPOSITION_PATH = (
    REPOSITORY_ROOT / "data/reference/kitchen_scope_decomposition.v1.csv"
)
DEFAULT_COST_TO_RENOVATE_PROJECT_PRIORS_PATH = (
    REPOSITORY_ROOT / "data/reference/cost_to_renovate_national_project_priors.csv"
)
DEFAULT_KITCHEN_DISCREPANCY_REPORT_PATH = (
    REPOSITORY_ROOT / "docs/reports/kitchen_scope_discrepancy_review.v1.md"
)

KITCHEN_SCOPE_ID = "kitchen__full_replacement"
KITCHEN_DECOMPOSITION_VERSION = "kitchen-scope-decomposition.v1"
KITCHEN_DISCREPANCY_REPORT_VERSION = "kitchen-scope-discrepancy-review.v1"

_REQUIRED_DECOMPOSITION_COLUMNS = frozenset(
    {
        "decomposition_version",
        "parent_scope_id",
        "component_id",
        "component_name",
        "catalog_inclusion_status",
        "benchmark_expectation",
        "quantity_driver",
        "related_catalog_scope_ids",
        "pricing_influence",
        "review_question",
        "notes",
    }
)


class CatalogInclusionStatus(StrEnum):
    """Evidence status for an inclusion in the production catalog source."""

    unresolved = "unresolved"
    included = "included"
    excluded = "excluded"


class BenchmarkExpectation(StrEnum):
    """Whether the governed public benchmark explicitly names a component."""

    explicit = "explicit"
    not_stated = "not_stated"


class KitchenScopeComponent(BaseModel):
    """One review question; it has no authority to influence pricing."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    decomposition_version: str
    parent_scope_id: str
    component_id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    component_name: str = Field(min_length=3)
    catalog_inclusion_status: CatalogInclusionStatus
    benchmark_expectation: BenchmarkExpectation
    quantity_driver: str = Field(min_length=3)
    related_catalog_scope_ids: tuple[str, ...] = ()
    pricing_influence: Literal["none_review_only"]
    review_question: str = Field(min_length=3)
    notes: str = Field(min_length=3)

    @field_validator("related_catalog_scope_ids", mode="before")
    @classmethod
    def split_related_scope_ids(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split("|") if item.strip())
        return tuple(str(item).strip() for item in value if str(item).strip())

    @model_validator(mode="after")
    def enforce_review_contract(self) -> "KitchenScopeComponent":
        if self.decomposition_version != KITCHEN_DECOMPOSITION_VERSION:
            raise ValueError(
                f"unsupported decomposition version {self.decomposition_version!r}"
            )
        if self.parent_scope_id != KITCHEN_SCOPE_ID:
            raise ValueError(f"unsupported parent_scope_id {self.parent_scope_id!r}")
        if self.parent_scope_id in self.related_catalog_scope_ids:
            raise ValueError("parent scope cannot be its own related component scope")
        if len(set(self.related_catalog_scope_ids)) != len(
            self.related_catalog_scope_ids
        ):
            raise ValueError("related catalog scope IDs must be unique")
        return self


@dataclass(frozen=True)
class KitchenScopeDecomposition:
    """Validated, versioned inclusion checklist for one parent scope."""

    version: str
    parent_scope_id: str
    components: tuple[KitchenScopeComponent, ...]
    source_path: Path

    @property
    def related_catalog_scope_ids(self) -> tuple[str, ...]:
        """Return unique catalog links in deterministic table order."""

        return tuple(
            dict.fromkeys(
                scope_id
                for component in self.components
                for scope_id in component.related_catalog_scope_ids
            )
        )


class DirectionalKitchenPrior(BaseModel):
    """The unversioned CostToRenovate project prior used in the review."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source_name: str
    source_url: HttpUrl
    project_category: str
    project_name: str
    national_average_cost: float = Field(gt=0, allow_inf_nan=False)
    geography_precision: Literal["national"]
    cost_role: Literal["benchmark_prior"]
    eligible_for_training_truth: bool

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
    def protect_benchmark_role(self) -> "DirectionalKitchenPrior":
        if self.eligible_for_training_truth:
            raise ValueError("directional public prior cannot be training truth")
        if self.project_name != "Full Kitchen Remodel":
            raise ValueError("directional prior must be Full Kitchen Remodel")
        return self


class PricePointDiscrepancy(BaseModel):
    """Signed frozen-catalog difference from one adjusted benchmark point."""

    point: Literal["low", "central", "high"]
    benchmark_amount: float = Field(gt=0, allow_inf_nan=False)
    catalog_amount: float = Field(gt=0, allow_inf_nan=False)
    signed_difference: float = Field(allow_inf_nan=False)
    signed_difference_pct: float = Field(allow_inf_nan=False)
    catalog_share_of_benchmark: float = Field(gt=0, allow_inf_nan=False)


class DirectionalPriorDiscrepancy(BaseModel):
    """Reproduction of the exact challenge result in the competitor review."""

    source_name: str
    source_url: str
    source_validation_status: Literal["directional_unversioned_prior"]
    national_average: float = Field(gt=0, allow_inf_nan=False)
    geography_factor: float = Field(gt=0, allow_inf_nan=False)
    adjusted_average: float = Field(gt=0, allow_inf_nan=False)
    signed_difference: float = Field(allow_inf_nan=False)
    signed_difference_pct: float = Field(allow_inf_nan=False)
    cost_role: Literal["benchmark_prior"] = "benchmark_prior"


class KitchenScopeDiscrepancyReport(BaseModel):
    """Auditable review output that cannot authorize a production price change."""

    model_config = ConfigDict(extra="forbid")

    report_version: str = KITCHEN_DISCREPANCY_REPORT_VERSION
    decomposition_version: str
    scope_id: str
    state_code: Literal["FL"] = "FL"
    catalog_version: str
    catalog_effective_date: str
    catalog_amount: float = Field(gt=0, allow_inf_nan=False)
    catalog_basis_quantity: float = Field(gt=0, allow_inf_nan=False)
    catalog_unit: str
    catalog_source_name: str
    catalog_source_cell: str
    catalog_source_snapshot_sha256: str
    catalog_base_geography: str
    market_benchmark_version: str
    market_benchmark_name: str
    market_source_name: str
    market_source_url: str
    market_source_year: int
    market_retrieval_date: str
    market_geography_factor: float = Field(gt=0, allow_inf_nan=False)
    market_geography_factor_source: str
    market_position: str
    market_points: tuple[PricePointDiscrepancy, ...]
    directional_prior: DirectionalPriorDiscrepancy
    component_count: int = Field(gt=0)
    unresolved_component_count: int = Field(ge=0)
    benchmark_explicit_component_count: int = Field(ge=0)
    related_catalog_scope_ids: tuple[str, ...]
    scope_comparability_status: Literal["insufficient_inclusion_evidence"]
    pricing_action: Literal["preserve_catalog_and_escalate_for_review"]
    production_price_changed: Literal[False]
    components: tuple[KitchenScopeComponent, ...]
    disclaimer: str

    @model_validator(mode="after")
    def reconcile_component_counts(self) -> "KitchenScopeDiscrepancyReport":
        if self.decomposition_version != KITCHEN_DECOMPOSITION_VERSION:
            raise ValueError("report decomposition version is not supported")
        if self.scope_id != KITCHEN_SCOPE_ID:
            raise ValueError("report scope is not the governed kitchen parent")
        if self.component_count != len(self.components):
            raise ValueError("component_count must match components")
        unresolved = sum(
            component.catalog_inclusion_status
            == CatalogInclusionStatus.unresolved
            for component in self.components
        )
        explicit = sum(
            component.benchmark_expectation == BenchmarkExpectation.explicit
            for component in self.components
        )
        if self.unresolved_component_count != unresolved:
            raise ValueError("unresolved_component_count must match components")
        if self.benchmark_explicit_component_count != explicit:
            raise ValueError("benchmark_explicit_component_count must match components")
        if tuple(point.point for point in self.market_points) != (
            "low",
            "central",
            "high",
        ):
            raise ValueError("market points must be ordered low, central, high")
        return self


def load_kitchen_scope_decomposition(
    path: str | Path = DEFAULT_KITCHEN_DECOMPOSITION_PATH,
    *,
    catalog: ScopeCatalog | None = None,
) -> KitchenScopeDecomposition:
    """Load the checklist and verify every optional catalog relationship."""

    source = Path(path)
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = _REQUIRED_DECOMPOSITION_COLUMNS.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(
                f"kitchen decomposition missing required columns: {sorted(missing)}"
            )
        rows = list(reader)
    if not rows:
        raise ValueError("kitchen decomposition cannot be empty")

    components = tuple(KitchenScopeComponent.model_validate(row) for row in rows)
    component_ids = [component.component_id for component in components]
    if len(set(component_ids)) != len(component_ids):
        raise ValueError("kitchen component_id must be unique")

    resolved_catalog = catalog or load_scope_catalog()
    missing_scope_ids = sorted(
        {
            scope_id
            for component in components
            for scope_id in component.related_catalog_scope_ids
            if scope_id not in resolved_catalog.entries
        }
    )
    if missing_scope_ids:
        raise ValueError(
            f"kitchen decomposition references unknown catalog scopes: {missing_scope_ids}"
        )
    return KitchenScopeDecomposition(
        version=KITCHEN_DECOMPOSITION_VERSION,
        parent_scope_id=KITCHEN_SCOPE_ID,
        components=components,
        source_path=source,
    )


def load_directional_kitchen_prior(
    path: str | Path = DEFAULT_COST_TO_RENOVATE_PROJECT_PRIORS_PATH,
) -> DirectionalKitchenPrior:
    """Load the single CostToRenovate kitchen row used by the review."""

    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        matches = [
            row
            for row in csv.DictReader(handle)
            if row.get("source_name") == "Cost To Renovate"
            and row.get("project_name") == "Full Kitchen Remodel"
        ]
    if len(matches) != 1:
        raise ValueError(
            "expected exactly one Cost To Renovate Full Kitchen Remodel prior, "
            f"found {len(matches)}"
        )
    return DirectionalKitchenPrior.model_validate(matches[0])


def _price_point(
    *, point: Literal["low", "central", "high"], benchmark_amount: float, catalog_amount: float
) -> PricePointDiscrepancy:
    difference = catalog_amount - benchmark_amount
    return PricePointDiscrepancy(
        point=point,
        benchmark_amount=benchmark_amount,
        catalog_amount=catalog_amount,
        signed_difference=difference,
        signed_difference_pct=difference / benchmark_amount,
        catalog_share_of_benchmark=catalog_amount / benchmark_amount,
    )


def _market_points(
    comparison: MarketBenchmarkComparison, catalog_amount: float
) -> tuple[PricePointDiscrepancy, ...]:
    return (
        _price_point(
            point="low",
            benchmark_amount=comparison.market_low,
            catalog_amount=catalog_amount,
        ),
        _price_point(
            point="central",
            benchmark_amount=comparison.market_central,
            catalog_amount=catalog_amount,
        ),
        _price_point(
            point="high",
            benchmark_amount=comparison.market_high,
            catalog_amount=catalog_amount,
        ),
    )


def build_kitchen_scope_discrepancy_report(
    *,
    catalog: ScopeCatalog | None = None,
    decomposition: KitchenScopeDecomposition | None = None,
    market_benchmarks: MarketBenchmarkCatalog | None = None,
    state_indices: dict[str, float] | None = None,
    directional_prior: DirectionalKitchenPrior | None = None,
) -> KitchenScopeDiscrepancyReport:
    """Reconcile source coverage and public priors without changing pricing."""

    resolved_catalog = catalog or load_scope_catalog()
    resolved_decomposition = decomposition or load_kitchen_scope_decomposition(
        catalog=resolved_catalog
    )
    resolved_benchmarks = market_benchmarks or load_market_benchmarks()
    resolved_indices = (
        state_indices
        if state_indices is not None
        else load_national_relative_state_indices()
    )
    resolved_directional = directional_prior or load_directional_kitchen_prior()

    entry = resolved_catalog.get(KITCHEN_SCOPE_ID)
    if entry.unit != "job" or entry.basis_quantity != 1:
        raise ValueError("kitchen discrepancy review requires a 1-job catalog basis")
    benchmark = resolved_benchmarks.get(KITCHEN_SCOPE_ID)
    if benchmark is None:
        raise ValueError("kitchen public market benchmark is missing")
    if "FL" not in resolved_indices:
        raise ValueError("Florida source-native state index is missing")

    catalog_amount = entry.static_unit_cost
    market_comparison = compare_with_market_benchmark(
        benchmark=benchmark,
        quantity=1,
        unit="job",
        estimate_amount=catalog_amount,
        state="FL",
        state_indices=resolved_indices,
    )
    if market_comparison is None:
        raise ValueError("kitchen public market benchmark is not unit-comparable")

    state_factor = resolved_indices["FL"]
    directional_adjusted = resolved_directional.national_average_cost * state_factor
    directional_difference = catalog_amount - directional_adjusted
    components = resolved_decomposition.components
    return KitchenScopeDiscrepancyReport(
        decomposition_version=resolved_decomposition.version,
        scope_id=entry.scope_id,
        catalog_version=resolved_catalog.version,
        catalog_effective_date=(
            entry.effective_date.isoformat() if entry.effective_date else "not_recorded"
        ),
        catalog_amount=catalog_amount,
        catalog_basis_quantity=entry.basis_quantity,
        catalog_unit=entry.unit,
        catalog_source_name=entry.source_name,
        catalog_source_cell=entry.source_cell,
        catalog_source_snapshot_sha256=entry.source_snapshot_sha256,
        catalog_base_geography=str(
            entry.metadata.get("catalog_base_geography", "not_recorded")
        ),
        market_benchmark_version=benchmark.benchmark_version,
        market_benchmark_name=benchmark.benchmark_name,
        market_source_name=benchmark.source_name,
        market_source_url=str(benchmark.source_url),
        market_source_year=benchmark.source_year,
        market_retrieval_date=benchmark.retrieval_date.isoformat(),
        market_geography_factor=market_comparison.market_geography_factor,
        market_geography_factor_source=(
            market_comparison.market_geography_factor_source
        ),
        market_position=market_comparison.position,
        market_points=_market_points(market_comparison, catalog_amount),
        directional_prior=DirectionalPriorDiscrepancy(
            source_name=resolved_directional.source_name,
            source_url=str(resolved_directional.source_url),
            source_validation_status="directional_unversioned_prior",
            national_average=resolved_directional.national_average_cost,
            geography_factor=state_factor,
            adjusted_average=directional_adjusted,
            signed_difference=directional_difference,
            signed_difference_pct=directional_difference / directional_adjusted,
        ),
        component_count=len(components),
        unresolved_component_count=sum(
            component.catalog_inclusion_status
            == CatalogInclusionStatus.unresolved
            for component in components
        ),
        benchmark_explicit_component_count=sum(
            component.benchmark_expectation == BenchmarkExpectation.explicit
            for component in components
        ),
        related_catalog_scope_ids=resolved_decomposition.related_catalog_scope_ids,
        scope_comparability_status="insufficient_inclusion_evidence",
        pricing_action="preserve_catalog_and_escalate_for_review",
        production_price_changed=False,
        components=components,
        disclaimer=(
            "This is a scope-matching challenge test. Public homeowner-market "
            "priors are not observed RealBooks transactions, and the discrepancy "
            "does not authorize an automatic catalog or estimate change."
        ),
    )


def _currency(value: float, *, signed: bool = False) -> str:
    if signed:
        sign = "+" if value >= 0 else "-"
        return f"{sign}${abs(value):,.0f}"
    return f"${value:,.0f}"


def _percent(value: float, *, signed: bool = False) -> str:
    if signed:
        return f"{value:+.1%}"
    return f"{value:.1%}"


def _markdown_text(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_kitchen_scope_discrepancy_markdown(
    report: KitchenScopeDiscrepancyReport,
) -> str:
    """Render a stable human-review artifact from the validated report."""

    directional = report.directional_prior
    lines = [
        "# Kitchen scope decomposition and discrepancy review",
        "",
        f"- **Report version:** `{report.report_version}`",
        f"- **Scope:** `{report.scope_id}`",
        f"- **Decision:** `{report.pricing_action}`",
        "- **Production price changed:** no",
        "",
        "## Decision",
        "",
        (
            f"Keep the frozen production allowance at **{_currency(report.catalog_amount)} "
            f"per {report.catalog_unit}**. The current source says only \"Full "
            "Replacement\" and does not define enough inclusions to establish an "
            "apples-to-apples market price. The discrepancy is therefore a mandatory "
            "scope-and-local-bid review, not an automatic repricing instruction."
        ),
        "",
        "## Reproduced discrepancy",
        "",
        (
            f"The checked-in undated workbook prior's directional result reproduces exactly: "
            f"{_currency(directional.national_average)} national "
            f"× {directional.geography_factor:.2f} Florida index = "
            f"**{_currency(directional.adjusted_average)}**. Against the catalog "
            f"allowance, the signed difference is "
            f"**{_currency(directional.signed_difference, signed=True)} "
            f"({_percent(directional.signed_difference_pct, signed=True)})**."
        ),
        "",
        (
            f"The separately governed {report.market_source_name} range is adjusted "
            f"with the same source-native Florida factor ({report.market_geography_factor:.2f}) "
            "and remains a `benchmark_prior`."
        ),
        "",
        "| Public range point | Florida-adjusted benchmark | Catalog minus benchmark | Catalog share of benchmark |",
        "|---|---:|---:|---:|",
    ]
    for point in report.market_points:
        lines.append(
            "| "
            f"{point.point.title()} | {_currency(point.benchmark_amount)} | "
            f"{_currency(point.signed_difference, signed=True)} "
            f"({_percent(point.signed_difference_pct, signed=True)}) | "
            f"{_percent(point.catalog_share_of_benchmark)} |"
        )

    lines.extend(
        [
            "",
            f"**Range position:** `{report.market_position}`.",
            "",
            (
                f"**Comparability status:** `{report.scope_comparability_status}`; "
                f"{report.unresolved_component_count} of {report.component_count} "
                "proposed component inclusions remain unresolved."
            ),
            "",
            "## Scope decomposition",
            "",
            (
                "`explicit` means the public benchmark description names the "
                "component. `not_stated` does not mean excluded. Every current "
                "catalog inclusion is `unresolved` because a related child line is "
                "not proof that the parent bundle includes it."
            ),
            "",
            "| Component | Catalog inclusion | Benchmark expectation | Quantity driver | Related catalog scope(s) | Review question |",
            "|---|---|---|---|---|---|",
        ]
    )
    for component in report.components:
        related = (
            "<br>".join(f"`{scope_id}`" for scope_id in component.related_catalog_scope_ids)
            or "—"
        )
        lines.append(
            "| "
            f"{_markdown_text(component.component_name)} | "
            f"`{component.catalog_inclusion_status.value}` | "
            f"`{component.benchmark_expectation.value}` | "
            f"{_markdown_text(component.quantity_driver)} | {related} | "
            f"{_markdown_text(component.review_question)} |"
        )

    lines.extend(
        [
            "",
            "## Required evidence before repricing",
            "",
            "1. Approve an investor-delivery kitchen scope card that answers every checklist question with explicit inclusions, exclusions, quantities, material tier, and contractor delivery model.",
            "2. Collect at least three current Sarasota-area contractor bids against that identical card and retain component-level amounts, bid date, tax, permits, overhead, profit, and exclusions.",
            "3. Decide whether the existing $8,000 line actually represents a cosmetic turn, a partial replacement, or the approved full-replacement card. Rename or split the scope if meanings differ.",
            "4. Only then propose a new versioned catalog range through governance; never rewrite this historical catalog row or silently backfill prior estimates.",
            "",
            "## Provenance and guardrails",
            "",
            f"- Catalog: `{report.catalog_version}`, effective `{report.catalog_effective_date}`, source cell `{report.catalog_source_cell}`, snapshot `{report.catalog_source_snapshot_sha256}`.",
            f"- Catalog geography anchor: `{report.catalog_base_geography}`.",
            f"- Decomposition: `{report.decomposition_version}`; every row has `pricing_influence=none_review_only`.",
            f"- Directional reference: checked-in undated workbook prior from [{directional.source_name}]({directional.source_url}); `{directional.source_validation_status}`. It is not the live July 2026 multi-project calculator tier output.",
            f"- Range reference: [{report.market_source_name}]({report.market_source_url}), source year {report.market_source_year}, retrieved {report.market_retrieval_date}, `{report.market_benchmark_version}`.",
            f"- Geography adjustment: `{report.market_geography_factor_source}`.",
            f"- Guardrail: {report.disclaimer}",
        ]
    )
    return "\n".join(lines) + "\n"

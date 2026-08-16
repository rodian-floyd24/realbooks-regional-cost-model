from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from realbooks_cost_model.pricing.market_benchmarks import (
    MARKET_BENCHMARK_VERSION,
    ScopeMarketBenchmark,
    compare_with_market_benchmark,
    load_market_benchmarks,
    load_national_relative_state_indices,
)
from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog


def test_default_market_benchmarks_are_governed_priors_with_valid_scopes() -> None:
    benchmarks = load_market_benchmarks()
    catalog = load_scope_catalog()

    assert benchmarks.version == MARKET_BENCHMARK_VERSION
    assert len(benchmarks.entries) == 23
    assert set(benchmarks.entries).issubset(catalog.entries)
    assert {row.source_name for row in benchmarks.entries.values()} == {
        "Angi",
        "Fixr",
        "Homewyse",
    }
    assert all(
        row.cost_role == "benchmark_prior"
        and row.eligible_for_training_truth is False
        and row.retrieval_date == date(2026, 8, 12)
        and row.source_year == 2026
        for row in benchmarks.entries.values()
    )


def test_benchmark_schema_rejects_training_truth_and_invalid_ranges() -> None:
    row = load_market_benchmarks().get("kitchen__full_replacement")
    assert row is not None
    payload = row.model_dump(mode="json")

    with pytest.raises(ValidationError, match="training truth"):
        ScopeMarketBenchmark.model_validate(
            {**payload, "eligible_for_training_truth": True}
        )
    with pytest.raises(ValidationError, match="low <= central <= high"):
        ScopeMarketBenchmark.model_validate(
            {**payload, "low_unit_cost": 50000, "central_unit_cost": 40000}
        )
    with pytest.raises(ValidationError, match="benchmark_prior"):
        ScopeMarketBenchmark.model_validate({**payload, "cost_role": "observed"})


def test_public_national_guardrail_uses_source_native_state_index() -> None:
    row = load_market_benchmarks().get("kitchen__full_replacement")
    indices = load_national_relative_state_indices()
    assert row is not None

    florida = compare_with_market_benchmark(
        benchmark=row,
        quantity=1,
        unit="job",
        estimate_amount=8000,
        state="FL",
        state_indices=indices,
    )
    california = compare_with_market_benchmark(
        benchmark=row,
        quantity=1,
        unit="job",
        estimate_amount=8000,
        state="CA",
        state_indices=indices,
    )

    assert florida is not None and california is not None
    assert florida.market_geography_factor == 0.92
    assert california.market_geography_factor == 1.30
    assert florida.market_low == pytest.approx(25000 * 0.92)
    assert florida.position == "below_market_range"


def test_market_guardrail_never_mutates_property_allowance() -> None:
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            property_zip="34293",
            state="FL",
            selected_contingency_rate=0,
            scope_lines=[
                ScopeLineInput(
                    scope_id="kitchen__full_replacement", quantity=1, unit="job"
                )
            ],
        ),
        catalog=load_scope_catalog(),
    )
    line = estimate.scope_lines[0]

    assert line.base_scope_allowance == 8000
    assert line.resolved_median_allowance == 8000
    assert line.market_benchmark is not None
    assert line.market_benchmark.market_low == pytest.approx(23000)
    assert line.market_benchmark.position == "below_market_range"
    assert estimate.market_reference_summary is not None
    assert estimate.market_reference_summary.complete
    assert estimate.market_reference_summary.covered_estimate_subtotal == 8000
    assert estimate.total_before_contingency == 8000


def test_market_summary_labels_partial_coverage_without_inventing_range() -> None:
    estimate = calculate_property_estimate(
        PropertyEstimateInput(
            property_zip="34293",
            state="FL",
            selected_contingency_rate=0,
            scope_lines=[
                ScopeLineInput(
                    scope_id="kitchen__full_replacement", quantity=1, unit="job"
                ),
                ScopeLineInput(
                    scope_id="miscellaneous__cleaning", quantity=1, unit="job"
                ),
            ],
        ),
        catalog=load_scope_catalog(),
    )
    summary = estimate.market_reference_summary

    assert summary is not None
    assert summary.covered_line_count == 1
    assert summary.total_line_count == 2
    assert summary.coverage_rate == 0.5
    assert not summary.complete
    assert summary.missing_scope_ids == ["miscellaneous__cleaning"]
    assert "only to covered rows" in " ".join(estimate.important_warnings)

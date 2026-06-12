from datetime import date

from realbooks_cost_model.external.state_variance import (
    central_benchmark_price,
    summarize_state_benchmark_variance,
)
from realbooks_cost_model.external.angies_list_schema import (
    AngiesListManualCollectionRecord,
)


def _record(
    *,
    state: str | None,
    low: float | None,
    median: float | None,
    high: float | None,
    category: str = "roofing",
    subcategory: str | None = "roof replacement",
) -> AngiesListManualCollectionRecord:
    return AngiesListManualCollectionRecord(
        service_category=category,
        sub_category=subcategory,
        city="Sarasota" if state is not None else None,
        state=state,
        zip_code=None,
        reported_low_price=low,
        reported_median_price=median,
        reported_high_price=high,
        source_name="Angi",
        source_url="https://example.com/public-benchmark",
        collection_date=date(2026, 6, 11),
        notes=(
            "Synthetic external benchmark test row."
            if state is not None
            else "National public cost-guide range."
        ),
    )


def test_central_benchmark_price_prefers_median_then_midpoint_then_bound():
    assert central_benchmark_price(_record(state="FL", low=100, median=150, high=300)) == 150
    assert central_benchmark_price(_record(state="FL", low=100, median=None, high=300)) == 200
    assert central_benchmark_price(_record(state="FL", low=100, median=None, high=None)) == 100
    assert central_benchmark_price(_record(state="FL", low=None, median=None, high=300)) == 300


def test_summarize_state_benchmark_variance_uses_national_rows_as_comparison_only():
    rows = [
        _record(state=None, low=8000, median=10000, high=12000),
        _record(state="FL", low=9000, median=11000, high=13000),
        _record(state="FL", low=10000, median=13000, high=15000),
        _record(state="GA", low=7000, median=9000, high=11000),
    ]

    summaries = summarize_state_benchmark_variance(rows)

    assert [summary.state for summary in summaries] == ["FL", "GA"]

    florida = summaries[0]
    assert florida.service_category == "roofing"
    assert florida.sub_category == "roof replacement"
    assert florida.observation_count == 2
    assert florida.median_central_price == 12000
    assert florida.min_central_price == 11000
    assert florida.max_central_price == 13000
    assert florida.coefficient_of_variation == 0.083333
    assert florida.state_to_national_ratio == 1.2
    assert florida.evidence_grade == "directional_external_prior"

    georgia = summaries[1]
    assert georgia.observation_count == 1
    assert georgia.coefficient_of_variation is None
    assert georgia.state_to_national_ratio == 0.9


def test_summarize_state_benchmark_variance_leaves_ratio_empty_without_national_match():
    summaries = summarize_state_benchmark_variance(
        [
            _record(
                state="FL",
                low=14500,
                median=None,
                high=70000,
                category="kitchen",
                subcategory="kitchen remodel",
            )
        ]
    )

    assert len(summaries) == 1
    assert summaries[0].state_to_national_ratio is None
    assert summaries[0].coefficient_of_variation is None

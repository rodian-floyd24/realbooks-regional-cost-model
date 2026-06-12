from dataclasses import dataclass
from statistics import median, pstdev
from typing import Iterable

from realbooks_cost_model.external.angies_list_schema import (
    AngiesListManualCollectionRecord,
)


@dataclass(frozen=True)
class StateBenchmarkVariance:
    """
    State-level variance summary from approved external benchmark rows.

    These values are directional context only. They may help describe retail
    pricing spread by state and category, but they are not RealBooks
    transaction observations and should not be counted as local support.
    """

    state: str
    service_category: str
    sub_category: str | None
    observation_count: int
    median_central_price: float
    min_central_price: float
    max_central_price: float
    coefficient_of_variation: float | None
    state_to_national_ratio: float | None
    evidence_grade: str = "directional_external_prior"


def central_benchmark_price(record: AngiesListManualCollectionRecord) -> float:
    """
    Return one comparable benchmark price from a manual Angi-style row.

    Preference order:
    1. reported median, if available;
    2. midpoint of low/high range, if both bounds are available;
    3. single reported low or high bound, when that is all the source provides.
    """
    if record.reported_median_price is not None:
        return record.reported_median_price

    if record.reported_low_price is not None and record.reported_high_price is not None:
        return (record.reported_low_price + record.reported_high_price) / 2

    if record.reported_low_price is not None:
        return record.reported_low_price

    if record.reported_high_price is not None:
        return record.reported_high_price

    raise ValueError("Benchmark record has no reported price.")


def summarize_state_benchmark_variance(
    records: Iterable[AngiesListManualCollectionRecord],
) -> list[StateBenchmarkVariance]:
    """
    Summarize approved external benchmark pricing by state and service category.

    Rows with no state are treated as national comparison rows only. They are
    used to compute `state_to_national_ratio` for matching category/subcategory
    groups, but they are not emitted as state summaries.
    """
    state_groups: dict[tuple[str, str, str | None], list[float]] = {}
    national_groups: dict[tuple[str, str | None], list[float]] = {}

    for record in records:
        service_category = record.service_category.lower()
        sub_category = record.sub_category.lower() if record.sub_category is not None else None
        central_price = central_benchmark_price(record)

        if record.state is None:
            national_groups.setdefault((service_category, sub_category), []).append(central_price)
            continue

        key = (record.state, service_category, sub_category)
        state_groups.setdefault(key, []).append(central_price)

    national_medians = {
        key: median(prices) for key, prices in national_groups.items() if prices
    }

    summaries = []
    for (state, service_category, sub_category), prices in sorted(state_groups.items()):
        median_price = float(median(prices))
        national_price = national_medians.get((service_category, sub_category))
        ratio = (
            round(median_price / national_price, 6)
            if national_price is not None and national_price > 0
            else None
        )

        summaries.append(
            StateBenchmarkVariance(
                state=state,
                service_category=service_category,
                sub_category=sub_category,
                observation_count=len(prices),
                median_central_price=median_price,
                min_central_price=float(min(prices)),
                max_central_price=float(max(prices)),
                coefficient_of_variation=_coefficient_of_variation(prices),
                state_to_national_ratio=ratio,
            )
        )

    return summaries


def _coefficient_of_variation(prices: list[float]) -> float | None:
    if len(prices) < 2:
        return None

    mean_price = sum(prices) / len(prices)
    if mean_price == 0:
        return None

    return round(pstdev(prices) / mean_price, 6)

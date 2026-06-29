"""End-to-end construction of the product ``CostEstimator`` from on-disk data.

This is the connective tissue between the reconciliation pipeline and the
estimator contract: it loads the canonical reconciled transactions (one row per
economic event — the output of ``scripts/reconcile_expense_transactions.py``),
maps them through the canonical-schema adapter (``normalize_transactions``), keeps
only observed internal truth, and fits the deterministic ``CostEstimator``.

Benchmark/prior sources (Cost To Renovate, ZHVI, BLS) are external context and
never enter the estimator as truth — see docs/external_data_integration.md.

Run a demonstration estimate against the real canonical dataset with::

    python -m realbooks_cost_model.estimation.build
"""
from __future__ import annotations

import os

import pandas as pd

from realbooks_cost_model.data.loaders import (
    CANONICAL_TRANSACTIONS_PATH,
    load_canonical_transactions,
)
from realbooks_cost_model.data.schema import normalize_transactions
from realbooks_cost_model.estimation.contracts import EstimateRequest, ProjectEstimate
from realbooks_cost_model.estimation.estimator import CostEstimator
from realbooks_cost_model.estimation.sources import EXTERNAL_BENCHMARK_SOURCE_TYPES
from realbooks_cost_model.taxonomy import refine_transactions
from realbooks_cost_model.temporal import PriceIndex


def select_observed_truth(canonical: pd.DataFrame) -> pd.DataFrame:
    """Map a canonical-dataset frame to the canonical schema, observed truth only.

    Drops rows whose ``source_type`` is an explicit external benchmark; rows with
    a missing or internal source type are kept. Benchmark priors are never
    observed truth, so they must not contribute to the estimator's medians.
    """
    canon = normalize_transactions(canonical, "canonical_dataset")
    source_type = canon["source_type"].astype("string").str.lower()
    keep = ~source_type.isin(EXTERNAL_BENCHMARK_SOURCE_TYPES)
    return canon[keep].reset_index(drop=True)


def apply_refined_service_type(observed: pd.DataFrame) -> pd.DataFrame:
    """Replace the broad ``category`` with the finer taxonomy ``service_type``.

    Splits ``repairs_maintenance``/``contractor_labor`` into trade + labor/material
    cohorts (e.g. ``flooring_material``, ``general_labor``); other categories keep
    their name. The estimator then groups on these finer cohorts.
    """
    refined = refine_transactions(observed)
    refined["category"] = refined["service_type"]
    return refined


def build_estimator_from_canonical(
    path: str | os.PathLike[str] = CANONICAL_TRANSACTIONS_PATH,
    *,
    min_support: int = 3,
    refine_categories: bool = False,
    normalize_temporal: bool = False,
    base_period: str | None = None,
) -> CostEstimator:
    """Load the canonical dataset and fit the product estimator on observed truth.

    With ``refine_categories=True`` the broad accounting categories are refined to
    finer service types (see :mod:`realbooks_cost_model.taxonomy`) before fitting.
    With ``normalize_temporal=True`` nominal amounts are deflated to constant
    ``base_period`` dollars (default: the latest month in the price index) via
    :mod:`realbooks_cost_model.temporal` before fitting, so multi-year amounts are
    comparable. Both are opt-in and leave default behavior unchanged.
    """
    canonical = load_canonical_transactions(path)
    observed = select_observed_truth(canonical)
    if observed.empty:
        raise ValueError(f"No observed transactions to fit from {path!r}.")
    if normalize_temporal:
        observed, _ = PriceIndex.load(base_period=base_period).deflate_frame(observed)
    if refine_categories:
        observed = apply_refined_service_type(observed)
    return CostEstimator(min_support=min_support).fit(observed)


def _format_project(project: ProjectEstimate) -> str:
    lines = [
        f"Project: ${project.central_estimate:,.0f}  "
        f"(range ${project.low_estimate:,.0f}–${project.high_estimate:,.0f}; "
        f"naive ${project.naive_low:,.0f}–${project.naive_high:,.0f})",
        f"  support={project.sample_support} ({project.support_class})",
    ]
    for room in project.rooms:
        lines.append(
            f"  • {room.room}: ${room.central_estimate:,.0f} "
            f"(${room.low_estimate:,.0f}–${room.high_estimate:,.0f})"
        )
        for item in room.items:
            lines.append(
                f"      - {item.category}: ${item.central_estimate:,.0f} "
                f"[{item.fallback_level}, geo={item.geographic_level_used}, "
                f"n={item.sample_support}, cred={item.credibility_label}]"
            )
    return "\n".join(lines)


def main() -> None:
    estimator = build_estimator_from_canonical()
    # A small illustrative Sarasota job spanning two well-supported categories.
    requests = [
        EstimateRequest(category="repairs_maintenance", room="whole_home",
                        zip_code="34293", county="Sarasota", state="FL"),
        EstimateRequest(category="landscaping", room="exterior",
                        zip_code="34293", county="Sarasota", state="FL"),
    ]
    project = estimator.estimate_project(requests)
    print(f"Fit on {len(estimator._df):,} observed canonical transactions.\n")
    print(_format_project(project))


if __name__ == "__main__":
    main()

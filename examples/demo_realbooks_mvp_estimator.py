"""DEMO — illustrates a NON-CANONICAL estimation layer; not the production path.

This script demonstrates the grouped-median MVP estimator (``modeling/``), a
supporting/legacy layer. It is intentionally NOT the canonical estimator. The
canonical, auditable estimation entry point is
``realbooks_cost_model.pricing.resolve_price_for_location``. Treat the figures
here as a layer illustration, not a production quote.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
import sys
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.data.schemas import RehabCostObservation
from realbooks_cost_model.geo.zones import assign_provisional_region_zone
from realbooks_cost_model.modeling.grouped_estimator import GroupedMedianEstimator
from realbooks_cost_model.reporting.demo_formatter import (
    format_currency,
    format_estimator_result,
)


MIN_OBSERVATIONS = 5
STATE = "FL"
COUNTY = "Sarasota"

SCENARIOS = (
    ("A", "Well-supported ZIP/category estimate", "34232", "painting"),
    ("B", "Sparse ZIP fallback", "34238", "bathroom"),
    ("C", "Weak or unsupported category/geography", "34242", "specialty_item_with_low_support"),
)

def build_synthetic_observations() -> pd.DataFrame:
    """
    Build deterministic, schema-validated synthetic transaction observations.

    The records are deliberately small and sanitized. They demonstrate the MVP
    estimator contract without loading private files from `data/raw/`.
    """
    records = []

    records.extend(
        _cost_records(
            category="painting",
            zip_code="34232",
            costs=[1180, 1240, 1275, 1300, 1345, 1390, 1425, 1480],
            start_index=1,
        )
    )
    records.extend(
        _cost_records(
            category="painting",
            zip_code="34239",
            costs=[1210, 1360, 1450],
            start_index=101,
        )
    )
    records.extend(
        _cost_records(
            category="bathroom",
            zip_code="34238",
            costs=[9100, 9400],
            start_index=201,
        )
    )
    records.extend(
        _cost_records(
            category="bathroom",
            zip_code="34232",
            costs=[10200, 10800, 11250, 11800, 12100],
            start_index=301,
        )
    )
    records.extend(
        _cost_records(
            category="bathroom",
            zip_code="34239",
            costs=[10450, 11000, 11600],
            start_index=401,
        )
    )
    records.extend(
        _cost_records(
            category="specialty_item_with_low_support",
            zip_code="34232",
            costs=[2750],
            start_index=501,
        )
    )

    validated = [RehabCostObservation(**record) for record in records]
    rows: list[dict[str, Any]] = []

    for observation in validated:
        assignment = assign_provisional_region_zone(
            observation.zip_code,
            county=COUNTY,
            state=STATE,
        )
        rows.append(
            {
                "observation_id": observation.observation_id,
                "item_category": observation.service_category,
                "observed_cost": observation.cost_value,
                "zip_code": observation.zip_code,
                "regional_cost_zone": assignment.region_zone_id,
                "county": COUNTY,
                "state": STATE,
                "source_type": "internal_realbooks",
                "validation_status": "passed",
            }
        )

    return pd.DataFrame(rows)


def build_demo_results() -> list[dict[str, Any]]:
    """Return the three deterministic MVP estimator scenario responses."""
    return [
        build_demo_result_for_input(
            zip_code=zip_code,
            service_category=service_category,
            scenario_id=scenario_id,
            title=title,
        )
        for scenario_id, title, zip_code, service_category in SCENARIOS
    ]


def build_demo_result_for_input(
    zip_code: str,
    service_category: str,
    scenario_id: str | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """
    Return one deterministic MVP estimator response for a ZIP/category query.

    This is the callable contract used by both the CLI demo and the Streamlit
    demo app. It uses synthetic fixture data only.
    """
    observations = build_synthetic_observations()
    estimator = GroupedMedianEstimator(min_observations=MIN_OBSERVATIONS)
    estimator.fit(observations)

    assignment = assign_provisional_region_zone(zip_code, county=COUNTY, state=STATE)
    raw_result = estimator.predict(
        item_category=service_category,
        zip_code=zip_code,
        regional_cost_zone=assignment.region_zone_id,
        county=COUNTY,
        state=STATE,
    )
    return format_estimator_result(
        scenario_id=scenario_id or "custom",
        title=title or "Custom estimate",
        service_category=service_category,
        raw_result=raw_result,
        min_observations=MIN_OBSERVATIONS,
    )


def get_demo_service_categories() -> list[str]:
    """Return service categories available in the synthetic demo fixture."""
    observations = build_synthetic_observations()
    return sorted(observations["item_category"].dropna().astype(str).unique())


def print_text_results(results: list[dict[str, Any]]) -> None:
    """Print executive-readable terminal output for the MVP demo."""
    print("RealBooks MVP Regional Rehab-Cost Estimator Demo")
    print("Data note: all rows are synthetic, schema-validated fixture records.")
    print("Goal: ZIP + service category -> estimate, support, fallback path, warnings.")

    for result in results:
        estimate = result["estimate"]
        support = result["support"]
        input_data = result["input"]
        warnings = result["warnings"]

        print(f"\nScenario {result['scenario_id']}: {result['title']}")
        print(f"Input: ZIP {input_data['zip']} | service category {input_data['service_category']}")

        if estimate["predicted_cost"] is None:
            print("Estimate: unavailable")
        else:
            print(
                "Estimate: "
                f"${estimate['predicted_cost']:,.2f} "
                f"(middle range: {format_currency(estimate['low'])} - "
                f"{format_currency(estimate['high'])})"
            )

        print(f"Support level: {support['support_level']}")
        print(f"Support count: {support['support_count']}")
        print(f"Fallback path: {' -> '.join(support['fallback_path'])}")
        print(f"Credibility weight: {support['credibility_weight']:.2f}")

        if warnings:
            print("Warnings:")
            for warning in warnings:
                print(f"- {warning}")
        else:
            print("Warnings: none")


def main() -> None:
    """Run the deterministic MVP estimator demo."""
    parser = argparse.ArgumentParser(description="Run the RealBooks MVP estimator demo.")
    parser.add_argument("--json", action="store_true", help="Emit stable JSON for UI/API demo use.")
    args = parser.parse_args()

    results = build_demo_results()

    if args.json:
        print(json.dumps({"scenarios": results}, indent=2))
        return

    print_text_results(results)


def _cost_records(
    category: str,
    zip_code: str,
    costs: list[float],
    start_index: int,
) -> list[dict[str, Any]]:
    return [
        {
            "observation_id": f"synthetic-{start_index + offset}",
            "service_category": category,
            "zip_code": zip_code,
            "cost_value": cost,
            "cost_unit": "total_project",
            "transaction_date": date(2026, 1, 15),
            "source_type": "live_transaction",
        }
        for offset, cost in enumerate(costs)
    ]


if __name__ == "__main__":
    main()

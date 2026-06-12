"""DEMO — illustrates NON-CANONICAL estimation layers; not the production path.

This script demonstrates the 3-tier seed/external/live blend and the
grouped-median prototype (``modeling/``). These are supporting/legacy layers, not
the canonical estimator. The canonical, auditable estimation entry point is
``realbooks_cost_model.pricing.resolve_price_for_location``. Treat the figures
here as a layer illustration, not a production quote.
"""

import json
from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from realbooks_cost_model.geo.zipcodes import inherit_zone_from_nearest_zip, normalize_zip_code
from realbooks_cost_model.geo.zones import assign_zip_to_initial_zone
from realbooks_cost_model.modeling.cost_estimator import estimate_blended_cost
from realbooks_cost_model.modeling.grouped_estimator import GroupedMedianEstimator
from realbooks_cost_model.modeling.credibility import compute_mvp_credibility_score


def build_demo_result() -> dict:
    """Build a deterministic synthetic demo result for documentation tests."""
    zip_records = pd.DataFrame(
        [
            {"zip_code": "34232", "latitude": 27.318, "longitude": -82.480},
            {"zip_code": "34236", "latitude": 27.336, "longitude": -82.545},
            {"zip_code": "34238", "latitude": 27.235, "longitude": -82.475},
        ]
    )
    zone_assignments = {"34232": "SRQ_CENTRAL_LWR_ADJACENT"}
    estimate = estimate_blended_cost(
        seed_cost=15000.0,
        external_cost=16500.0,
        live_cost=14200.0,
        n_live=15,
        external_weight=0.2,
        k=25,
    )

    return {
        "disclaimer": "All values in this demo are synthetic and for MVP wiring only.",
        "normalized_zip_examples": {
            "whitespace": normalize_zip_code(" 34232 "),
            "integer": normalize_zip_code(34232),
            "zip_plus_four": normalize_zip_code("34236-1234"),
            "leading_zero": normalize_zip_code("03301"),
        },
        "direct_zone_id": assign_zip_to_initial_zone("34232"),
        "sparse_zip": "34238",
        "inherited_zone_id": inherit_zone_from_nearest_zip(
            target_zip="34238",
            zip_records=zip_records,
            zone_assignments=zone_assignments,
        ),
        "seed_cost": 15000.0,
        "external_benchmark_cost": 16500.0,
        "live_cost": 14200.0,
        "n_live": 15,
        "estimate": estimate,
    }


def main() -> None:
    """Print deterministic synthetic MVP diagnostics."""
    result = build_demo_result()
    estimate = result["estimate"]

    print("RealBooks Regional Rehab-Cost MVP Demo")
    print(result["disclaimer"])
    print("\nZIP normalization")
    for label, zip_code in result["normalized_zip_examples"].items():
        print(f"{label}: {zip_code}")

    print("\nProvisional Sarasota zone assignment")
    print(f"direct_zone_id: {result['direct_zone_id']}")
    print("\nSparse ZIP geographic inheritance")
    print(f"sparse_zip: {result['sparse_zip']}")
    print(f"inherited_zone_id: {result['inherited_zone_id']}")

    print("\nSynthetic cost inputs")
    print(f"seed_cost: ${result['seed_cost']:,.2f}")
    print(f"external_benchmark_cost: ${result['external_benchmark_cost']:,.2f}")
    print(f"live_cost: ${result['live_cost']:,.2f}")
    print(f"n_live: {result['n_live']}")

    print("\nBlended estimate diagnostics")
    print(f"prior_cost: ${estimate.prior_cost:,.2f}")
    print(f"live_weight: {estimate.live_weight:.3f}")
    print(f"estimated_cost: ${estimate.estimated_cost:,.2f}")
    print(f"method: {estimate.method}")


def demo():
    # 1. Load the canonical modeling dataset
    data_path = PROJECT_ROOT / "data" / "processed" / "modeling_dataset.csv"
    if not data_path.exists():
        print(f"Error: Run the build_modeling_dataset.py pipeline first. {data_path} not found.")
        return
        
    df = pd.read_csv(data_path)
    
    # 2. Fit the estimator
    print("Fitting empirical grouped-median estimator...")
    estimator = GroupedMedianEstimator(min_observations=5)
    estimator.fit(df)
    
    # 3. Simulate a user query
    query_zip = "34232" # Sarasota
    query_category = "flooring_install"
    
    # 4. Determine zone
    zone = assign_zip_to_initial_zone(query_zip)
    # Mocking a county lookup since we don't have a full geocoder
    county = "Sarasota" if query_zip.startswith("342") else None
    
    # 5. Get empirical estimate with fallback
    raw_estimate = estimator.predict(
        item_category=query_category,
        zip_code=query_zip,
        zone=zone,
        county=county,
        state="FL"
    )
    
    # 6. Apply credibility scoring
    cred_score = compute_mvp_credibility_score(
        n_observations=raw_estimate["observation_count"],
        fallback_level=raw_estimate["fallback_level_used"],
        source_mix={"internal_realbooks": 1.0} # 100% internal for now
    )
    
    # 7. Construct final JSON contract response
    response = {
        "zip_code": query_zip,
        "item_category": query_category,
        "predicted_cost": round(raw_estimate["predicted_cost"], 2) if raw_estimate["predicted_cost"] else None,
        "low_estimate": round(raw_estimate["low_estimate"], 2) if raw_estimate["low_estimate"] else None,
        "high_estimate": round(raw_estimate["high_estimate"], 2) if raw_estimate["high_estimate"] else None,
        "fallback_level_used": raw_estimate["fallback_level_used"],
        "regional_cost_zone": zone,
        "county": county,
        "state": "FL",
        "observation_count": raw_estimate["observation_count"],
        "credibility_score": round(cred_score, 2),
        "credibility_label": raw_estimate["credibility_label"],
        "source_mix": {
            "internal_realbooks": 1.0,
            "external_benchmark": 0.0
        },
        "warnings": raw_estimate["warnings"],
    }
    
    print("\n=== MVP Cost Estimation Output ===")
    print(json.dumps(response, indent=2))
    print("==================================\n")

if __name__ == "__main__":
    main()

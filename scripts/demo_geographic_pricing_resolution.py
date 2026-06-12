from __future__ import annotations

import json
from pathlib import Path
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = PROJECT_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location


OUTPUT_PATH = Path("reports/demo_geographic_pricing_resolution.json")


def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central Sarasota", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47, "coordinate_precision": "zip_centroid"},
            {"zip_code": "34233", "zone_id": "ZONE_A", "zone_name": "Central Sarasota", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.29, "longitude": -82.47, "coordinate_precision": "zip_centroid"},
            {"zip_code": "34234", "zone_id": "ZONE_B", "zone_name": "North Sarasota", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.35, "longitude": -82.54, "coordinate_precision": "zip_centroid"},
        ]
    )


def _transactions() -> pd.DataFrame:
    rows = []
    for idx in range(30):
        rows.append({"service_category": "flooring", "zip_code": "34232", "zone_id": "ZONE_A", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "state": "FL", "observed_cost": 8000 + idx * 20})
    for idx in range(12):
        rows.append({"service_category": "painting", "zip_code": "34232", "zone_id": "ZONE_A", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "state": "FL", "observed_cost": 3000 + idx * 10})
    for idx in range(3):
        rows.append({"service_category": "drywall", "zip_code": "99999", "zone_id": "OTHER", "county_fips": "99999", "county_name": "Other", "cbsa_code": "99999", "state": "FL", "observed_cost": 4500 + idx * 100})
    return pd.DataFrame(rows)


def main() -> int:
    transactions = _transactions()
    reference = _geo_reference()
    examples = [
        ("strong_zip_support", resolve_price_for_location("flooring", "34232", transactions, reference)),
        ("sparse_zip_fallback", resolve_price_for_location("painting", "34233", transactions, reference)),
        ("baseline_only", resolve_price_for_location("drywall", "34232", transactions, reference)),
    ]
    payload = {"examples": [{"scenario": scenario, "result": result} for scenario, result in examples]}
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    for scenario, result in examples:
        print(f"\n{scenario}")
        print(f"  level: {result['selected_geo_level']}")
        print(f"  method: {result['assignment_method']}")
        print(f"  estimate: {result['final_estimate']}")
        print(f"  warnings: {'; '.join(result['warnings'])}")
    print(f"\nWrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

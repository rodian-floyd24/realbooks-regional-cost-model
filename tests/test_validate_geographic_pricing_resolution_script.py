import json
import importlib.util
from pathlib import Path

import pandas as pd

SCRIPT_PATH = Path("scripts/validate_geographic_pricing_resolution.py")
spec = importlib.util.spec_from_file_location("validate_geographic_pricing_resolution", SCRIPT_PATH)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

calculate_metrics = module.calculate_metrics
run_validation = module.run_validation


def test_metric_functions_work():
    metrics = calculate_metrics(pd.Series([100, 200]), pd.Series([110, 190]))

    assert metrics["mae"] == 10
    assert metrics["coverage_rate"] == 1.0


def test_small_synthetic_dataset_produces_expected_output_structure(tmp_path):
    input_path = tmp_path / "transactions.csv"
    report_path = tmp_path / "report.md"
    json_path = tmp_path / "report.json"
    pd.DataFrame(
        [
            {"service_category": "painting", "zip_code": "34232", "zone_id": "Z", "county_name": "Sarasota", "cbsa_code": "35840", "observed_cost": 100},
            {"service_category": "painting", "zip_code": "34232", "zone_id": "Z", "county_name": "Sarasota", "cbsa_code": "35840", "observed_cost": 120},
            {"service_category": "plumbing", "zip_code": "34233", "zone_id": "Z", "county_name": "Sarasota", "cbsa_code": "35840", "observed_cost": 200},
        ]
    ).to_csv(input_path, index=False)

    payload = run_validation(input_path, report_path, json_path)

    assert payload["status"] == "ok"
    assert "strategy_comparison" in payload
    assert report_path.exists()
    assert json.loads(json_path.read_text())["status"] == "ok"


def test_missing_input_fails_gracefully(tmp_path):
    payload = run_validation(tmp_path / "missing.csv", tmp_path / "report.md", tmp_path / "report.json")

    assert payload["status"] == "missing_input"
    assert "Input data not found" in payload["message"]

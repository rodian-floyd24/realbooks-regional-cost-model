import json
import subprocess
import sys

import pandas as pd
import pytest

from realbooks_cost_model.models.baseline_estimators import (
    K5MVPBaselineEstimator,
    evaluate_k5_estimator,
    format_prediction_result,
)


def _sample_transactions() -> pd.DataFrame:
    rows = []
    for i in range(30):
        rows.append(
            {
                "observation_id": f"paint_zip_{i}",
                "amount": 100 + i,
                "service_category": "painting",
                "sub_category": "interior",
                "zip_code": "34232",
                "region_zone_id": "SRQ_CENTRAL_LWR_ADJACENT",
                "region_zone_name": "Central Sarasota / Lakewood Ranch-adjacent",
                "geo_assignment_method": "zip_exact",
                "county": "Sarasota",
                "city": "Sarasota",
                "property_type": "single_family",
                "cost_unit": "total_project",
                "property_id": f"prop_{i % 6}",
            }
        )
    for i in range(12):
        rows.append(
            {
                "observation_id": f"paint_region_{i}",
                "amount": 200 + i,
                "service_category": "painting",
                "sub_category": "exterior",
                "zip_code": "34275",
                "region_zone_id": "SRQ_VENICE_OSPREY_NOKOMIS",
                "region_zone_name": "Venice / Osprey / Nokomis",
                "geo_assignment_method": "zip_exact",
                "county": "Sarasota",
                "city": "Nokomis",
                "property_type": "single_family",
                "cost_unit": "total_project",
                "property_id": f"prop_{i % 4}",
            }
        )
    for i in range(6):
        rows.append(
            {
                "observation_id": f"plumbing_{i}",
                "amount": 400 + i * 20,
                "service_category": "plumbing",
                "sub_category": "repair",
                "zip_code": "34293",
                "region_zone_id": "SRQ_VENICE_OSPREY_NOKOMIS",
                "region_zone_name": "Venice / Osprey / Nokomis",
                "geo_assignment_method": "zip_exact",
                "county": "Sarasota",
                "city": "Venice",
                "property_type": "single_family",
                "cost_unit": "total_project",
                "property_id": f"prop_plumb_{i % 3}",
            }
        )
    return pd.DataFrame(rows)


def test_fallback_selects_most_specific_supported_level():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    result = estimator.predict("painting", "34232", sub_category="interior")
    payload = result.to_dict()

    assert result.fallback_level_used == "service_subcategory_zip"
    assert result.support_count == 30
    assert result.support_class == "high support"
    assert result.item_category == "painting"
    assert result.zip_code == "34232"
    assert result.predicted_cost == result.estimated_cost
    assert result.low_estimate <= result.estimated_cost <= result.high_estimate
    assert result.county is None
    assert result.state == "FL"
    assert result.regional_cost_zone == "SRQ_CENTRAL_LWR_ADJACENT"
    assert result.credibility_label in {"low", "moderate", "moderate_high", "high"}
    assert result.source_mix == {"internal_realbooks": 1.0, "external_benchmark": 0.0}
    assert {
        "predicted_cost",
        "source_mix",
        "credibility_score",
        "credibility_label",
        "county",
        "state",
        "warnings",
        "fallback_path",
        "limitations",
    }.issubset(payload)
    assert "estimated_cost" not in payload


def test_fallback_diagnostics_expose_deterministic_pricing_hierarchy():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    diagnostics = estimator.fallback_diagnostics("painting", "34232", sub_category="interior")

    assert list(diagnostics["fallback_level"]) == [
        "service_subcategory_zip",
        "service_subcategory_region",
        "service_zip",
        "service_region",
        "service_county",
        "service_category",
        "global",
    ]
    selected = diagnostics[diagnostics["selected"]].iloc[0]
    assert selected["fallback_level"] == "service_subcategory_zip"
    assert selected["support_count"] == 30


def test_region_category_fallback_when_zip_subcategory_is_unseen():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    result = estimator.predict(
        "painting",
        "99999",
        sub_category="exterior",
        region_zone_id="SRQ_VENICE_OSPREY_NOKOMIS",
        county="Sarasota",
    )

    assert result.fallback_level_used == "service_subcategory_region"
    assert result.support_count == 12
    assert "ZIP is unseen" in " ".join(result.warnings)


def test_service_category_fallback_when_local_groups_are_sparse():
    data = _sample_transactions()
    extra = []
    for i in range(10):
        extra.append(
            {
                "observation_id": f"plumbing_other_{i}",
                "amount": 300 + i,
                "service_category": "plumbing",
                "sub_category": "install",
                "zip_code": "34224",
                "region_zone_id": "SRQ_NORTH_PORT_ENGLEWOOD_SOUTH",
                "region_zone_name": "North Port / Englewood / Southern Sarasota County",
                "geo_assignment_method": "zip_exact",
                "county": "Charlotte",
                "city": "Port Charlotte",
                "property_type": "single_family",
                "cost_unit": "total_project",
                "property_id": f"prop_other_{i % 3}",
            }
        )
    data = pd.concat([data, pd.DataFrame(extra)], ignore_index=True)
    estimator = K5MVPBaselineEstimator(min_support=10).fit(data)

    result = estimator.predict(
        "plumbing",
        "34293",
        sub_category="repair",
        region_zone_id="SRQ_VENICE_OSPREY_NOKOMIS",
        county="Sarasota",
    )

    assert result.fallback_level_used == "service_category"
    assert result.support_count == 16
    assert "Fallback reached only service_category." in result.warnings


def test_global_median_fallback_for_unseen_category():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    result = estimator.predict("roofing", "34232", sub_category="shingles")

    assert result.fallback_level_used == "global"
    assert result.support_count == len(_sample_transactions())
    assert any("Service category is unseen" in warning for warning in result.warnings)
    assert "Fallback reached global median." in result.warnings


def test_sparse_support_warning_and_cli_formatting():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    result = estimator.predict("plumbing", "34293", sub_category="repair")
    text = format_prediction_result(result)

    assert result.support_class == "low support"
    assert "ZIP/category support is below k=25." in result.warnings
    assert "Estimated cost:" in text
    assert "Evidence:" in text
    assert "Fallback:" in text
    assert "Region zone:" in text
    assert "Limitations:" in text


def test_invalid_zip_and_missing_service_category_raise_clear_errors():
    estimator = K5MVPBaselineEstimator().fit(_sample_transactions())

    with pytest.raises(ValueError, match="zip_code is required"):
        estimator.predict("painting", "not-a-zip")

    with pytest.raises(ValueError, match="service_category is required"):
        estimator.predict(" ", "34232")


def test_evaluation_writes_report_and_grouped_output(tmp_path):
    input_path = tmp_path / "cleaned.csv"
    report_path = tmp_path / "reports" / "eval.md"
    table_path = tmp_path / "reports" / "tables" / "eval.csv"
    _sample_transactions().to_csv(input_path, index=False)

    evaluation = evaluate_k5_estimator(input_path, report_path, table_path)

    assert report_path.exists()
    assert table_path.exists()
    assert "credibility_weighted_fallback" in set(evaluation["model"])
    assert any(evaluation["split"].str.startswith("group_property_id"))
    report_text = report_path.read_text()
    assert "## Primary Evaluation: Grouped Property Validation" in report_text
    assert report_text.index("## Primary Evaluation: Grouped Property Validation") < report_text.index("## Secondary Evaluation: Random 80/20 Split")
    assert "## Model Selection Conclusion" in report_text
    assert "service-category median currently has the lowest MAE" in report_text
    assert "does not support claiming that the credibility-weighted estimator is more accurate" in report_text
    assert "This estimator is an internal MVP decision-support tool" in report_text


def test_cli_smoke_json_output(tmp_path):
    input_path = tmp_path / "cleaned.csv"
    _sample_transactions().to_csv(input_path, index=False)

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/estimate_k5_cost.py",
            "--input",
            str(input_path),
            "--service-category",
            "painting",
            "--sub-category",
            "interior",
            "--zip-code",
            "34232",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(completed.stdout)

    assert payload["predicted_cost"] > 0
    assert "estimated_cost" not in payload
    assert payload["item_category"] == "painting"
    assert payload["state"] == "FL"
    assert payload["source_mix"] == {"internal_realbooks": 1.0, "external_benchmark": 0.0}
    assert isinstance(payload["warnings"], list)
    assert isinstance(payload["fallback_path"], list)
    assert payload["credibility_label"] in {"low", "moderate", "moderate_high", "high"}
    assert payload["method"] == "credibility_weighted"
    assert payload["fallback_level_used"] == "service_subcategory_zip"


def test_default_state_is_configurable_for_non_florida_queries():
    estimator = K5MVPBaselineEstimator(default_state="GA").fit(_sample_transactions())

    result = estimator.predict(
        "painting",
        "34232",
        sub_category="interior",
        region_zone_id="SRQ_CENTRAL_LWR_ADJACENT",
    )

    assert result.state == "GA"
    assert not any("Florida/K5" in warning for warning in result.warnings)


def test_cli_smoke_text_output_and_common_error(tmp_path):
    input_path = tmp_path / "cleaned.csv"
    _sample_transactions().to_csv(input_path, index=False)

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/estimate_k5_cost.py",
            "--input",
            str(input_path),
            "--service-category",
            "painting",
            "--sub-category",
            "interior",
            "--zip-code",
            "34232",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "Evidence:" in completed.stdout
    assert "Fallback:" in completed.stdout
    assert "Warnings:" in completed.stdout
    assert "Limitations:" in completed.stdout

    failed = subprocess.run(
        [
            sys.executable,
            "scripts/estimate_k5_cost.py",
            "--input",
            str(input_path),
            "--service-category",
            "painting",
            "--zip-code",
            "bad-zip",
        ],
        capture_output=True,
        text=True,
    )

    assert failed.returncode != 0
    assert "error:" in failed.stderr
    assert "Traceback" not in failed.stderr


def test_estimator_documentation_contains_benchmark_and_limitation_language():
    docs_text = open("docs/methodology/k5_mvp_cost_estimator.md", encoding="utf-8").read()

    assert "Returned Fields" in docs_text
    assert "Current benchmark summary" in docs_text
    assert "service-category median currently has the lowest MAE" in docs_text
    assert "does not support claiming that the credibility-weighted estimator is more accurate" in docs_text
    assert "This estimator is an internal MVP decision-support tool" in docs_text

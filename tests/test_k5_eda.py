import pandas as pd

from realbooks_cost_model.analysis.k5_eda import (
    build_categorical_profile,
    classify_support,
    distribution_stats,
    prepare_analysis_fields,
    run_k5_eda,
)


def _sample_eda_dataframe(row_count: int = 40) -> pd.DataFrame:
    rows = []
    for index in range(row_count):
        service_category = "repairs_maintenance" if index % 2 == 0 else "contractor_labor"
        rows.append(
            {
                "observation_id": f"obs_{index:03d}",
                "amount": float(50 + index * 10 + (index % 5) * 100),
                "service_category": service_category,
                "sub_category": "general_materials" if index % 3 else "handyman",
                "state": "FL",
                "county": "Sarasota",
                "zip_code": "34232" if index % 4 else "34275",
                "transaction_date": f"2023-{(index % 12) + 1:02d}-01",
                "project_id": None,
                "property_id": f"prop_{index % 8}",
                "vendor_id": f"vendor_{index % 6}",
                "source_type": "live_transaction",
                "cost_unit": "total_project",
                "property_type": "single_family",
                "metro_area": "North Port-Sarasota-Bradenton",
                "city": "Sarasota",
                "notes": "[REDACTED_FOR_PRIVACY]",
                "notes_present": True,
                "region_zone_id": "SRQ_CENTRAL_LWR_ADJACENT" if index % 4 else "SRQ_VENICE_OSPREY_NOKOMIS",
                "region_zone_name": "Test Zone",
                "geo_assignment_method": "zip_exact",
                "service_category_zip_count": 20 if index % 4 else 10,
                "is_sparse_service_category_zip": index % 4 == 0,
            }
        )
    return pd.DataFrame(rows)


def test_support_classification_uses_k_25_engineering_threshold():
    assert classify_support(25) == "high support"
    assert classify_support(10) == "medium support"
    assert classify_support(3) == "low support"
    assert classify_support(2) == "sparse"


def test_distribution_stats_reports_skew_inputs():
    stats = distribution_stats(pd.Series([1, 2, 3, 100]))

    assert stats["count"] == 4
    assert stats["median"] == 2.5
    assert stats["max"] == 100
    assert "skewness" in stats
    assert "kurtosis" in stats


def test_prepare_analysis_fields_adds_log_amount_and_category_adjusted_residuals():
    prepared = prepare_analysis_fields(_sample_eda_dataframe(8))

    assert "log_amount" in prepared.columns
    assert "transaction_month" in prepared.columns
    assert "category_adjusted_residual" in prepared.columns
    assert prepared["zip_code"].dtype.name == "string"


def test_categorical_profile_reports_sparse_level_counts():
    prepared = prepare_analysis_fields(_sample_eda_dataframe(12))
    profile = build_categorical_profile(prepared)
    service_row = profile.loc[profile["column"] == "service_category"].iloc[0]

    assert service_row["unique_levels"] == 2
    assert service_row["levels_lt_10"] == 2


def test_run_k5_eda_writes_expected_reports_tables_and_figures(tmp_path):
    input_path = tmp_path / "cleaned.csv"
    reports_dir = tmp_path / "reports"
    _sample_eda_dataframe(40).to_csv(input_path, index=False)

    payload = run_k5_eda(input_path=input_path, fallback_workbook=tmp_path / "missing.xlsx", reports_dir=reports_dir)

    assert payload["data_profile"]["row_count"] == 40
    assert (reports_dir / "k5_historical_transactions_eda_report.md").exists()
    assert (reports_dir / "k5_model_suitability_recommendations.md").exists()
    assert (reports_dir / "k5_feature_leakage_review.md").exists()
    assert (reports_dir / "k5_baseline_model_diagnostics.md").exists()
    assert (reports_dir / "k5_eda_profile.json").exists()
    assert (reports_dir / "tables" / "baseline_model_diagnostics.csv").exists()
    assert (reports_dir / "tables" / "error_by_service_category.csv").exists()
    assert (reports_dir / "figures" / "amount_histogram.png").exists()

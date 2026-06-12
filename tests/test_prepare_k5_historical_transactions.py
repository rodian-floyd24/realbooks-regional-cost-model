import pandas as pd
import pytest

from realbooks_cost_model.pipelines.prepare_k5_historical_transactions import (
    add_provisional_region_assignments,
    build_quality_summary,
    normalize_historical_transactions,
    prepare_k5_historical_transactions,
    validate_historical_transactions,
)


def _valid_record(**overrides):
    record = {
        "observation_id": "obs_1",
        "amount": 1200,
        "service_category": " Contractor Labor ",
        "sub_category": "General Contractor",
        "state": "fl",
        "county": "Sarasota",
        "zip_code": "34232",
        "transaction_date": "2023-01-02",
        "project_id": "proj_1",
        "property_id": "prop_1",
        "vendor_id": "vendor_1",
        "source_type": "Live Transaction",
        "cost_unit": "Total Project",
        "property_type": "Single Family",
        "metro_area": "North Port-Sarasota-Bradenton",
        "city": "Sarasota",
        "notes": "Call 941-555-1212 or test@example.com ref 123456789",
    }
    record.update(overrides)
    return record


def test_normalize_historical_transactions_normalizes_zip_dates_categories_and_notes():
    dataframe = pd.DataFrame(
        [
            _valid_record(
                zip_code=" 03301 ",
                service_category="Repairs & Maintenance",
                sub_category="General Materials",
                transaction_date="2023/02/03",
            ),
            _valid_record(observation_id="obs_2", zip_code="34232-1234"),
            _valid_record(observation_id="obs_3", zip_code=34232),
        ]
    )

    normalized = normalize_historical_transactions(dataframe)

    assert list(normalized["zip_code"]) == ["03301", "34232", "34232"]
    assert normalized.loc[0, "service_category"] == "repairs_maintenance"
    assert normalized.loc[0, "sub_category"] == "general_materials"
    assert normalized.loc[0, "state"] == "FL"
    assert normalized.loc[0, "transaction_date"].isoformat() == "2023-02-03"
    assert normalized.loc[0, "notes"] == "[REDACTED_FOR_PRIVACY]"
    assert normalized.loc[0, "notes_present"]


def test_validate_historical_transactions_accepts_valid_normalized_data():
    normalized = normalize_historical_transactions(pd.DataFrame([_valid_record()]))

    validate_historical_transactions(normalized)


def test_validate_historical_transactions_fails_missing_required_column():
    normalized = normalize_historical_transactions(pd.DataFrame([_valid_record()])).drop(columns=["amount"])

    with pytest.raises(ValueError, match="Missing required columns"):
        validate_historical_transactions(normalized)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("amount", "not-a-number", "amount must be numeric"),
        ("amount", -1, "amount cannot be negative"),
        ("transaction_date", "not-a-date", "transaction_date must be parseable"),
        ("source_type", "spreadsheet", "Unsupported source_type"),
        ("cost_unit", "job", "Unsupported cost_unit"),
        ("service_category", " ", "service_category is required"),
    ],
)
def test_validate_historical_transactions_reports_invalid_values(field, value, message):
    normalized = normalize_historical_transactions(pd.DataFrame([_valid_record(**{field: value})]))

    with pytest.raises(ValueError, match=message):
        validate_historical_transactions(normalized)


def test_validate_historical_transactions_detects_duplicate_observation_ids():
    normalized = normalize_historical_transactions(
        pd.DataFrame(
            [
                _valid_record(observation_id="dup"),
                _valid_record(observation_id="dup", zip_code="34236"),
            ]
        )
    )

    with pytest.raises(ValueError, match="Duplicate observation_id"):
        validate_historical_transactions(normalized)


def test_add_provisional_region_assignments_exact_county_and_unknown():
    normalized = normalize_historical_transactions(
        pd.DataFrame(
            [
                _valid_record(observation_id="exact", zip_code="34232"),
                _valid_record(observation_id="county", zip_code="34999", city="Unknown"),
                _valid_record(
                    observation_id="unknown",
                    zip_code="90210",
                    city="Beverly Hills",
                    county="Los Angeles",
                    state="CA",
                ),
            ]
        )
    )

    assigned = add_provisional_region_assignments(normalized)

    assert assigned.loc[0, "region_zone_id"] == "SRQ_CENTRAL_LWR_ADJACENT"
    assert assigned.loc[0, "geo_assignment_method"] == "zip_exact"
    assert assigned.loc[1, "region_zone_id"] == "SARASOTA_COUNTY_GENERAL"
    assert assigned.loc[1, "geo_assignment_method"] == "county_fallback"
    assert assigned.loc[2, "region_zone_id"] == "UNKNOWN"
    assert assigned.loc[2, "geo_assignment_method"] == "unknown"


def test_build_quality_summary_includes_counts_and_sparse_combinations():
    normalized = normalize_historical_transactions(
        pd.DataFrame(
            [
                _valid_record(observation_id="obs_1", service_category="Paint", zip_code="34232"),
                _valid_record(observation_id="obs_2", service_category="Paint", zip_code="34232"),
            ]
        )
    )
    assigned = add_provisional_region_assignments(normalized)

    summary = build_quality_summary(assigned, threshold=25)

    assert summary["row_count"] == 2
    assert summary["total_amount"] == 2400.0
    assert summary["counts"]["service_category"]["paint"] == 2
    assert summary["geo_assignment_method_counts"]["zip_exact"] == 2
    assert summary["date_range"] == {"min": "2023-01-02", "max": "2023-01-02"}
    assert summary["sparse_service_category_zip_combinations"][0]["observation_count"] == 2


def test_prepare_k5_historical_transactions_writes_cleaned_output_and_report(tmp_path):
    input_path = tmp_path / "k5.xlsx"
    output_path = tmp_path / "processed" / "cleaned.csv"
    report_path = tmp_path / "reports" / "summary.md"
    pd.DataFrame([_valid_record()]).to_excel(input_path, sheet_name="historical_transactions", index=False)

    result = prepare_k5_historical_transactions(input_path, output_path, report_path)
    written = pd.read_csv(output_path, dtype={"zip_code": "string"})

    assert len(result.cleaned_dataframe) == 1
    assert output_path.exists()
    assert report_path.exists()
    assert written.loc[0, "zip_code"] == "34232"
    assert written.loc[0, "region_zone_id"] == "SRQ_CENTRAL_LWR_ADJACENT"
    assert written.loc[0, "is_sparse_service_category_zip"]
    report_text = report_path.read_text()
    assert "Source Lineage and Row Count Reconciliation" in report_text
    assert "aaron_transactions_original.csv" in report_text
    assert "1,400 rows" in report_text
    assert "1,169 records" in report_text
    assert "MVP Limitations" in report_text

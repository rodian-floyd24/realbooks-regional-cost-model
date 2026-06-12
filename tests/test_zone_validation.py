import pandas as pd

from realbooks_cost_model.geo.geo_crosswalks import built_in_k5_zip_crosswalk
from realbooks_cost_model.geo.taxonomy import GeoValidationStatus
from realbooks_cost_model.geo.validated_zones import ValidatedZoneAssignment, assign_validated_zone
from realbooks_cost_model.geo.zone_validation import (
    LIMITATION_LANGUAGE,
    build_zone_recommendations,
    render_geographic_validation_report,
    run_k5_geographic_zone_validation,
    validate_k5_zips,
    validate_provisional_zones,
)
from realbooks_cost_model.models.baseline_estimators import K5MVPBaselineEstimator


def _sample_transactions() -> pd.DataFrame:
    rows = []
    for index in range(30):
        rows.append(
            {
                "observation_id": f"obs_{index}",
                "amount": 100 + index,
                "service_category": "repairs_maintenance",
                "sub_category": "general_materials",
                "zip_code": "34293",
                "county": "Sarasota",
                "city": "Venice",
                "region_zone_id": "SRQ_VENICE_OSPREY_NOKOMIS",
                "region_zone_name": "Venice / Osprey / Nokomis",
                "geo_assignment_method": "zip_exact",
                "property_id": f"prop_{index % 5}",
            }
        )
    for index in range(4):
        rows.append(
            {
                "observation_id": f"obs_sparse_{index}",
                "amount": 200 + index,
                "service_category": "utilities",
                "sub_category": "municipal",
                "zip_code": "33952",
                "county": "Charlotte",
                "city": "Port Charlotte",
                "region_zone_id": "FL_GENERAL",
                "region_zone_name": "Florida General",
                "geo_assignment_method": "state_fallback",
                "property_id": f"prop_sparse_{index}",
            }
        )
    return pd.DataFrame(rows)


def test_k5_zip_validation_status_assignment_and_missing_zip_reference():
    transactions = pd.concat(
        [
            _sample_transactions(),
            pd.DataFrame(
                [
                    {
                        "observation_id": "missing_ref",
                        "amount": 50,
                        "service_category": "test",
                        "sub_category": "test",
                        "zip_code": "99999",
                        "county": "Sarasota",
                        "city": "Nowhere",
                        "region_zone_id": "UNKNOWN",
                        "region_zone_name": "Unknown",
                        "geo_assignment_method": "unknown",
                        "property_id": "prop_missing",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    validation = validate_k5_zips(transactions, built_in_k5_zip_crosswalk())

    assert (
        validation.loc[validation["zip_code"] == "34293", "validation_status"].iloc[0]
        == GeoValidationStatus.ADMINISTRATIVELY_VALIDATED.value
    )
    assert validation.loc[validation["zip_code"] == "99999", "validation_status"].iloc[0] == "insufficient_reference_data"


def test_provisional_zone_validation_flags_state_fallback_and_support():
    transactions = _sample_transactions()
    crosswalk = built_in_k5_zip_crosswalk()
    zip_validation = validate_k5_zips(transactions, crosswalk)
    zone_summary = validate_provisional_zones(transactions, zip_validation, crosswalk)

    sparse_zone = zone_summary.loc[zone_summary["region_zone_id"] == "FL_GENERAL"].iloc[0]

    assert sparse_zone["support_class"] == "low support"
    assert "contains_state_fallback_assignment" in sparse_zone["issue_flags"]


def test_zone_recommendation_logic_marks_manual_review_and_merge():
    zone_summary = pd.DataFrame(
        [
            {
                "region_zone_id": "FL_GENERAL",
                "transaction_count": 3,
                "support_class": "low support",
                "geographic_validation_status": "needs_review",
                "issue_flags": "contains_state_fallback_assignment",
            },
            {
                "region_zone_id": "ZONE_A",
                "transaction_count": 100,
                "support_class": "high support",
                "geographic_validation_status": "needs_review",
                "issue_flags": "none",
            },
        ]
    )
    performance = pd.DataFrame(
        [
            {"model": "service_category_median", "split": "group_property_id_fold_1", "mae": 100},
            {"model": "service_region_zone_median", "split": "group_property_id_fold_1", "mae": 120},
        ]
    )

    recommendations = build_zone_recommendations(zone_summary, performance)

    assert recommendations.loc[recommendations["region_zone_id"] == "FL_GENERAL", "recommendation"].iloc[0] == "manual_review_required"
    assert recommendations.loc[recommendations["region_zone_id"] == "ZONE_A", "recommendation"].iloc[0] == "merge_with_neighbor"


def test_validated_zone_assignment_serializes_and_flags_multi_county():
    assignment = assign_validated_zone("34243", current_zone_id="SRQ_CENTRAL_LWR_ADJACENT", transaction_count=218)
    payload = assignment.to_dict()

    assert isinstance(assignment, ValidatedZoneAssignment)
    assert payload["zip_code"] == "34243"
    assert payload["assignment_method"] == "authoritative_zip_multi_county"
    assert payload["geographic_validation_status"] == GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING.value
    assert "multiple counties" in " ".join(payload["warnings"])


def test_run_validation_writes_reports_and_required_language(tmp_path):
    input_path = tmp_path / "cleaned.csv"
    _sample_transactions().to_csv(input_path, index=False)
    result = run_k5_geographic_zone_validation(input_path, reports_dir=tmp_path / "reports")
    report_text = (tmp_path / "reports" / "k5_geographic_zone_validation.md").read_text()

    assert not result["geographic_performance"].empty
    assert (tmp_path / "reports" / "tables" / "k5_zip_county_cbsa_crosswalk.csv").exists()
    assert LIMITATION_LANGUAGE in report_text
    assert "ZCTAs are approximate ZIP representations" in report_text


def test_estimator_warnings_include_validation_metadata_when_outputs_exist(tmp_path, monkeypatch):
    reports = tmp_path / "reports" / "tables"
    reports.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "zip_code": "34243",
                "validation_status": GeoValidationStatus.ADMIN_VALIDATED_WITH_WARNING.value,
                "is_multi_county_zip": True,
            }
        ]
    ).to_csv(reports / "k5_zone_support_diagnostics.csv", index=False)
    pd.DataFrame(
        [
            {
                "region_zone_id": "SRQ_CENTRAL_LWR_ADJACENT",
                "statistical_validation_status": "does_not_improve_grouped_mae",
                "support_class": "high support",
                "recommendation": "merge_with_neighbor",
            }
        ]
    ).to_csv(reports / "k5_zone_recommendations.csv", index=False)
    monkeypatch.chdir(tmp_path)

    estimator = K5MVPBaselineEstimator().fit(
        pd.DataFrame(
            [
                {
                    "amount": 100 + i,
                    "service_category": "paint",
                    "sub_category": "interior",
                    "zip_code": "34243",
                    "region_zone_id": "SRQ_CENTRAL_LWR_ADJACENT",
                    "county": "Sarasota",
                    "city": "Sarasota",
                }
                for i in range(5)
            ]
        )
    )
    result = estimator.predict("paint", "34243", sub_category="interior", region_zone_id="SRQ_CENTRAL_LWR_ADJACENT")
    warning_text = " ".join(result.warnings)

    assert "ZIP is validated against authoritative/documented crosswalk." in warning_text
    assert "ZIP crosses multiple counties" in warning_text
    assert "Geographic grouping has not improved grouped-validation error." in warning_text

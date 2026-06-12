import pandas as pd

from realbooks_cost_model.evaluation.candidate_zone_evaluation import (
    evaluate_candidate_pricing_zones,
    write_candidate_zone_report,
)
from realbooks_cost_model.geo.zone_promotion_policy import ZoneValidationStatus


def _candidate_rows(include_grouping: bool = True) -> pd.DataFrame:
    rows = []
    dates = pd.date_range("2025-01-01", periods=80, freq="7D")
    vendors = ["v1", "v2", "v3", "v4"]
    for index in range(40):
        row = {
            "amount": 100 + index % 5,
            "service_category": "painting",
            "subcategory": "exterior_painting",
            "zip_code": "34232",
            "candidate_pricing_zone": "CAND_SARASOTA_CORE_COASTAL",
        }
        if include_grouping:
            row.update(
                {
                    "vendor_id": vendors[index % len(vendors)],
                    "property_id": f"p{index % 12}",
                    "transaction_date": dates[index].date().isoformat(),
                }
            )
        rows.append(row)
    for index in range(40):
        row = {
            "amount": 160 + index % 5,
            "service_category": "painting",
            "subcategory": "exterior_painting",
            "zip_code": "34293",
            "candidate_pricing_zone": "CAND_VENICE_SOUTH_SARASOTA",
        }
        if include_grouping:
            row.update(
                {
                    "vendor_id": vendors[index % len(vendors)],
                    "property_id": f"p{index % 12}",
                    "transaction_date": dates[index + 40].date().isoformat(),
                }
            )
        rows.append(row)
    return pd.DataFrame(rows)


def test_zone_validation_is_category_specific():
    df = _candidate_rows()
    df.loc[len(df)] = {
        "amount": 500,
        "service_category": "plumbing",
        "subcategory": "plumbing_repair",
        "zip_code": "34232",
        "candidate_pricing_zone": "CAND_SARASOTA_CORE_COASTAL",
        "vendor_id": "v1",
        "property_id": "p1",
        "transaction_date": "2025-01-01",
    }

    report = evaluate_candidate_pricing_zones(df)
    pairs = set(zip(report.validation_results["zone_id"], report.validation_results["service_category"]))

    assert ("CAND_SARASOTA_CORE_COASTAL", "painting") in pairs
    assert ("CAND_SARASOTA_CORE_COASTAL", "plumbing") in pairs


def test_evaluation_reports_missing_grouping_fields_instead_of_failing():
    report = evaluate_candidate_pricing_zones(_candidate_rows(include_grouping=False))

    assert any("vendor" in item.lower() for item in report.limitations)
    assert any("temporal" in item.lower() for item in report.limitations)


def test_bootstrap_interval_is_insufficient_when_sparse():
    report = evaluate_candidate_pricing_zones(_candidate_rows().head(5))

    if not report.validation_results.empty:
        assert set(report.validation_results["uncertainty_label"]) == {"insufficient_support"}


def test_validation_report_includes_direct_conclusion_and_limitations(tmp_path):
    report = evaluate_candidate_pricing_zones(_candidate_rows(include_grouping=False))
    paths = write_candidate_zone_report(report, tmp_path)
    text = paths["markdown"].read_text()

    assert text.startswith("# Candidate Pricing Zone Validation")
    assert "Conclusion:" in text
    assert "Limitations" in text
    assert paths["json"].exists()


def test_candidate_zones_remain_experimental_or_under_review_without_business_explanation():
    report = evaluate_candidate_pricing_zones(_candidate_rows())

    assert not report.validation_results.empty
    assert ZoneValidationStatus.CANONICAL_VALIDATED.value not in set(report.validation_results["validation_status"])
    assert "business_explanation_required" in ";".join(
        ";".join(blockers) if isinstance(blockers, (list, tuple)) else str(blockers)
        for blockers in report.validation_results["promotion_blockers"]
    )

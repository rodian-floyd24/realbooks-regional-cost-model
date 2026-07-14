import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_triage_dataset import EXPECTED_RECEIPT_REPORTS  # noqa: E402
from scripts.extract_angi_provider_listings import EXPECTED_LISTING_COUNT  # noqa: E402


def _all_false(series: pd.Series) -> bool:
    return series.astype(str).str.lower().eq("false").all()


def test_all_supplied_expense_reports_are_in_expected_inventory():
    assert len(EXPECTED_RECEIPT_REPORTS) == 14
    assert len(set(EXPECTED_RECEIPT_REPORTS)) == 14
    assert "ExpenseReportR003g54KCewLKenwood.pdf" in EXPECTED_RECEIPT_REPORTS
    assert "ExpenseReportR00HFRd0WuiJCharlotte.pdf" in EXPECTED_RECEIPT_REPORTS
    assert "ExpenseReportR00JgxUeXQT1110369thAve.pdf" in EXPECTED_RECEIPT_REPORTS
    assert "ExpenseReportR00f1IGpLU0yEnglewood (1).pdf" in EXPECTED_RECEIPT_REPORTS


def test_combined_workbook_outputs_have_safe_roles_and_expected_counts():
    house = pd.read_csv(ROOT / "data/external/house_remodel_cost_benchmarks.csv")
    property_schema = pd.read_csv(ROOT / "data/reference/property_blueprint_calculator_schema.csv")
    source_comparison = pd.read_csv(ROOT / "data/reference/external_cost_source_comparison.csv")

    assert len(house) == 30
    assert house["source_name"].eq("House Remodel Cost").all()
    assert house["cost_role"].eq("benchmark_prior").all()
    assert _all_false(house["eligible_for_training_truth"])

    assert len(property_schema) == 14
    assert property_schema["cost_role"].eq("scope_structure_prior").all()
    assert _all_false(property_schema["eligible_for_training_truth"])

    assert len(source_comparison) == 3
    assert source_comparison["cost_role"].eq("source_governance_reference").all()
    assert _all_false(source_comparison["eligible_for_training_truth"])


def test_house_remodel_ranges_reach_canonical_benchmark_inventory_only():
    benchmarks = pd.read_csv(ROOT / "outputs/canonical_expenses/external_benchmarks.csv")
    house = benchmarks[benchmarks["benchmark_id"].str.startswith("house_remodel_")]

    assert len(house) == 30
    assert house["observed_or_benchmark"].eq("benchmark").all()
    assert house["cost_role"].eq("benchmark_prior").all()
    assert _all_false(house["eligible_for_training_truth"])


def test_duplicate_cost_to_renovate_inputs_are_reconciled_not_appended():
    summary = json.loads(
        (ROOT / "data/reference/renovation_cost_sources_reconciliation.json").read_text()
    )

    assert summary["cost_to_renovate_national_rows_reconciled"] == 239
    assert summary["cost_to_renovate_state_rows_reconciled"] == 50
    assert summary["legacy_state_csv_rows_reconciled"] == 50
    assert summary["national_values_match_governed_reference"] is True
    assert summary["state_values_match_governed_reference"] is True
    assert summary["legacy_state_values_match_governed_reference"] is True
    assert summary["duplicate_cost_to_renovate_rows_added"] is False


def test_provider_pdf_extractor_has_full_report_cardinality_guard():
    assert EXPECTED_LISTING_COUNT == 50

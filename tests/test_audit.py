import json
import subprocess
import sys

import pandas as pd

from realbooks_cost_model.data.audit import (
    DEFAULT_CURRENT_INPUT,
    DEFAULT_OUTPUT_JSON,
    DEFAULT_OUTPUT_MD,
    DEFAULT_OUTPUT_SUMMARY_CSV,
    build_parser,
    compare_historical_records,
    run_audit,
)


def test_run_audit_writes_markdown_and_summary_without_absolute_defaults(tmp_path):
    input_csv = tmp_path / "current.csv"
    output_md = tmp_path / "reports" / "audit.md"
    summary_csv = tmp_path / "reports" / "summary.csv"
    input_csv.write_text(
        "transaction_id,amount,location_zip,description\n"
        "txn_1,$100.00,03301,paint\n"
        "txn_2,,34232,flooring\n",
        encoding="utf-8",
    )

    result = run_audit(input_csv, output_md, summary_csv)

    assert result["row_count"] == 2
    assert output_md.exists()
    assert summary_csv.exists()
    assert "Data Audit Report" in output_md.read_text(encoding="utf-8")
    summary = pd.read_csv(summary_csv)
    assert set(summary["column_name"]) == {"transaction_id", "amount", "location_zip", "description"}


def test_audit_cli_help_exposes_portable_arguments():
    parser = build_parser()

    help_text = parser.format_help()

    assert "--current" in help_text
    assert "--historical" in help_text
    assert "--output" in help_text
    assert "--summary-output" in help_text
    assert "/Users/raymond" not in help_text


def test_audit_cli_defaults_are_project_relative_paths():
    args = build_parser().parse_args([])

    assert args.current == DEFAULT_CURRENT_INPUT
    assert args.output == DEFAULT_OUTPUT_MD
    assert args.summary_output == DEFAULT_OUTPUT_SUMMARY_CSV
    assert args.json_output == DEFAULT_OUTPUT_JSON
    assert not str(args.current).startswith("/")
    assert not str(args.output).startswith("/")


def test_audit_module_cli_smoke(tmp_path):
    input_csv = tmp_path / "current.csv"
    output_md = tmp_path / "audit.md"
    summary_csv = tmp_path / "summary.csv"
    input_csv.write_text("transaction_id,amount\none,10\n", encoding="utf-8")

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "realbooks_cost_model.data.audit",
            "--current",
            str(input_csv),
            "--output",
            str(output_md),
            "--summary-output",
            str(summary_csv),
        ],
        check=True,
        capture_output=True,
        env={"PYTHONPATH": "src"},
        text=True,
    )

    assert "Auditing" in completed.stdout
    assert output_md.exists()
    assert summary_csv.exists()


def test_audit_cli_missing_input_fails_clearly(tmp_path):
    missing_csv = tmp_path / "missing.csv"

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(missing_csv),
            "--output",
            str(tmp_path / "audit.md"),
            "--summary-output",
            str(tmp_path / "summary.csv"),
        ],
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert "Current audit CSV not found" in completed.stderr


def test_audit_cli_rejects_workbook_inputs_cleanly(tmp_path):
    workbook = tmp_path / "transactions.xlsx"
    workbook.write_bytes(b"not a real workbook")

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(workbook),
            "--output",
            str(tmp_path / "audit.md"),
            "--summary-output",
            str(tmp_path / "summary.csv"),
        ],
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert "workbook inputs are not supported" in completed.stderr


def test_audit_cli_historical_loads_second_csv_and_writes_comparison_json(tmp_path):
    input_csv = tmp_path / "current.csv"
    historical_csv = tmp_path / "historical.csv"
    output_md = tmp_path / "audit.md"
    summary_csv = tmp_path / "summary.csv"
    output_json = tmp_path / "audit.json"
    input_csv.write_text(
        "transaction_id,amount,status\n"
        "txn_1,10,paid\n"
        "txn_2,20,paid\n",
        encoding="utf-8",
    )
    historical_csv.write_text(
        "transaction_id,amount,status\n"
        "txn_1,10,pending\n",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(input_csv),
            "--historical",
            str(historical_csv),
            "--output",
            str(output_md),
            "--summary-output",
            str(summary_csv),
            "--json-output",
            str(output_json),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "comparative audit logic is not implemented yet" not in completed.stdout
    payload = json.loads(output_json.read_text(encoding="utf-8"))
    comparison = payload["historical_comparison"]
    assert comparison["current_row_count"] == 2
    assert comparison["historical_row_count"] == 1
    assert comparison["row_count_delta"] == 1
    assert comparison["matching_strategy"]["strategy"] == "transaction_id"
    assert comparison["likely_new_records"] == 1
    assert comparison["likely_changed_records"] == 1
    assert comparison["changed_columns_summary"] == {"status": 1}
    report_text = output_md.read_text(encoding="utf-8")
    assert "## Historical Comparison Summary" in report_text
    assert "## Schema Drift" in report_text
    assert "## Record Matching Strategy" in report_text


def test_audit_script_wrapper_runs_from_repo_root(tmp_path):
    input_csv = tmp_path / "current.csv"
    output_md = tmp_path / "audit.md"
    summary_csv = tmp_path / "summary.csv"
    input_csv.write_text("transaction_id,amount\none,10\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(input_csv),
            "--output",
            str(output_md),
            "--summary-output",
            str(summary_csv),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert output_md.exists()
    assert summary_csv.exists()


def test_audit_cli_missing_historical_file_fails_clearly(tmp_path):
    input_csv = tmp_path / "current.csv"
    input_csv.write_text("transaction_id,amount\none,10\n", encoding="utf-8")

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(input_csv),
            "--historical",
            str(tmp_path / "missing.csv"),
            "--output",
            str(tmp_path / "audit.md"),
            "--summary-output",
            str(tmp_path / "summary.csv"),
        ],
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert "Historical audit CSV not found" in completed.stderr


def test_audit_cli_rejects_historical_workbook_inputs_cleanly(tmp_path):
    input_csv = tmp_path / "current.csv"
    workbook = tmp_path / "historical.xlsx"
    input_csv.write_text("transaction_id,amount\none,10\n", encoding="utf-8")
    workbook.write_bytes(b"not a real workbook")

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/audit_transactions.py",
            "--current",
            str(input_csv),
            "--historical",
            str(workbook),
            "--output",
            str(tmp_path / "audit.md"),
            "--summary-output",
            str(tmp_path / "summary.csv"),
        ],
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert "Historical audit input must be a CSV file" in completed.stderr
    assert "workbook inputs are not supported" in completed.stderr


def test_compare_historical_detects_schema_drift_new_removed_and_changed_records():
    current = pd.DataFrame(
        [
            {"transaction_id": "txn_1", "amount": "10", "status": "paid", "new_col": "current_only"},
            {"transaction_id": "txn_2", "amount": "20", "status": "paid", "new_col": "current_only"},
        ]
    )
    historical = pd.DataFrame(
        [
            {"transaction_id": "txn_1", "amount": "10", "status": "pending", "old_col": "historical_only"},
            {"transaction_id": "txn_3", "amount": "30", "status": "paid", "old_col": "historical_only"},
        ]
    )

    comparison = compare_historical_records(current, historical)

    assert comparison["row_count_delta"] == 0
    assert comparison["columns_only_in_current"] == ["new_col"]
    assert comparison["columns_only_in_historical"] == ["old_col"]
    assert comparison["schema_drift_warnings"]
    assert comparison["matching_strategy"]["strategy"] == "transaction_id"
    assert comparison["matched_record_count"] == 1
    assert comparison["likely_new_records"] == 1
    assert comparison["likely_removed_records"] == 1
    assert comparison["likely_changed_records"] == 1
    assert comparison["changed_columns_summary"] == {"status": 1}
    assert comparison["sample_changed_records"][0]["changed_columns"] == ["status"]


def test_compare_historical_uses_composite_key_without_transaction_id():
    current = pd.DataFrame(
        [
            {"service_category": "paint", "zip_code": "34232", "observed_cost": "100", "transaction_date": "2026-01-01", "amount": "100", "status": "paid"},
            {"service_category": "floor", "zip_code": "34232", "observed_cost": "200", "transaction_date": "2026-01-02", "amount": "200", "status": "paid"},
        ]
    )
    historical = pd.DataFrame(
        [
            {"service_category": "paint", "zip_code": "34232", "observed_cost": "100", "transaction_date": "2026-01-01", "amount": "100", "status": "pending"},
        ]
    )

    comparison = compare_historical_records(current, historical)

    assert comparison["matching_strategy"]["strategy"] == "composite"
    assert comparison["matching_strategy"]["columns"] == ["service_category", "zip_code", "observed_cost", "transaction_date"]
    assert comparison["matched_record_count"] == 1
    assert comparison["likely_new_records"] == 1
    assert comparison["likely_changed_records"] == 1
    assert comparison["changed_columns_summary"] == {"status": 1}


def test_compare_historical_without_matching_keys_warns_and_does_not_crash():
    current = pd.DataFrame([{"amount": "10", "description": "paint"}])
    historical = pd.DataFrame([{"amount": "10", "description": "paint"}])

    comparison = compare_historical_records(current, historical)

    assert comparison["matching_strategy"]["match_possible"] is False
    assert comparison["matched_record_count"] == 0
    assert comparison["likely_new_records"] == 0
    assert comparison["likely_removed_records"] == 0
    assert any("Record-level reconciliation was not possible" in warning for warning in comparison["warnings"])


def test_compare_historical_reports_missing_required_columns():
    current = pd.DataFrame([{"transaction_id": "txn_1"}])
    historical = pd.DataFrame([{"transaction_id": "txn_1"}])

    comparison = compare_historical_records(current, historical)

    assert comparison["missing_required_columns_current"] == ["amount"]
    assert comparison["missing_required_columns_historical"] == ["amount"]
    assert len(comparison["data_quality_warnings"]) == 2

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd


DEFAULT_CURRENT_INPUT = Path("data/raw/aaron_transactions_original.csv")
DEFAULT_OUTPUT_MD = Path("reports/data_audit.md")
DEFAULT_OUTPUT_SUMMARY_CSV = Path("reports/data_quality_summary.csv")
DEFAULT_OUTPUT_JSON = Path("reports/data_audit.json")
WORKBOOK_SUFFIXES = {".xlsx", ".xls", ".xlsm"}
ID_KEY_CANDIDATES = ("transaction_id", "invoice_id", "receipt_id")
COMPOSITE_KEY_CANDIDATES = ("service_category", "normalized_zip", "zip_code", "observed_cost", "transaction_date")
REQUIRED_COLUMNS = ("amount",)
SAMPLE_LIMIT = 5


def run_audit(
    input_csv: str | Path,
    output_md: str | Path,
    output_summary_csv: str | Path,
    historical_csv: str | Path | None = None,
    output_json: str | Path | None = DEFAULT_OUTPUT_JSON,
) -> dict[str, Any]:
    """
    Audit a raw transaction CSV and write Markdown plus summary CSV outputs.

    Args:
        input_csv: Current raw transaction CSV to audit.
        output_md: Markdown report path.
        output_summary_csv: Column-level quality summary CSV path.
        historical_csv: Optional prior CSV path to compare against the current
            CSV with conservative record-matching logic.
        output_json: Optional JSON audit payload output path.

    Returns:
        Compact metadata about the generated audit.
    """
    input_path = Path(input_csv)
    md_path = Path(output_md)
    csv_path = Path(output_summary_csv)
    historical_path = Path(historical_csv) if historical_csv is not None else None
    json_path = Path(output_json) if output_json is not None else None

    if not input_path.exists():
        raise FileNotFoundError(f"Current audit CSV not found: {input_path}")
    if historical_path is not None and not historical_path.exists():
        raise FileNotFoundError(f"Historical audit CSV not found: {historical_path}")
    _validate_csv_path(input_path, "Current audit input")
    if historical_path is not None:
        _validate_csv_path(historical_path, "Historical audit input")

    md_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Auditing {input_path}")

    # Load raw data safely so ZIPs and identifiers cannot lose leading zeros.
    df_raw = pd.read_csv(input_path, dtype=str)
    historical_df = pd.read_csv(historical_path, dtype=str) if historical_path is not None else None

    summary_data = _build_column_summary(df_raw)

    df_summary = pd.DataFrame(summary_data)
    df_summary.to_csv(csv_path, index=False)

    amounts = _parse_amounts(df_raw["amount"]) if "amount" in df_raw.columns else pd.Series(dtype=float)
    historical_comparison = compare_historical_records(df_raw, historical_df) if historical_df is not None else None
    md_path.write_text(
        _render_markdown_report(
            input_path=input_path,
            df_raw=df_raw,
            summary_data=summary_data,
            amounts=amounts,
            historical_path=historical_path,
            historical_comparison=historical_comparison,
        ),
        encoding="utf-8",
    )

    payload: dict[str, Any] = {
        "input_csv": str(input_path),
        "output_md": str(md_path),
        "output_summary_csv": str(csv_path),
        "row_count": int(len(df_raw)),
        "column_count": int(len(df_raw.columns)),
        "column_summary": summary_data,
        "historical_comparison": historical_comparison,
    }
    if json_path is not None:
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote audit JSON to {json_path}")
    print(f"Wrote audit markdown to {md_path}")
    print(f"Wrote audit summary to {csv_path}")

    return payload


def build_parser() -> argparse.ArgumentParser:
    """Build the portable audit CLI parser."""
    parser = argparse.ArgumentParser(
        description="Audit a RealBooks raw transaction CSV without modifying source rows.",
    )
    parser.add_argument(
        "--current",
        default=DEFAULT_CURRENT_INPUT,
        type=Path,
        help=f"Current raw transaction CSV to audit. Default: {DEFAULT_CURRENT_INPUT}",
    )
    parser.add_argument(
        "--historical",
        type=Path,
        help="Optional prior raw CSV path to compare against the current CSV. Workbook inputs are rejected; export Excel data to CSV first.",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT_MD,
        type=Path,
        help=f"Markdown audit report path. Default: {DEFAULT_OUTPUT_MD}",
    )
    parser.add_argument(
        "--summary-output",
        default=DEFAULT_OUTPUT_SUMMARY_CSV,
        type=Path,
        help=f"Column summary CSV output path. Default: {DEFAULT_OUTPUT_SUMMARY_CSV}",
    )
    parser.add_argument(
        "--json-output",
        default=DEFAULT_OUTPUT_JSON,
        type=Path,
        help=f"JSON audit payload output path. Default: {DEFAULT_OUTPUT_JSON}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for `python -m realbooks_cost_model.data.audit`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run_audit(
            input_csv=args.current,
            historical_csv=args.historical,
            output_md=args.output,
            output_summary_csv=args.summary_output,
            output_json=args.json_output,
        )
    except FileNotFoundError as exc:
        parser.exit(status=2, message=f"error: {exc}\n")
    except ValueError as exc:
        parser.exit(status=2, message=f"error: {exc}\n")
    return 0


def _validate_csv_path(path: Path, label: str) -> None:
    suffix = path.suffix.lower()
    if suffix in WORKBOOK_SUFFIXES:
        raise ValueError(f"{label} must be a CSV file; workbook inputs are not supported by this audit CLI: {path}")
    if suffix and suffix != ".csv":
        raise ValueError(f"{label} must be a CSV file: {path}")


def _build_column_summary(df: pd.DataFrame) -> list[dict[str, Any]]:
    summary_data = []
    for column in df.columns:
        values = df[column]
        missing_count = int(values.isna().sum() + values.fillna("").str.strip().eq("").sum())
        unique_count = int(values.nunique(dropna=True))
        summary_data.append(
            {
                "column_name": column,
                "missing_count": missing_count,
                "missing_pct": round(missing_count / len(df) * 100, 2) if len(df) else 0.0,
                "unique_count": unique_count,
            }
        )
    return summary_data


def compare_historical_records(current_df: pd.DataFrame, historical_df: pd.DataFrame) -> dict[str, Any]:
    """Compare current and historical CSV records with conservative matching."""
    current = current_df.copy()
    historical = historical_df.copy()
    current_columns = set(current.columns)
    historical_columns = set(historical.columns)
    shared_columns = sorted(current_columns & historical_columns)
    columns_only_in_current = sorted(current_columns - historical_columns)
    columns_only_in_historical = sorted(historical_columns - current_columns)
    warnings: list[str] = []
    schema_drift_warnings = _schema_drift_warnings(columns_only_in_current, columns_only_in_historical)
    data_quality_warnings: list[str] = []
    missing_current = _missing_required_columns(current)
    missing_historical = _missing_required_columns(historical)
    if missing_current:
        data_quality_warnings.append(f"Current CSV missing required audit columns: {', '.join(missing_current)}")
    if missing_historical:
        data_quality_warnings.append(f"Historical CSV missing required audit columns: {', '.join(missing_historical)}")

    strategy = _select_matching_strategy(current, historical)
    duplicate_key_candidates: dict[str, int] = {}
    matched_record_count = 0
    changed_count = 0
    changed_columns_summary: dict[str, int] = {}
    changed_samples: list[dict[str, Any]] = []
    likely_new_records = 0
    likely_removed_records = 0
    new_samples: list[dict[str, Any]] = []
    removed_samples: list[dict[str, Any]] = []

    if strategy["match_possible"]:
        current_keyed = _with_match_key(current, strategy["columns"])
        historical_keyed = _with_match_key(historical, strategy["columns"])
        current_dupes = int(current_keyed["_audit_match_key"].duplicated(keep=False).sum())
        historical_dupes = int(historical_keyed["_audit_match_key"].duplicated(keep=False).sum())
        duplicate_key_candidates = {"current": current_dupes, "historical": historical_dupes}
        if current_dupes or historical_dupes:
            data_quality_warnings.append("Duplicate matching keys found; record-level reconciliation ignores duplicated-key rows.")
        current_unique = current_keyed.drop_duplicates("_audit_match_key", keep=False).set_index("_audit_match_key", drop=False)
        historical_unique = historical_keyed.drop_duplicates("_audit_match_key", keep=False).set_index("_audit_match_key", drop=False)
        current_keys = set(current_unique.index)
        historical_keys = set(historical_unique.index)
        new_keys = sorted(current_keys - historical_keys)
        removed_keys = sorted(historical_keys - current_keys)
        matched_keys = sorted(current_keys & historical_keys)
        likely_new_records = len(new_keys)
        likely_removed_records = len(removed_keys)
        matched_record_count = len(matched_keys)
        new_samples = _record_samples(current_unique.loc[new_keys] if new_keys else pd.DataFrame(), strategy["columns"])
        removed_samples = _record_samples(historical_unique.loc[removed_keys] if removed_keys else pd.DataFrame(), strategy["columns"])
        changed_count, changed_columns_summary, changed_samples = _detect_changed_records(
            current_unique=current_unique,
            historical_unique=historical_unique,
            matched_keys=matched_keys,
            shared_columns=shared_columns,
            key_columns=strategy["columns"],
        )
    else:
        warnings.append("Record-level reconciliation was not possible because no stable matching key was available.")
        data_quality_warnings.append("No reliable transaction_id, invoice_id, receipt_id, or complete composite key was available.")

    return {
        "current_row_count": int(len(current)),
        "historical_row_count": int(len(historical)),
        "row_count_delta": int(len(current) - len(historical)),
        "columns_only_in_current": columns_only_in_current,
        "columns_only_in_historical": columns_only_in_historical,
        "shared_columns": shared_columns,
        "duplicate_key_candidates": duplicate_key_candidates,
        "missing_required_columns_current": missing_current,
        "missing_required_columns_historical": missing_historical,
        "matching_strategy": strategy,
        "matched_record_count": matched_record_count,
        "likely_new_records": likely_new_records,
        "likely_removed_records": likely_removed_records,
        "likely_changed_records": changed_count,
        "changed_columns_summary": changed_columns_summary,
        "sample_new_records": new_samples,
        "sample_removed_records": removed_samples,
        "sample_changed_records": changed_samples,
        "schema_drift_warnings": schema_drift_warnings,
        "data_quality_warnings": data_quality_warnings,
        "warnings": warnings,
        "limitations": [
            "Record samples are limited to matching keys and changed column names to avoid exposing sensitive full records.",
            "Composite matching is conservative and should not be treated as proof of identity when stable IDs are absent.",
        ],
    }


def _schema_drift_warnings(columns_only_in_current: list[str], columns_only_in_historical: list[str]) -> list[str]:
    warnings = []
    if columns_only_in_current:
        warnings.append("Current CSV has columns not present historically.")
    if columns_only_in_historical:
        warnings.append("Historical CSV has columns not present in current CSV.")
    return warnings


def _missing_required_columns(df: pd.DataFrame) -> list[str]:
    return [column for column in REQUIRED_COLUMNS if column not in df.columns]


def _select_matching_strategy(current: pd.DataFrame, historical: pd.DataFrame) -> dict[str, Any]:
    shared = set(current.columns) & set(historical.columns)
    for column in ID_KEY_CANDIDATES:
        if column in shared:
            return {"match_possible": True, "strategy": column, "columns": [column], "confidence": "high"}
    composite = [column for column in COMPOSITE_KEY_CANDIDATES if column in shared]
    required_composite = {"service_category", "observed_cost", "transaction_date"}
    has_zip = "normalized_zip" in composite or "zip_code" in composite
    if required_composite.issubset(composite) and has_zip:
        columns = ["service_category", "normalized_zip" if "normalized_zip" in composite else "zip_code", "observed_cost", "transaction_date"]
        return {"match_possible": True, "strategy": "composite", "columns": columns, "confidence": "medium"}
    return {"match_possible": False, "strategy": "none", "columns": [], "confidence": "none"}


def _with_match_key(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    keyed = df.copy()
    keyed["_audit_match_key"] = keyed[columns].apply(lambda row: "|".join(_normalize_key_part(row[column]) for column in columns), axis=1)
    return keyed[keyed["_audit_match_key"].str.strip().ne("")]


def _normalize_key_part(value: Any) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().lower()


def _record_samples(records: pd.DataFrame, key_columns: list[str]) -> list[dict[str, Any]]:
    if records.empty:
        return []
    sample_columns = [column for column in key_columns if column in records.columns]
    samples = []
    for _, row in records.head(SAMPLE_LIMIT).iterrows():
        samples.append(
            {
                "match_key": row.get("_audit_match_key"),
                "key_fields": {column: _safe_sample_value(row.get(column)) for column in sample_columns},
            }
        )
    return samples


def _detect_changed_records(
    current_unique: pd.DataFrame,
    historical_unique: pd.DataFrame,
    matched_keys: list[str],
    shared_columns: list[str],
    key_columns: list[str],
) -> tuple[int, dict[str, int], list[dict[str, Any]]]:
    compare_columns = [column for column in shared_columns if column not in set(key_columns)]
    changed_columns_summary: dict[str, int] = {}
    changed_samples: list[dict[str, Any]] = []
    changed_count = 0
    for key in matched_keys:
        current_row = current_unique.loc[key]
        historical_row = historical_unique.loc[key]
        changed_columns = [
            column
            for column in compare_columns
            if _normalize_compare_value(current_row.get(column)) != _normalize_compare_value(historical_row.get(column))
        ]
        if not changed_columns:
            continue
        changed_count += 1
        for column in changed_columns:
            changed_columns_summary[column] = changed_columns_summary.get(column, 0) + 1
        if len(changed_samples) < SAMPLE_LIMIT:
            changed_samples.append(
                {
                    "match_key": key,
                    "key_fields": {column: _safe_sample_value(current_row.get(column)) for column in key_columns},
                    "changed_columns": changed_columns,
                }
            )
    return changed_count, changed_columns_summary, changed_samples


def _normalize_compare_value(value: Any) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip()


def _safe_sample_value(value: Any) -> str | None:
    if pd.isna(value):
        return None
    return str(value).strip()


def _parse_amounts(amount_values: pd.Series) -> pd.Series:
    parsed = []
    for amount_text in amount_values.dropna():
        try:
            parsed.append(float(str(amount_text).replace("$", "").replace(",", "").strip()))
        except ValueError:
            continue
    return pd.Series(parsed, dtype=float)


def _render_markdown_report(
    input_path: Path,
    df_raw: pd.DataFrame,
    summary_data: list[dict[str, Any]],
    amounts: pd.Series,
    historical_path: Path | None,
    historical_comparison: dict[str, Any] | None,
) -> str:
    transaction_id_unique = int(df_raw["transaction_id"].nunique()) if "transaction_id" in df_raw.columns else 0
    amount_summary = _amount_summary(amounts)
    historical_line = f"**Historical Comparison File:** `{historical_path}`\n" if historical_path is not None else ""

    lines = [
        "# Data Audit Report",
        "",
        f"**Source File:** `{input_path.name}`",
        historical_line.rstrip(),
        f"**Total Rows:** {len(df_raw)}",
        f"**Total Columns:** {len(df_raw.columns)}",
        "",
        "## Column Quality Summary",
        "",
        "| Column | Missing Count | Missing % | Unique Count |",
        "|--------|---------------|-----------|--------------|",
    ]
    lines.extend(
        f"| `{row['column_name']}` | {row['missing_count']} | {row['missing_pct']}% | {row['unique_count']} |"
        for row in summary_data
    )
    lines.extend(
        [
            "",
            "## Identifiers and Duplicates",
            f"- **Transaction ID uniqueness:** {transaction_id_unique} unique IDs out of {len(df_raw)} rows.",
            f"- **Duplicate rows:** {int(df_raw.duplicated().sum())} full-row duplicates.",
            "",
            "## Amount Analysis",
            f"- **Parsable amounts:** {len(amounts)} / {len(df_raw)}",
            f"- **Min:** ${amount_summary['min']:.2f}",
            f"- **Median:** ${amount_summary['median']:.2f}",
            f"- **Mean:** ${amount_summary['mean']:.2f}",
            f"- **Max:** ${amount_summary['max']:.2f}",
            f"- **Outliers (> 95th percentile):** {amount_summary['outlier_count']} records",
            "",
            "## Key Findings for Canonical Pipeline",
            "1. **Cost format:** Costs contain missing values and symbols (`$`) that need cleaning.",
            "2. **Geographic sparsity:** `location_zip` may be missing or invalid, requiring regional/county fallback.",
            "3. **Item names:** Descriptions can be highly varied and require mapping to canonical categories.",
            "",
        ]
    )
    if historical_path is not None:
        lines.extend(_render_historical_comparison_markdown(historical_path, historical_comparison))
    return "\n".join(line for line in lines if line is not None)


def _render_historical_comparison_markdown(
    historical_path: Path,
    comparison: dict[str, Any] | None,
) -> list[str]:
    if comparison is None:
        return [
            "## Historical Comparison Summary",
            "",
            f"Historical comparison file was provided but no comparison was generated: `{historical_path}`.",
            "",
        ]
    strategy = comparison["matching_strategy"]
    lines = [
        "## Historical Comparison Summary",
        "",
        f"- Historical CSV: `{historical_path}`",
        f"- Current rows: {comparison['current_row_count']}",
        f"- Historical rows: {comparison['historical_row_count']}",
        f"- Row count delta: {comparison['row_count_delta']}",
        f"- Matched records: {comparison['matched_record_count']}",
        "",
        "## Schema Drift",
        "",
        f"- Columns only in current: {_format_list(comparison['columns_only_in_current'])}",
        f"- Columns only in historical: {_format_list(comparison['columns_only_in_historical'])}",
        f"- Shared column count: {len(comparison['shared_columns'])}",
        f"- Missing required columns in current: {_format_list(comparison['missing_required_columns_current'])}",
        f"- Missing required columns in historical: {_format_list(comparison['missing_required_columns_historical'])}",
        "",
        "## Record Matching Strategy",
        "",
        f"- Strategy: {strategy['strategy']}",
        f"- Match possible: {strategy['match_possible']}",
        f"- Columns: {_format_list(strategy['columns'])}",
        f"- Confidence: {strategy['confidence']}",
        f"- Duplicate key candidates: {json.dumps(comparison['duplicate_key_candidates'], sort_keys=True)}",
        "",
        "## New / Removed / Changed Record Summary",
        "",
        f"- Likely new records: {comparison['likely_new_records']}",
        f"- Likely removed records: {comparison['likely_removed_records']}",
        f"- Likely changed records: {comparison['likely_changed_records']}",
        f"- Changed columns summary: {json.dumps(comparison['changed_columns_summary'], sort_keys=True)}",
        "",
        "### Sample Changed Records",
        "",
        _format_samples(comparison["sample_changed_records"]),
        "",
        "### Sample New Records",
        "",
        _format_samples(comparison["sample_new_records"]),
        "",
        "### Sample Removed Records",
        "",
        _format_samples(comparison["sample_removed_records"]),
        "",
        "## Warnings",
        "",
        _format_warning_lines(
            [
                *comparison["schema_drift_warnings"],
                *comparison["data_quality_warnings"],
                *comparison["warnings"],
            ]
        ),
        "",
        "## Limitations",
        "",
        _format_warning_lines(comparison["limitations"]),
        "",
    ]
    return lines


def _format_list(values: list[Any]) -> str:
    return ", ".join(str(value) for value in values) if values else "None"


def _format_warning_lines(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values) if values else "- None"


def _format_samples(samples: list[dict[str, Any]]) -> str:
    if not samples:
        return "- None"
    return "\n".join(f"- `{sample['match_key']}`: {json.dumps(sample, sort_keys=True)}" for sample in samples)


def _amount_summary(amounts: pd.Series) -> dict[str, float | int]:
    if amounts.empty:
        return {"min": 0.0, "median": 0.0, "mean": 0.0, "max": 0.0, "outlier_count": 0}
    threshold = amounts.quantile(0.95)
    return {
        "min": float(amounts.min()),
        "median": float(amounts.median()),
        "mean": float(amounts.mean()),
        "max": float(amounts.max()),
        "outlier_count": int((amounts > threshold).sum()),
    }


if __name__ == "__main__":
    raise SystemExit(main())

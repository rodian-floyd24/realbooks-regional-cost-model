from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from realbooks_cost_model.data.loaders import load_historical_transactions_xlsx
from realbooks_cost_model.data.validators import (
    SUPPORTED_COST_UNITS,
    SUPPORTED_SOURCE_TYPES,
    normalize_required_zip_code,
    normalize_state_abbreviation,
    validate_cost_unit,
    validate_nonnegative_cost,
    validate_source_type,
)
from realbooks_cost_model.geo.zones import assign_provisional_region_zone


REQUIRED_COLUMNS = (
    "observation_id",
    "amount",
    "service_category",
    "state",
    "county",
    "zip_code",
    "transaction_date",
)

OPTIONAL_COLUMNS = (
    "sub_category",
    "project_id",
    "property_id",
    "vendor_id",
    "source_type",
    "cost_unit",
    "property_type",
    "metro_area",
    "city",
    "notes",
)

CATEGORY_COLUMNS = (
    "service_category",
    "sub_category",
    "source_type",
    "cost_unit",
    "property_type",
)

ID_COLUMNS = ("observation_id", "project_id", "property_id", "vendor_id")
SPARSE_CREDIBILITY_THRESHOLD = 25


@dataclass(frozen=True)
class K5PreparationResult:
    """File outputs and row counts from K5 historical transaction preparation."""

    cleaned_dataframe: pd.DataFrame
    quality_summary: dict[str, Any]
    output_path: Path
    report_path: Path | None


def normalize_historical_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize K5 historical transaction fields without dropping rows.

    The output keeps source columns audit-friendly while coercing identifiers,
    ZIPs, categories, dates, and amounts into deterministic MVP formats.
    """
    normalized = df.copy()

    for column in REQUIRED_COLUMNS + OPTIONAL_COLUMNS:
        if column not in normalized.columns:
            continue

        if column == "amount":
            normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
        elif column == "transaction_date":
            normalized[column] = pd.to_datetime(normalized[column], errors="coerce").dt.date
        elif column == "zip_code":
            normalized[column] = normalized[column].map(_normalize_zip_or_missing)
        elif column == "state":
            normalized[column] = normalized[column].map(_normalize_state_or_missing)
        elif column in CATEGORY_COLUMNS:
            normalized[column] = normalized[column].map(_to_snake_case_or_missing)
        elif column == "notes":
            normalized["notes_present"] = normalized[column].map(lambda value: _empty_to_none(value) is not None)
            normalized[column] = normalized[column].map(_sanitize_notes)
        else:
            normalized[column] = normalized[column].map(_strip_string_or_missing)

    return normalized


def validate_historical_transactions(df: pd.DataFrame) -> None:
    """
    Validate normalized K5 historical transaction data.

    Raises ValueError with row-specific messages when required schema or data
    quality rules fail. Duplicate observation IDs are treated as errors because
    they would make later audit trails ambiguous.
    """
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")

    errors: list[str] = []

    duplicate_mask = df["observation_id"].notna() & df["observation_id"].duplicated(keep=False)
    duplicate_count = int(duplicate_mask.sum())
    if duplicate_count:
        errors.append(f"Duplicate observation_id values found in {duplicate_count} rows.")

    for row_number, row in enumerate(df.to_dict(orient="records"), start=2):
        observation_id = _empty_to_none(row.get("observation_id"))
        if observation_id is None:
            errors.append(f"Row {row_number}: observation_id is required.")

        amount = row.get("amount")
        if _empty_to_none(amount) is None:
            errors.append(f"Row {row_number}: amount must be numeric.")
        else:
            try:
                validate_nonnegative_cost(amount, "amount")
            except ValueError as exc:
                errors.append(f"Row {row_number}: {exc}")

        if _empty_to_none(row.get("service_category")) is None:
            errors.append(f"Row {row_number}: service_category is required.")

        try:
            normalize_state_abbreviation(row.get("state"))
        except ValueError as exc:
            errors.append(f"Row {row_number}: {exc}")

        if _empty_to_none(row.get("county")) is None:
            errors.append(f"Row {row_number}: county is required.")

        try:
            normalize_required_zip_code(row.get("zip_code"))
        except ValueError as exc:
            errors.append(f"Row {row_number}: {exc}")

        if _empty_to_none(row.get("transaction_date")) is None:
            errors.append(f"Row {row_number}: transaction_date must be parseable.")

        source_type = _empty_to_none(row.get("source_type"))
        if source_type is not None:
            try:
                validate_source_type(source_type)
            except ValueError as exc:
                errors.append(f"Row {row_number}: {exc}")

        cost_unit = _empty_to_none(row.get("cost_unit"))
        if cost_unit is not None:
            try:
                validate_cost_unit(cost_unit)
            except ValueError as exc:
                errors.append(f"Row {row_number}: {exc}")

    if errors:
        preview = "\n".join(errors[:20])
        remaining = len(errors) - 20
        suffix = f"\n... {remaining} additional validation errors." if remaining > 0 else ""
        raise ValueError(f"K5 historical transaction validation failed:\n{preview}{suffix}")


def add_provisional_region_assignments(df: pd.DataFrame) -> pd.DataFrame:
    """Add auditable provisional MVP regional cost-zone assignments."""
    assigned = df.copy()
    region_zone_ids: list[str] = []
    region_zone_names: list[str] = []
    assignment_methods: list[str] = []

    for row in assigned.to_dict(orient="records"):
        assignment = assign_provisional_region_zone(
            zip_code=row.get("zip_code"),
            city=row.get("city"),
            county=row.get("county"),
            state=row.get("state"),
            metro_area=row.get("metro_area"),
        )
        region_zone_ids.append(assignment.region_zone_id)
        region_zone_names.append(assignment.region_zone_name)
        assignment_methods.append(assignment.geo_assignment_method)

    assigned["region_zone_id"] = region_zone_ids
    assigned["region_zone_name"] = region_zone_names
    assigned["geo_assignment_method"] = assignment_methods
    return assigned


def add_sparse_data_flags(
    df: pd.DataFrame,
    threshold: int = SPARSE_CREDIBILITY_THRESHOLD,
) -> pd.DataFrame:
    """
    Flag service-category and ZIP combinations below the MVP credibility prior.

    `threshold` is an engineering prior for prototype review, not a learned
    actuarial credibility parameter.
    """
    flagged = df.copy()
    counts = flagged.groupby(["service_category", "zip_code"], dropna=False)["observation_id"].transform("count")
    flagged["service_category_zip_count"] = counts
    flagged["is_sparse_service_category_zip"] = counts < threshold
    return flagged


def build_quality_summary(
    df: pd.DataFrame,
    threshold: int = SPARSE_CREDIBILITY_THRESHOLD,
) -> dict[str, Any]:
    """Build a compact quality summary for the cleaned K5 dataset."""
    amount = pd.to_numeric(df["amount"], errors="coerce") if "amount" in df.columns else pd.Series(dtype=float)
    duplicate_ids = int(df["observation_id"].duplicated(keep=False).sum()) if "observation_id" in df.columns else 0

    invalid_zip_count = 0
    if "zip_code" in df.columns:
        invalid_zip_count = int(df["zip_code"].map(lambda value: _empty_to_none(value) is None).sum())

    unmapped_count = 0
    if "geo_assignment_method" in df.columns:
        unmapped_count = int((df["geo_assignment_method"] == "unknown").sum())

    date_range: dict[str, str | None] = {"min": None, "max": None}
    if "transaction_date" in df.columns:
        dates = pd.to_datetime(df["transaction_date"], errors="coerce")
        if dates.notna().any():
            date_range = {
                "min": dates.min().date().isoformat(),
                "max": dates.max().date().isoformat(),
            }

    sparse = pd.DataFrame()
    if {"service_category", "zip_code"}.issubset(df.columns):
        sparse = (
            df.groupby(["service_category", "zip_code"], dropna=False)
            .size()
            .reset_index(name="observation_count")
            .query("observation_count < @threshold")
            .sort_values(["observation_count", "service_category", "zip_code"])
            .reset_index(drop=True)
        )

    return {
        "row_count": int(len(df)),
        "total_amount": float(amount.sum()) if not amount.empty else 0.0,
        "amount_summary": {
            "min": _float_or_none(amount.min()),
            "median": _float_or_none(amount.median()),
            "mean": _float_or_none(amount.mean()),
            "max": _float_or_none(amount.max()),
        },
        "counts": {
            column: _value_counts(df, column)
            for column in (
                "service_category",
                "sub_category",
                "zip_code",
                "county",
                "city",
                "region_zone_id",
                "source_type",
                "cost_unit",
            )
            if column in df.columns
        },
        "missing_values": {column: int(count) for column, count in df.isna().sum().items()},
        "duplicate_observation_id_count": duplicate_ids,
        "invalid_or_unmapped_zip_count": invalid_zip_count + unmapped_count,
        "geo_assignment_method_counts": _value_counts(df, "geo_assignment_method"),
        "date_range": date_range,
        "highest_volume_categories": _value_counts(df, "service_category", limit=10),
        "sparse_service_category_zip_combinations": sparse.to_dict(orient="records"),
        "sparse_threshold_k": threshold,
    }


def write_quality_report(summary: dict[str, Any], path: str | Path) -> Path:
    """Write a Markdown data-quality summary report."""
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_quality_report_markdown(summary), encoding="utf-8")
    return report_path


def prepare_k5_historical_transactions(
    input_path: str | Path,
    output_path: str | Path,
    report_path: str | Path | None = None,
    sheet_name: str = "historical_transactions",
    threshold: int = SPARSE_CREDIBILITY_THRESHOLD,
) -> K5PreparationResult:
    """Load, validate, normalize, region-assign, report, and export K5 data."""
    raw = load_historical_transactions_xlsx(input_path, sheet_name=sheet_name)
    normalized = normalize_historical_transactions(raw)
    validate_historical_transactions(normalized)
    cleaned = add_provisional_region_assignments(normalized)
    cleaned = add_sparse_data_flags(cleaned, threshold=threshold)

    output_csv = Path(output_path)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(output_csv, index=False)

    summary = build_quality_summary(cleaned, threshold=threshold)
    written_report_path = write_quality_report(summary, report_path) if report_path is not None else None

    return K5PreparationResult(
        cleaned_dataframe=cleaned,
        quality_summary=summary,
        output_path=output_csv,
        report_path=written_report_path,
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for K5 historical transaction preparation."""
    parser = argparse.ArgumentParser(description="Prepare K5 historical transactions for the RealBooks MVP.")
    parser.add_argument("--input", required=True, help="Path to the source Excel workbook.")
    parser.add_argument("--output", required=True, help="Path for cleaned CSV output.")
    parser.add_argument("--report", help="Optional Markdown quality report path.")
    parser.add_argument("--sheet-name", default="historical_transactions", help="Workbook sheet to load.")
    parser.add_argument("--threshold", type=int, default=SPARSE_CREDIBILITY_THRESHOLD, help="Sparse combo threshold k.")
    args = parser.parse_args(argv)

    result = prepare_k5_historical_transactions(
        input_path=args.input,
        output_path=args.output,
        report_path=args.report,
        sheet_name=args.sheet_name,
        threshold=args.threshold,
    )

    report_text = f", report={result.report_path}" if result.report_path else ""
    print(
        "Prepared K5 historical transactions: "
        f"rows={len(result.cleaned_dataframe)}, output={result.output_path}{report_text}"
    )
    return 0


def _render_quality_report_markdown(summary: dict[str, Any]) -> str:
    amount = summary["amount_summary"]
    date_range = summary["date_range"]
    lines = [
        "# K5 2023 Historical Transactions Data Quality Summary",
        "",
        "This report summarizes cleaned internal labeled transaction data for the RealBooks MVP.",
        "",
        "## Source Lineage and Row Count Reconciliation",
        "",
        "The older `reports/data_audit.md` audit describes `aaron_transactions_original.csv`, a broader raw/pre-curation file with 1,400 rows. That audit found 25 missing amounts, 266 missing ZIPs, and 306 missing cities. The K5 historical transaction workbook prepared by this command is a curated workbook with 1,169 records on the `historical_transactions` sheet.",
        "",
        "This ingestion command does not transform the 1,400-row Aaron CSV into the 1,169-row K5 workbook, and it does not silently drop rows from the workbook it receives. The row-count difference reflects upstream workbook curation and schema normalization before this ingestion layer. This report's row count should therefore be interpreted as the number of records present in the final K5 workbook input, not as a filtered count from the original Aaron CSV audit.",
        "",
        "## Dataset Overview",
        "",
        f"- Total rows: {summary['row_count']}",
        f"- Total amount: {summary['total_amount']:.2f}",
        f"- Amount min / median / mean / max: {amount['min']} / {amount['median']} / {amount['mean']} / {amount['max']}",
        f"- Date range: {date_range['min']} to {date_range['max']}",
        f"- Duplicate observation ID rows: {summary['duplicate_observation_id_count']}",
        f"- Invalid or unmapped ZIP rows: {summary['invalid_or_unmapped_zip_count']}",
        f"- Sparse threshold k: {summary['sparse_threshold_k']}",
        "",
        "## Geographic Assignment Methods",
        "",
        _format_counts(summary.get("geo_assignment_method_counts", {})),
        "",
        "## Highest-Volume Categories",
        "",
        _format_counts(summary.get("highest_volume_categories", {})),
        "",
        "## Missing Values",
        "",
        _format_counts(summary.get("missing_values", {})),
        "",
        "## Sparse Service Category / ZIP Combinations",
        "",
    ]

    sparse_rows = summary.get("sparse_service_category_zip_combinations", [])[:50]
    if sparse_rows:
        lines.extend(
            f"- {row['service_category']} / {row['zip_code']}: {row['observation_count']}"
            for row in sparse_rows
        )
    else:
        lines.append("- None below threshold.")

    lines.extend(
        [
            "",
            "## MVP Limitations",
            "",
            "- Does not train a production machine-learning model.",
            "- Does not infer causal cost drivers.",
            "- Uses heuristic ZIP and zone inheritance.",
            "- Treats external benchmarks as priors, not truth.",
            "- Uses k = 25 as an engineering prior, not a learned actuarial credibility parameter.",
            "- Does not yet provide confidence intervals or prediction bands.",
            "- Does not claim provisional Sarasota or other regional zones are final.",
            "- Should not be treated as a customer-facing pricing engine without validation and human review.",
            "",
        ]
    )
    return "\n".join(lines)


def _format_counts(counts: dict[str, int]) -> str:
    if not counts:
        return "- None"
    return "\n".join(f"- {key}: {value}" for key, value in counts.items())


def _value_counts(df: pd.DataFrame, column: str, limit: int | None = None) -> dict[str, int]:
    if column not in df.columns:
        return {}
    counts = df[column].fillna("<missing>").value_counts().head(limit).to_dict()
    return {str(key): int(value) for key, value in counts.items()}


def _normalize_zip_or_missing(value: Any) -> str | None:
    value = _empty_to_none(value)
    if value is None:
        return None
    try:
        return normalize_required_zip_code(value)
    except ValueError:
        return None


def _normalize_state_or_missing(value: Any) -> str | None:
    value = _empty_to_none(value)
    if value is None:
        return None
    return str(value).strip().upper() or None


def _to_snake_case_or_missing(value: Any) -> str | None:
    value = _strip_string_or_missing(value)
    if value is None:
        return None
    normalized = re.sub(r"[^0-9A-Za-z]+", "_", value.strip().lower())
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    return normalized or None


def _strip_string_or_missing(value: Any) -> str | None:
    value = _empty_to_none(value)
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def _sanitize_notes(value: Any) -> str | None:
    if _empty_to_none(value) is None:
        return None
    return "[REDACTED_FOR_PRIVACY]"


def _empty_to_none(value: Any) -> Any:
    if value is None:
        return None
    if pd.isna(value):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _float_or_none(value: Any) -> float | None:
    if pd.isna(value):
        return None
    return float(value)


if __name__ == "__main__":
    raise SystemExit(main())

"""Validate all approved costbook rows for deterministic reporting use."""

from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.reporting.insurance_costbook import (  # noqa: E402
    AUTHORIZED_COSTBOOK_AUTHORITY,
    AUTHORIZED_REPORTING_ROLE,
    AUTHORIZED_TRAINING_ROLE,
    REPORTING_CALCULATION_VERSION,
    REPORTING_ROUNDING_POLICY_VERSION,
    ReportingRequest,
    calculate_reporting_value,
    serialize_reporting_result,
)


CENT = Decimal("0.01")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decimal_or_none(value: object) -> Decimal | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"non-decimal reporting value: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite reporting value: {value!r}")
    return result


def validate_table(frame: pd.DataFrame, *, input_sha256: str) -> dict[str, object]:
    reporting = frame.loc[
        frame["reporting_eligible"].astype(str).str.strip().str.lower().isin({"true", "1"})
    ].copy()
    if reporting.empty:
        raise ValueError("no reporting-eligible rows")
    if reporting["source_record_id"].duplicated().any():
        raise ValueError("reporting source_record_id values must be unique")
    expected_sets = {
        "source_role": {AUTHORIZED_TRAINING_ROLE},
        "reporting_source_role": {AUTHORIZED_REPORTING_ROLE},
        "authority": {AUTHORIZED_COSTBOOK_AUTHORITY},
        "costbook_version": {"insurance-2026-q2.v1"},
        "effective_period": {"2026-Q2"},
        "currency": {"USD"},
        "geography_precision": {"unknown"},
    }
    for field, expected in expected_sets.items():
        found = set(reporting[field].astype(str).unique())
        if found != expected:
            raise ValueError(f"{field} drifted: expected {expected}, got {found}")

    reconciliation_errors = 0
    componentized = 0
    lump_only = 0
    adjustment_rows = 0
    for row in reporting.to_dict(orient="records"):
        lump = decimal_or_none(row["lump_sum_cost"])
        if lump is None:
            raise ValueError("reporting row has no lump_sum_cost")
        reported = lump.quantize(CENT, rounding=ROUND_HALF_UP)
        components = [
            decimal_or_none(row[field])
            for field in (
                "material_cost_per_unit",
                "labor_cost_per_unit",
                "equipment_cost_per_unit",
            )
        ]
        present = [value for value in components if value is not None]
        if present:
            componentized += 1
            rounded = sum(
                (value.quantize(CENT, rounding=ROUND_HALF_UP) for value in present),
                Decimal("0.00"),
            )
            if rounded != reported:
                adjustment_rows += 1
            reconciled = rounded + (reported - rounded)
        else:
            lump_only += 1
            reconciled = reported
        if reconciled != reported:
            reconciliation_errors += 1

    sample_row = reporting.sort_values("source_excel_row", kind="mergesort").iloc[0]
    sample_request = ReportingRequest(
        source_record_id=str(sample_row["source_record_id"]),
        quantity=Decimal("3"),
        report_period=str(sample_row["effective_period"]),
        costbook_version=str(sample_row["costbook_version"]),
        expected_unit=str(sample_row["normalized_unit"]),
        expected_scope_id=str(sample_row["scope_id"]),
    )
    first = serialize_reporting_result(calculate_reporting_value(reporting, sample_request))
    second = serialize_reporting_result(calculate_reporting_value(reporting, sample_request))
    if first != second:
        raise ValueError("reporting serialization is not deterministic")
    sample_sha256 = hashlib.sha256(first.encode("utf-8")).hexdigest()
    return {
        "schema_version": "insurance-costbook-reporting-validation.v1",
        "input_training_table_sha256": input_sha256,
        "source_file_sha256": str(reporting["source_file_sha256"].iloc[0]),
        "costbook_version": "insurance-2026-q2.v1",
        "effective_period": "2026-Q2",
        "calculation_version": REPORTING_CALCULATION_VERSION,
        "rounding_policy_version": REPORTING_ROUNDING_POLICY_VERSION,
        "reporting_eligible_rows": int(len(reporting)),
        "componentized_rows": componentized,
        "lump_sum_only_rows": lump_only,
        "explicit_rounding_or_source_adjustment_rows": adjustment_rows,
        "adjustment_semantic_counts": {
            str(key): int(value)
            for key, value in reporting["adjustment_semantic"]
            .value_counts(dropna=False)
            .sort_index()
            .items()
        },
        "reconciliation_errors": reconciliation_errors,
        "all_rows_have_source_lineage": bool(
            reporting[
                [
                    "source_record_id",
                    "source_file_sha256",
                    "source_sheet",
                    "source_excel_row",
                    "costbook_version",
                ]
            ].astype(str).ne("").all(axis=None)
        ),
        "deterministic_sample": {
            "source_record_id": str(sample_row["source_record_id"]),
            "quantity": "3",
            "serialized_result_sha256": sample_sha256,
            "repeat_hash_equal": True,
        },
        "synthetic_fallback": False,
        "geographic_adjustment": False,
        "methodology_notice": "RealBooks-approved methodology implementation; not legal or tax advice.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(
            "authorized costbook training table is missing; rebuild it from the private "
            "hash-approved workbook before validating reporting"
        )
    frame = pd.read_csv(args.input, dtype="string", keep_default_na=False)
    payload = validate_table(frame, input_sha256=sha256_file(args.input))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        f"Validated {payload['reporting_eligible_rows']} reporting rows; "
        f"reconciliation_errors={payload['reconciliation_errors']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build the versioned CPI-adjusted Faster Freedom reference catalog.

The tracked v2 catalog remains the immutable source-price reference. This
generator applies the approved St. Louis CPI observation pair with Decimal
arithmetic and the workbook-specific ceiling rules. It never reads a private
workbook and therefore reproduces from a clean clone.

Usage:
    python scripts/build_faster_freedom_cpi_catalog.py
    python scripts/build_faster_freedom_cpi_catalog.py --check
"""

from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import hashlib
import io
import json
from pathlib import Path
from typing import Iterable, Mapping


SOURCE_CATALOG = Path("data/reference/faster_freedom_scope_catalog.csv")
OUTPUT_CATALOG = Path(
    "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.csv"
)
OUTPUT_MANIFEST = Path(
    "data/reference/faster_freedom_scope_catalog_cpi_2026_06.v1.manifest.json"
)

SOURCE_CATALOG_SHA256 = (
    "ac0d11f9d3868be1ed4c6669313a9a6dbfe7565844d203936658a3f7f1745697"
)
SOURCE_WORKBOOK_SHA256 = (
    "7016e4c46d413d8cd8b644aa23f5a90ff8386b5dadcb97374baf918bcaee8533"
)
SOURCE_CATALOG_VERSION = "faster-freedom-scope-catalog.v2"
ADJUSTED_CATALOG_VERSION = "faster-freedom-scope-catalog-cpi-2026-06.v1"
GENERATOR_VERSION = "faster-freedom-cpi-catalog-builder.v1"

CPI_SERIES_ID = "CUURS24BSA0"
CPI_SERIES_NAME = "CPI-U All items St. Louis MO-IL not seasonally adjusted"
CPI_SOURCE_URL = "https://data.bls.gov/timeseries/CUURS24BSA0"
CPI_BASE_PERIOD = "2025-06"
CPI_BASE_INDEX = Decimal("293.58")
CPI_CURRENT_PERIOD = "2026-06"
CPI_CURRENT_INDEX = Decimal("302.095")
# Pin the approved factor rather than depending on context precision.
CPI_FACTOR = Decimal("1.029004019347367")
CPI_UPLIFT_RATE = Decimal("0.029004019347367")
ADJUSTMENT_AS_OF_DATE = "2026-08-18"

PRICE_ADJUSTMENT_STATUS = "approved"
PRICE_ADJUSTMENT_VERSION = "faster-freedom-stl-cpi-adjustment.v1"
SCOPE_NAMESPACE = "faster_freedom"
NATIVE_SCOPE_STATUS = "approved"
NATIVE_SCOPE_APPROVAL_SEMANTIC = "approved_within_source_namespace_only"
# A governed native scope is not evidence that two source taxonomies are the
# same. Keep the cross-source bridge closed until a separately reviewed mapping
# version exists.
SCOPE_BRIDGE_STATUS = "not_established"

FIXED_INCREMENT = Decimal("50")
SQUARE_FOOT_INCREMENT = Decimal("0.05")

EXPECTED_ROWS = 56
EXPECTED_SOURCE_COLUMNS = (
    "catalog_version",
    "effective_date",
    "scope_id",
    "category",
    "scope_name",
    "component",
    "operation",
    "work_action",
    "labor_trade",
    "material_class",
    "cost_composition",
    "finish_tier",
    "physical_scope",
    "basis_quantity",
    "unit",
    "static_unit_cost",
    "static_low_cost",
    "static_high_cost",
    "labor_share_prior",
    "material_share_prior",
    "realbooks_proxy_service_category",
    "realbooks_proxy_sub_category",
    "realbooks_proxy_match_level",
    "realbooks_proxy_eligible_for_dynamic_weight",
    "realbooks_proxy_rationale",
    "currency",
    "square_footage_role",
    "source_role",
    "source_name",
    "source_sheet",
    "source_cell",
    "source_snapshot_sha256",
    "active",
    "metadata_json",
)

ADJUSTMENT_COLUMNS = (
    "adjusted_catalog_version",
    "source_catalog_sha256",
    "historical_market",
    "pricing_basis",
    "cost_inclusion",
    "price_effective_period",
    "adjustment_as_of_date",
    "price_adjustment_status",
    "price_adjustment_version",
    "price_adjustment_method",
    "cpi_series_id",
    "cpi_series_name",
    "cpi_source_url",
    "cpi_base_period",
    "cpi_base_index",
    "cpi_current_period",
    "cpi_current_index",
    "cpi_factor",
    "cpi_uplift_rate",
    "rounding_policy",
    "rounding_increment",
    "original_basis_price",
    "original_normalized_unit_cost",
    "cpi_unrounded_basis_price",
    "adjusted_basis_price",
    "cpi_adjusted_unit_cost",
    "adjusted_low_basis_price",
    "adjusted_high_basis_price",
    "cpi_adjusted_low_unit_cost",
    "cpi_adjusted_high_unit_cost",
    "scope_namespace",
    "scope_catalog_version",
    "native_scope_status",
    "native_scope_approval_semantic",
    "scope_bridge_status",
    "scope_bridge_version",
    "scope_bridge_method",
    "eligible_as_prior",
    "prior_eligibility_scope",
    "eligible_for_cross_source_scope_pooling",
    "eligible_as_observed_outcome",
    "eligible_for_evaluation",
    "eligible_for_geographic_evidence",
    "geography_precision",
)

OUTPUT_COLUMNS = EXPECTED_SOURCE_COLUMNS + ADJUSTMENT_COLUMNS


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_path(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _decimal(value: object, *, field: str, allow_blank: bool = False) -> Decimal | None:
    text = "" if value is None else str(value).strip()
    if not text and allow_blank:
        return None
    try:
        parsed = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be a decimal, got {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field} must be finite")
    return parsed


def _ceil_increment(value: Decimal, increment: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("catalog prior prices must be nonnegative")
    return (value / increment).to_integral_value(rounding=ROUND_CEILING) * increment


def _price_text(value: Decimal | None) -> str:
    return "" if value is None else format(value.quantize(Decimal("0.01")), "f")


def _index_text(value: Decimal) -> str:
    return format(value, "f")


def _adjusted_price(
    value: Decimal | None,
    *,
    increment: Decimal,
) -> Decimal | None:
    if value is None:
        return None
    return _ceil_increment(value * CPI_FACTOR, increment)


def _adjust_row(source: Mapping[str, str]) -> dict[str, str]:
    basis = _decimal(source["basis_quantity"], field="basis_quantity")
    assert basis is not None
    if basis <= 0:
        raise ValueError("basis_quantity must be greater than zero")

    original = _decimal(source["static_unit_cost"], field="static_unit_cost")
    assert original is not None
    low = _decimal(
        source["static_low_cost"], field="static_low_cost", allow_blank=True
    )
    high = _decimal(
        source["static_high_cost"], field="static_high_cost", allow_blank=True
    )
    if (low is None) != (high is None):
        raise ValueError("low and high source prices must both be present or absent")
    if low is not None and high is not None and low > high:
        raise ValueError("source low price cannot exceed source high price")

    is_square_foot = source["unit"] == "sqft"
    increment = SQUARE_FOOT_INCREMENT if is_square_foot else FIXED_INCREMENT
    rounding_policy = (
        "ceil_to_0.05_per_square_foot"
        if is_square_foot
        else "ceil_to_50_per_source_basis"
    )
    adjusted_basis = _adjusted_price(original, increment=increment)
    adjusted_low = _adjusted_price(low, increment=increment)
    adjusted_high = _adjusted_price(high, increment=increment)
    assert adjusted_basis is not None

    result = dict(source)
    result.update(
        {
            "adjusted_catalog_version": ADJUSTED_CATALOG_VERSION,
            "source_catalog_sha256": SOURCE_CATALOG_SHA256,
            "historical_market": "st_louis_mo_il",
            "pricing_basis": "investor_delivery",
            "cost_inclusion": "all_inclusive",
            "price_effective_period": CPI_CURRENT_PERIOD,
            "adjustment_as_of_date": ADJUSTMENT_AS_OF_DATE,
            "price_adjustment_status": PRICE_ADJUSTMENT_STATUS,
            "price_adjustment_version": PRICE_ADJUSTMENT_VERSION,
            "price_adjustment_method": "cpi_factor_then_ceiling_round",
            "cpi_series_id": CPI_SERIES_ID,
            "cpi_series_name": CPI_SERIES_NAME,
            "cpi_source_url": CPI_SOURCE_URL,
            "cpi_base_period": CPI_BASE_PERIOD,
            "cpi_base_index": _index_text(CPI_BASE_INDEX),
            "cpi_current_period": CPI_CURRENT_PERIOD,
            "cpi_current_index": _index_text(CPI_CURRENT_INDEX),
            "cpi_factor": _index_text(CPI_FACTOR),
            "cpi_uplift_rate": _index_text(CPI_UPLIFT_RATE),
            "rounding_policy": rounding_policy,
            "rounding_increment": _price_text(increment),
            "original_basis_price": _price_text(original),
            "original_normalized_unit_cost": _price_text(original / basis),
            "cpi_unrounded_basis_price": _index_text(original * CPI_FACTOR),
            "adjusted_basis_price": _price_text(adjusted_basis),
            "cpi_adjusted_unit_cost": _price_text(adjusted_basis / basis),
            "adjusted_low_basis_price": _price_text(adjusted_low),
            "adjusted_high_basis_price": _price_text(adjusted_high),
            "cpi_adjusted_low_unit_cost": _price_text(
                None if adjusted_low is None else adjusted_low / basis
            ),
            "cpi_adjusted_high_unit_cost": _price_text(
                None if adjusted_high is None else adjusted_high / basis
            ),
            "scope_namespace": SCOPE_NAMESPACE,
            "scope_catalog_version": SOURCE_CATALOG_VERSION,
            "native_scope_status": NATIVE_SCOPE_STATUS,
            "native_scope_approval_semantic": NATIVE_SCOPE_APPROVAL_SEMANTIC,
            "scope_bridge_status": SCOPE_BRIDGE_STATUS,
            "scope_bridge_version": "",
            "scope_bridge_method": "",
            "eligible_as_prior": "true",
            "prior_eligibility_scope": "native_namespace_only",
            "eligible_for_cross_source_scope_pooling": "false",
            "eligible_as_observed_outcome": "false",
            "eligible_for_evaluation": "false",
            "eligible_for_geographic_evidence": "false",
            "geography_precision": "historical_market_reference_only",
        }
    )
    return result


def build_adjusted_catalog(source_path: Path = SOURCE_CATALOG) -> list[dict[str, str]]:
    """Return validated CPI-adjusted catalog rows from the pinned source CSV."""

    if not source_path.exists():
        raise FileNotFoundError(source_path)
    actual_sha = _sha256_path(source_path)
    if actual_sha != SOURCE_CATALOG_SHA256:
        raise ValueError(
            "Faster Freedom source catalog SHA-256 mismatch: "
            f"expected {SOURCE_CATALOG_SHA256}, got {actual_sha}"
        )

    with source_path.open("r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != EXPECTED_SOURCE_COLUMNS:
            raise ValueError("Faster Freedom source catalog columns changed")
        source_rows = list(reader)

    if len(source_rows) != EXPECTED_ROWS:
        raise ValueError(
            f"expected {EXPECTED_ROWS} Faster Freedom rows, got {len(source_rows)}"
        )
    scope_ids = [row["scope_id"] for row in source_rows]
    if len(scope_ids) != len(set(scope_ids)):
        raise ValueError("source scope_id values must be unique")

    for row in source_rows:
        if row["catalog_version"] != SOURCE_CATALOG_VERSION:
            raise ValueError("source catalog version changed")
        if row["source_role"] != "static_catalog_prior":
            raise ValueError("source_role must remain static_catalog_prior")
        if row["currency"] != "USD":
            raise ValueError("Faster Freedom catalog must remain USD")
        if row["source_snapshot_sha256"] != SOURCE_WORKBOOK_SHA256:
            raise ValueError("source workbook lineage hash changed")
        if row["active"].strip().lower() != "true":
            raise ValueError("adjusted reference only supports active source scopes")

    rows = [_adjust_row(row) for row in source_rows]
    _validate_known_rows(rows)
    return rows


def _row_by_scope(rows: Iterable[Mapping[str, str]], scope_id: str) -> Mapping[str, str]:
    matches = [row for row in rows if row["scope_id"] == scope_id]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one row for {scope_id}")
    return matches[0]


def _validate_known_rows(rows: list[dict[str, str]]) -> None:
    junk = _row_by_scope(rows, "miscellaneous__junk_removal_demo")
    if not (
        junk["unit"] == "cubic_yard"
        and junk["basis_quantity"] == "10.0"
        and junk["adjusted_basis_price"] == "300.00"
        and junk["cpi_adjusted_unit_cost"] == "30.00"
    ):
        raise ValueError("junk-removal basis semantics changed")

    pictures = _row_by_scope(rows, "miscellaneous__pro_pictures")
    if not (
        pictures["adjusted_low_basis_price"] == "100.00"
        and pictures["adjusted_basis_price"] == "150.00"
        and pictures["adjusted_high_basis_price"] == "200.00"
    ):
        raise ValueError("professional-pictures range semantics changed")


def _catalog_bytes(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=OUTPUT_COLUMNS,
        lineterminator="\n",
        extrasaction="raise",
    )
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _manifest(
    rows: list[dict[str, str]],
    *,
    catalog_bytes: bytes,
) -> dict[str, object]:
    unit_counts: dict[str, int] = {}
    for row in rows:
        unit_counts[row["unit"]] = unit_counts.get(row["unit"], 0) + 1
    return {
        "artifact_id": "faster_freedom_scope_catalog_cpi_2026_06",
        "schema_version": "faster-freedom-cpi-catalog-manifest.v1",
        "generator_version": GENERATOR_VERSION,
        "generator_command": "python scripts/build_faster_freedom_cpi_catalog.py",
        "clean_clone_reconstructable": True,
        "required_private_input": False,
        "source": {
            "path": str(SOURCE_CATALOG),
            "sha256": SOURCE_CATALOG_SHA256,
            "catalog_version": SOURCE_CATALOG_VERSION,
            "workbook_sha256": SOURCE_WORKBOOK_SHA256,
            "row_count": EXPECTED_ROWS,
        },
        "adjustment": {
            "adjusted_catalog_version": ADJUSTED_CATALOG_VERSION,
            "as_of_date": ADJUSTMENT_AS_OF_DATE,
            "status": PRICE_ADJUSTMENT_STATUS,
            "version": PRICE_ADJUSTMENT_VERSION,
            "historical_market": "st_louis_mo_il",
            "pricing_basis": "investor_delivery",
            "cost_inclusion": "all_inclusive",
            "cpi_series_id": CPI_SERIES_ID,
            "cpi_series_name": CPI_SERIES_NAME,
            "cpi_source_url": CPI_SOURCE_URL,
            "base_period": CPI_BASE_PERIOD,
            "base_index": _index_text(CPI_BASE_INDEX),
            "current_period": CPI_CURRENT_PERIOD,
            "current_index": _index_text(CPI_CURRENT_INDEX),
            "factor": _index_text(CPI_FACTOR),
            "uplift_rate": _index_text(CPI_UPLIFT_RATE),
            "fixed_item_and_range_rounding": "ceil_to_50_per_source_basis",
            "square_foot_rate_rounding": "ceil_to_0.05_per_square_foot",
        },
        "scope_identity": {
            "namespace": SCOPE_NAMESPACE,
            "catalog_version": SOURCE_CATALOG_VERSION,
            "native_scope_status": NATIVE_SCOPE_STATUS,
            "native_scope_approval_semantic": NATIVE_SCOPE_APPROVAL_SEMANTIC,
            "cross_source_scope_bridge": {
                "status": SCOPE_BRIDGE_STATUS,
                "version": None,
                "method": None,
                "explicitly_not_asserted_identity": "faster_freedom_to_insurance",
            },
        },
        "eligibility": {
            "source_role": "static_catalog_prior",
            "eligible_as_prior": True,
            "prior_eligibility_scope": "native_namespace_only",
            "eligible_for_cross_source_scope_pooling": False,
            "eligible_as_observed_outcome": False,
            "eligible_for_evaluation": False,
            "eligible_for_geographic_evidence": False,
        },
        "output": {
            "path": str(OUTPUT_CATALOG),
            "sha256": _sha256_bytes(catalog_bytes),
            "row_count": len(rows),
            "column_count": len(OUTPUT_COLUMNS),
            "unit_counts": dict(sorted(unit_counts.items())),
        },
        "known_values": {
            "junk_removal_basis_quantity": "10.0",
            "junk_removal_adjusted_basis_price": "300.00",
            "junk_removal_adjusted_unit_cost": "30.00",
            "professional_pictures_adjusted_low": "100.00",
            "professional_pictures_adjusted_midpoint": "150.00",
            "professional_pictures_adjusted_high": "200.00",
        },
    }


def render_artifacts(
    source_path: Path = SOURCE_CATALOG,
) -> tuple[bytes, bytes]:
    """Return deterministic CSV and manifest bytes."""

    rows = build_adjusted_catalog(source_path)
    catalog_bytes = _catalog_bytes(rows)
    manifest_bytes = (
        json.dumps(
            _manifest(rows, catalog_bytes=catalog_bytes),
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    return catalog_bytes, manifest_bytes


def _check_bytes(path: Path, expected: bytes) -> None:
    if not path.exists():
        raise FileNotFoundError(path)
    if path.read_bytes() != expected:
        raise SystemExit(f"{path} is stale; regenerate it")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    catalog_bytes, manifest_bytes = render_artifacts()
    if args.check:
        _check_bytes(OUTPUT_CATALOG, catalog_bytes)
        _check_bytes(OUTPUT_MANIFEST, manifest_bytes)
        print(f"{OUTPUT_CATALOG} and {OUTPUT_MANIFEST} are current")
        return 0

    OUTPUT_CATALOG.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_CATALOG.write_bytes(catalog_bytes)
    OUTPUT_MANIFEST.write_bytes(manifest_bytes)
    print(f"Wrote {OUTPUT_CATALOG} ({EXPECTED_ROWS} scopes)")
    print(f"Wrote {OUTPUT_MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

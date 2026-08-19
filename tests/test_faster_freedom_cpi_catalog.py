"""Deterministic controls for the CPI-adjusted Faster Freedom catalog."""

from __future__ import annotations

import csv
from decimal import Decimal, ROUND_CEILING
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/build_faster_freedom_cpi_catalog.py"
SPEC = importlib.util.spec_from_file_location("build_faster_freedom_cpi_catalog", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def _committed_rows() -> list[dict[str, str]]:
    with (REPO / BUILDER.OUTPUT_CATALOG).open(
        "r", encoding="utf-8", newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def _row(rows: list[dict[str, str]], scope_id: str) -> dict[str, str]:
    matches = [row for row in rows if row["scope_id"] == scope_id]
    assert len(matches) == 1
    return matches[0]


def test_committed_artifacts_equal_deterministic_render() -> None:
    catalog_bytes, manifest_bytes = BUILDER.render_artifacts(
        REPO / BUILDER.SOURCE_CATALOG
    )

    assert (REPO / BUILDER.OUTPUT_CATALOG).read_bytes() == catalog_bytes
    assert (REPO / BUILDER.OUTPUT_MANIFEST).read_bytes() == manifest_bytes

    manifest = json.loads(manifest_bytes)
    assert manifest["output"]["sha256"] == hashlib.sha256(catalog_bytes).hexdigest()
    assert manifest["output"]["row_count"] == 56
    assert manifest["output"]["column_count"] == len(BUILDER.OUTPUT_COLUMNS)
    assert manifest["output"]["unit_counts"] == {
        "cubic_yard": 1,
        "each": 1,
        "job": 38,
        "opening": 3,
        "sqft": 13,
    }


def test_catalog_preserves_lineage_and_native_scope_semantics() -> None:
    rows = _committed_rows()

    assert len(rows) == 56
    assert len({row["scope_id"] for row in rows}) == 56
    assert {row["catalog_version"] for row in rows} == {
        "faster-freedom-scope-catalog.v2"
    }
    assert {row["source_role"] for row in rows} == {"static_catalog_prior"}
    assert {row["currency"] for row in rows} == {"USD"}
    assert {row["source_catalog_sha256"] for row in rows} == {
        BUILDER.SOURCE_CATALOG_SHA256
    }
    assert {row["source_snapshot_sha256"] for row in rows} == {
        BUILDER.SOURCE_WORKBOOK_SHA256
    }
    assert {row["scope_namespace"] for row in rows} == {"faster_freedom"}
    assert {row["scope_catalog_version"] for row in rows} == {
        BUILDER.SOURCE_CATALOG_VERSION
    }
    assert {row["native_scope_status"] for row in rows} == {"approved"}
    assert {row["native_scope_approval_semantic"] for row in rows} == {
        "approved_within_source_namespace_only"
    }


def test_catalog_does_not_claim_cross_source_scope_identity() -> None:
    rows = _committed_rows()

    assert {row["scope_bridge_status"] for row in rows} == {"not_established"}
    assert {row["scope_bridge_version"] for row in rows} == {""}
    assert {row["scope_bridge_method"] for row in rows} == {""}
    assert {row["prior_eligibility_scope"] for row in rows} == {
        "native_namespace_only"
    }
    assert {row["eligible_for_cross_source_scope_pooling"] for row in rows} == {
        "false"
    }

    manifest = json.loads((REPO / BUILDER.OUTPUT_MANIFEST).read_text())
    bridge = manifest["scope_identity"]["cross_source_scope_bridge"]
    assert bridge == {
        "explicitly_not_asserted_identity": "faster_freedom_to_insurance",
        "method": None,
        "status": "not_established",
        "version": None,
    }


def test_cpi_lineage_and_ceiling_arithmetic_reproduce_for_every_row() -> None:
    rows = _committed_rows()
    factor = Decimal("1.029004019347367")

    for row in rows:
        original = Decimal(row["original_basis_price"])
        basis_quantity = Decimal(row["basis_quantity"])
        increment = Decimal("0.05") if row["unit"] == "sqft" else Decimal("50")
        expected = (
            (original * factor / increment).to_integral_value(rounding=ROUND_CEILING)
            * increment
        )

        assert Decimal(row["cpi_unrounded_basis_price"]) == original * factor
        assert Decimal(row["adjusted_basis_price"]) == expected
        assert Decimal(row["cpi_adjusted_unit_cost"]) == expected / basis_quantity
        assert row["cpi_series_id"] == "CUURS24BSA0"
        assert row["cpi_base_period"] == "2025-06"
        assert row["cpi_base_index"] == "293.58"
        assert row["cpi_current_period"] == "2026-06"
        assert row["cpi_current_index"] == "302.095"
        assert row["cpi_factor"] == "1.029004019347367"
        assert row["price_adjustment_status"] == "approved"


@pytest.mark.parametrize(
    ("scope_id", "expected"),
    [
        ("kitchen__full_replacement", "8250.00"),
        ("paint__ceilings_walls_doors_trim", "4.15"),
        ("paint__ceilings_walls", "2.10"),
    ],
)
def test_known_fixed_and_square_foot_rounding(
    scope_id: str, expected: str
) -> None:
    row = _row(_committed_rows(), scope_id)
    assert row["adjusted_basis_price"] == expected
    assert row["cpi_adjusted_unit_cost"] == expected


def test_junk_removal_preserves_ten_cubic_yard_basis() -> None:
    row = _row(_committed_rows(), "miscellaneous__junk_removal_demo")

    assert row["unit"] == "cubic_yard"
    assert row["basis_quantity"] == "10.0"
    assert row["original_basis_price"] == "250.00"
    assert row["adjusted_basis_price"] == "300.00"
    assert row["cpi_adjusted_unit_cost"] == "30.00"


def test_professional_pictures_range_rounds_each_endpoint() -> None:
    row = _row(_committed_rows(), "miscellaneous__pro_pictures")

    assert row["adjusted_low_basis_price"] == "100.00"
    assert row["adjusted_basis_price"] == "150.00"
    assert row["adjusted_high_basis_price"] == "200.00"
    assert row["cpi_adjusted_low_unit_cost"] == "100.00"
    assert row["cpi_adjusted_high_unit_cost"] == "200.00"


def test_source_hash_mismatch_fails_closed(tmp_path: Path) -> None:
    changed_source = tmp_path / "changed.csv"
    changed_source.write_bytes(
        (REPO / BUILDER.SOURCE_CATALOG).read_bytes() + b"\n"
    )

    with pytest.raises(ValueError, match="source catalog SHA-256 mismatch"):
        BUILDER.build_adjusted_catalog(changed_source)


def test_cli_check_succeeds_from_repository_root() -> None:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "are current" in completed.stdout

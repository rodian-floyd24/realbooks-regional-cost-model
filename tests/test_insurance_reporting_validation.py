from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _row(identifier: str, *, lump: str, material: str, labor: str) -> dict[str, object]:
    return {
        "source_record_id": identifier,
        "source_file_sha256": "6" * 64,
        "source_sheet": "Costbook Export",
        "source_excel_row": 2 if identifier == "a" else 3,
        "source_role": "authoritative_costbook_training_truth",
        "reporting_source_role": "authoritative_reporting_costbook",
        "authority": "RealBooks_Aaron",
        "effective_period": "2026-Q2",
        "costbook_version": "insurance-2026-q2.v1",
        "reporting_eligible": True,
        "category_raw": "Fixture",
        "description_raw": " install fixture",
        "scope_id": "fixture",
        "work_action": "installation",
        "adjustment_semantic": "none",
        "normalized_unit": "each",
        "material_cost_per_unit": material,
        "labor_cost_per_unit": labor,
        "equipment_cost_per_unit": "",
        "lump_sum_cost": lump,
        "currency": "USD",
        "geography_precision": "unknown",
    }


def test_reporting_validation_reconciles_and_is_deterministic(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        [
            _row("a", lump="2.99", material="1.00", labor="2.00"),
            _row("b", lump="10.00", material="", labor=""),
        ]
    )
    source = tmp_path / "training.csv"
    output = tmp_path / "validation.json"
    frame.to_csv(source, index=False)
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/validate_insurance_costbook_reporting.py",
            "--input",
            str(source),
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["reporting_eligible_rows"] == 2
    assert result["componentized_rows"] == 1
    assert result["lump_sum_only_rows"] == 1
    assert result["explicit_rounding_or_source_adjustment_rows"] == 1
    assert result["reconciliation_errors"] == 0
    assert result["adjustment_semantic_counts"] == {"none": 2}
    assert result["all_rows_have_source_lineage"] is True
    assert result["deterministic_sample"]["repeat_hash_equal"] is True

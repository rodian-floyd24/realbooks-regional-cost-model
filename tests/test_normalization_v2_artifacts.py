"""Deterministic normalization-v2 contract and report checks."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

from realbooks_cost_model.external.normalization_v2 import (
    NormalizationRecordV2,
    validate_normalization_v2_contract,
)


REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/build_temporal_normalization_v2_report.py"
SPEC = importlib.util.spec_from_file_location("normalization_v2_report", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def test_machine_contract_matches_frozen_record() -> None:
    contract = validate_normalization_v2_contract()

    assert tuple(contract["record_field_order"]) == tuple(
        NormalizationRecordV2.model_fields
    )
    assert contract["raw_nominal_mutation_allowed"] is False
    assert contract["automatic_production_promotion_allowed"] is False
    assert contract["market_identity_policy"]["identity_only_factor"] == "1"


def test_committed_report_equals_deterministic_render() -> None:
    json_bytes, markdown_bytes = BUILDER.render_artifacts()

    assert (REPO / BUILDER.OUTPUT_JSON).read_bytes() == json_bytes
    assert (REPO / BUILDER.OUTPUT_MARKDOWN).read_bytes() == markdown_bytes
    payload = json.loads(json_bytes)
    assert payload["evaluation"]["conclusion"] == (
        "NOT_READY_NO_IDENTICAL_FOUR_ARM_ELIGIBLE_EVIDENCE"
    )
    assert payload["evaluation"]["evidence_universe"] == {
        "source_records_considered": 13520,
        "pre_evaluation_ineligible_records": 13520,
        "pre_evaluation_ineligibility_rate": 1.0,
        "candidate_rows": 0,
        "identical_four_arm_eligible_rows": 0,
        "independent_properties": 0,
        "independent_families": 0,
        "independent_markets": 0,
        "private_rows_emitted": 0,
    }
    assert payload["serving_invariance"]["production_serving_changed"] is False
    assert payload["privacy"]["contains_local_paths"] is False


def test_report_cli_check_succeeds() -> None:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert "are current" in completed.stdout

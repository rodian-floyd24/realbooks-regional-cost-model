from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def test_authoritative_costbook_lineage_is_current() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/build_authoritative_costbook_lineage.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_authoritative_costbook_lineage_keeps_targets_separate() -> None:
    payload = json.loads(
        (ROOT / "data/manifests/authoritative_costbook_version_lineage.v1.json").read_text(
            encoding="utf-8"
        )
    )
    candidate = payload["candidate_integration"]
    governance = payload["governance"]
    assert payload["serving_effect"] == "none_not_promoted"
    assert candidate["promotion_status"] == "not_promoted_separate_target"
    assert governance["costbook_role"] == "authoritative_costbook_training_truth"
    assert governance["costbook_observed_outcome"] is False
    assert governance["costbook_geography_precision"] == "unknown"
    assert governance["realbooks_typical_cost_role"] == "system_allowance"
    assert governance["synthetic_default_eligible"] is False

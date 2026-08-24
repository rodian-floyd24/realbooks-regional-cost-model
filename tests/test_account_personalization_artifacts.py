"""Deterministic public artifact checks for account personalization research."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = (
    ROOT / "data/contracts/governance/account_personalization_research.v1.json"
)
REPORT = ROOT / "reports/account_personalization_research.v1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_account_personalization_report_is_deterministic() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/build_account_personalization_report.py", "--check"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_current_real_evidence_is_not_ready_and_identity_only() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    report = json.loads(REPORT.read_text(encoding="utf-8"))

    assert report["contract"]["sha256"] == _sha(CONTRACT)
    assert report["status"] == "NOT_READY"
    assert report["eligible_reviewed_final_paid"] == 0
    assert set(report["support"].values()) == {0}
    assert report["factor"]["status"] == "disabled_identity_no_personalization"
    assert report["factor"]["estimated_factor"] is None
    assert report["factor"]["applied_factor"] == 1.0
    assert report["evaluation"]["metrics"] is None
    assert report["evaluation"]["production_decision_present"] is False
    assert report["production_enabled"] is False
    assert report["automatic_retraining_or_promotion"] is False
    assert report["research_access"]["caller_boolean_is_authorization"] is False
    assert (
        report["research_access"][
            "external_authenticated_access_control_required"
        ]
        is True
    )
    assert report["evaluation"]["tenant_scoped_requalification_required"] is True
    assert report["evaluation"]["unique_complete_cohort_registry_required"] is True
    assert report["evaluation"]["authoritative_as_of_enumeration_required"] is True
    assert report["evaluation"]["aggregate_metrics_required"] is True
    assert contract["feature_control"]["enabled_by_default"] is False
    assert contract["factor_method"]["hard_coded_or_caller_proposed_factor_allowed"] is False


def test_personalization_layers_preserve_exact_baseline_contract() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    invariants = contract["baseline_invariants"]

    assert set(contract["amount_layers"]) == {
        "governed_baseline",
        "market_adjusted_baseline",
        "personalized_candidate",
    }
    assert invariants["personalization_off_returns_original_bytes"] is True
    assert invariants["personalization_off_returns_original_fingerprint"] is True
    assert invariants["model_prediction_mutation_allowed"] is False
    assert invariants["market_factor_mutation_allowed"] is False
    assert invariants["release_artifact_mutation_allowed"] is False
    assert invariants["historical_estimate_mutation_allowed"] is False
    assert invariants["amounts_parsed_from_fingerprinted_response_envelope"] is True
    assert invariants["caller_supplied_parallel_amounts_allowed"] is False


def test_public_personalization_report_contains_no_private_values_or_paths() -> None:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    text = REPORT.read_text(encoding="utf-8").casefold()

    assert report["real_account_factor_artifact_present"] is False
    assert report["private_account_identifiers_included"] is False
    assert report["individual_outcome_rows_included"] is False
    assert report["local_paths_included"] is False
    for forbidden in (
        "synthetic-account",
        "synthetic-property",
        "synthetic-project",
        "tenant_id_value",
        "account_id_value",
        "reviewer_email",
        "/users/",
        "/private/",
        "file://",
    ):
        assert forbidden not in text

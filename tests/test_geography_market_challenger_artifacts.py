"""Deterministic governed artifact checks for geography market research."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data/contracts/governance/geography_market_challenger.v1.json"
REPORT = ROOT / "reports/geography_market_challenger.v1.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_geography_market_report_is_deterministic() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/build_geography_market_challenger_report.py", "--check"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_geography_layers_are_distinct_hash_bound_and_unpromoted() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    report = json.loads(REPORT.read_text(encoding="utf-8"))

    assert report["contract"]["sha256"] == _sha(CONTRACT)
    assert report["geographic_identity"] == {
        "authenticated_request_made": False,
        "authoritative_snapshot_status": "blocked_credentials_required",
        "crosswalk_rows": 9,
        "crosswalk_sha256": _sha(
            ROOT / "data/reference/k5_zip_county_cbsa_crosswalk.csv"
        ),
        "crosswalk_version": "prototype_static_subset",
        "has_price_effect": False,
        "price_factor": 1.0,
        "state_allocation_eligibility_threshold": 0.01,
        "unique_zips": 7,
        "version": "calculator-geography-identity.v2",
    }
    overlay = report["provisional_benchmark_overlay"]
    assert overlay["status"] == "research_comparison_only"
    assert overlay["eligible_for_training_truth"] is False
    assert overlay["can_promote_learned_effect"] is False
    learned = report["learned_market_effect"]
    assert learned["status"] == "NOT_READY"
    assert learned["learned_weight"] == 0.0
    assert learned["applied_factor_by_component"] == {
        "labor": 1.0,
        "nonlabor": 1.0,
    }
    assert learned["production_promoted"] is False
    assert contract["promotion_policy"][
        "this_contract_can_approve_production_promotion"
    ] is False


def test_current_factors_and_real_evidence_force_null_behavior() -> None:
    counties = pd.read_csv(
        ROOT / "data/reference/florida_county_pricing_zones.v1.csv",
        dtype={"county_fips": "string"},
    )
    states = pd.read_csv(
        ROOT / "data/reference/florida_rebased_state_multipliers.v1.csv",
        dtype={"state": "string"},
    )
    report = json.loads(REPORT.read_text(encoding="utf-8"))

    assert len(counties) == 67
    assert counties["multiplier"].eq(1.0).all()
    assert counties["stakeholder_review_status"].eq("pending").all()
    assert len(states) == 50
    assert states["cost_role"].eq("benchmark_prior").all()
    assert states["eligible_for_training_truth"].eq(False).all()
    assert states["validation_status"].eq(
        "provisional_benchmark_adjustment"
    ).all()
    assert report["eligible_reviewed_final_paid"] == 0
    assert set(report["support"].values()) == {0}
    assert report["metrics"]["baseline"] is None
    assert report["metrics"]["challenger"] is None
    assert report["promotion_packet"]["production_decision_present"] is False


def test_public_report_has_no_private_identifiers_or_machine_paths() -> None:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    text = REPORT.read_text(encoding="utf-8").casefold()

    assert report["private_identifiers_included"] is False
    assert report["local_paths_included"] is False
    assert report["source_rows_included"] is False
    for forbidden in (
        "property-",
        "project-",
        "tenant-",
        "vendor-",
        "reviewer_email",
        "/users/",
        "/private/",
        "file://",
    ):
        assert forbidden not in text

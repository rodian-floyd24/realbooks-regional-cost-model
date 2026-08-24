#!/usr/bin/env python3
"""Build the deterministic public-safe account-personalization null report."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Mapping


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = (
    ROOT / "data/contracts/governance/account_personalization_research.v1.json"
)
REPORT_PATH = ROOT / "reports/account_personalization_research.v1.json"
MARKDOWN_PATH = ROOT / "reports/account_personalization_research.md"
REPORT_VERSION = "account-personalization-research-report.v1"


class AccountPersonalizationReportError(ValueError):
    """Raised when a governed report input is inconsistent."""


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> Mapping[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise AccountPersonalizationReportError(f"{path.name} must be an object")
    return payload


def _bound(record: Mapping[str, object], path_field: str, hash_field: str) -> Path:
    relative = record.get(path_field)
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise AccountPersonalizationReportError("bound paths must be repository-relative")
    path = ROOT / relative
    if not path.is_file() or record.get(hash_field) != _sha(path):
        raise AccountPersonalizationReportError(f"bound input mismatch: {relative}")
    return path


def build_report() -> dict[str, object]:
    """Return current evidence insufficiency without reading private account rows."""

    contract = _load(CONTRACT_PATH)
    outcome = contract.get("outcome_authority")
    compatibility = contract.get("compatibility_bindings")
    feature = contract.get("feature_control")
    method = contract.get("factor_method")
    readiness = contract.get("readiness_policy")
    evaluation = contract.get("evaluation")
    if not all(
        isinstance(value, Mapping)
        for value in (outcome, compatibility, feature, method, readiness, evaluation)
    ):
        raise AccountPersonalizationReportError("personalization contract is incomplete")
    authority_path = _bound(outcome, "path", "sha256")
    operational_path = _bound(
        outcome, "aggregate_report_path", "aggregate_report_sha256"
    )
    normalization_path = _bound(
        compatibility,
        "normalization_contract_path",
        "normalization_contract_sha256",
    )
    geography_contract_path = _bound(
        compatibility, "geography_contract_path", "geography_contract_sha256"
    )
    geography_report_path = _bound(
        compatibility, "geography_report_path", "geography_report_sha256"
    )
    serving_policy_path = _bound(
        compatibility, "serving_governance_path", "serving_governance_sha256"
    )
    operational = _load(operational_path)
    geography = _load(geography_report_path)
    eligible = operational.get("eligible_reviewed_final_paid")
    if eligible != 0 or outcome.get("current_eligible_reviewed_final_paid") != 0:
        raise AccountPersonalizationReportError(
            "nonzero support requires an authorized private account evaluation"
        )
    if operational.get("private_identifiers_included") is not False:
        raise AccountPersonalizationReportError("operational aggregate is not public-safe")
    if geography.get("learned_market_effect", {}).get("status") != "NOT_READY":
        raise AccountPersonalizationReportError("market compatibility status is stale")
    support = operational.get("independent_support")
    if not isinstance(support, Mapping):
        raise AccountPersonalizationReportError("operational support is invalid")
    return {
        "report_version": REPORT_VERSION,
        "as_of": operational.get("as_of"),
        "status": "NOT_READY",
        "feature_enabled_by_default": False,
        "production_enabled": False,
        "automatic_retraining_or_promotion": False,
        "contract": {
            "path": CONTRACT_PATH.relative_to(ROOT).as_posix(),
            "sha256": _sha(CONTRACT_PATH),
            "schema_version": contract.get("schema_version"),
        },
        "amount_layers": contract.get("amount_layers"),
        "baseline_invariants": contract.get("baseline_invariants"),
        "eligible_reviewed_final_paid": 0,
        "support": {
            "accounts": 0,
            "projects": int(support.get("projects", 0)),
            "properties": int(support.get("properties", 0)),
            "scopes": int(support.get("scopes", 0)),
            "markets": int(support.get("markets", 0)),
        },
        "date_coverage": operational.get("date_coverage"),
        "factor": {
            "status": "disabled_identity_no_personalization",
            "candidate_factor": 1.0,
            "estimated_factor": None,
            "applied_factor": 1.0,
            "method": method.get("method"),
            "version": method.get("version"),
            "policy_version": method.get("policy_version"),
            "policy_sha256": method.get("policy_sha256"),
            "prior_equivalent_projects": method.get("prior_equivalent_projects"),
            "floor": method.get("factor_floor"),
            "cap": method.get("factor_cap"),
            "hard_coded_or_caller_proposed_factor_allowed": False,
        },
        "reason_codes": [
            "no_qualifying_same_account_reviewed_outcomes",
            "insufficient_independent_projects",
            "insufficient_independent_properties",
            "insufficient_independent_scopes",
            "insufficient_independent_markets",
            "insufficient_date_coverage",
            "learned_market_effect_not_ready",
        ],
        "evaluation": {
            "version": evaluation.get("version"),
            "status": "not_run_no_eligible_accounts",
            "account_count": 0,
            "independent_future_projects": 0,
            "metrics": None,
            "reviewer_ready": False,
            "production_decision_present": False,
            "tenant_scoped_requalification_required": evaluation.get(
                "tenant_scoped_inputs_requalified_before_metrics"
            ),
            "unique_complete_cohort_registry_required": evaluation.get(
                "private_registry_requires_unique_tenant_membership_and_evaluation_bindings"
            ),
            "authoritative_as_of_enumeration_required": evaluation.get(
                "authoritative_as_of_account_enumeration_required"
            ),
            "aggregate_metrics_required": evaluation.get(
                "account_weighted_row_weighted_and_support_band_metrics_required"
            ),
        },
        "research_access": {
            "caller_boolean_is_authorization": feature.get(
                "caller_boolean_is_authorization"
            ),
            "external_authenticated_access_control_required": feature.get(
                "authorization_must_reference_external_authenticated_access_control"
            ),
            "hash_is_external_authentication": feature.get(
                "hash_is_external_authentication"
            ),
        },
        "input_hashes": {
            "operational_authority": _sha(authority_path),
            "operational_aggregate": _sha(operational_path),
            "normalization_contract": _sha(normalization_path),
            "geography_contract": _sha(geography_contract_path),
            "geography_report": _sha(geography_report_path),
            "serving_governance": _sha(serving_policy_path),
        },
        "real_account_factor_artifact_present": False,
        "private_account_identifiers_included": False,
        "individual_outcome_rows_included": False,
        "local_paths_included": False,
    }


def render_json(report: Mapping[str, object]) -> bytes:
    return (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()


def render_markdown(report: Mapping[str, object]) -> bytes:
    support = report["support"]
    factor = report["factor"]
    lines = [
        "# Governed account personalization research",
        "",
        f"- Status: **{report['status']}**",
        "- Feature default: **disabled**; production enabled: **no**",
        f"- Qualifying same-account reviewed final-paid outcomes: **{report['eligible_reviewed_final_paid']}**",
        f"- Applied personalization factor: **{factor['applied_factor']}** (identity; not learned)",
        "- Governed baseline and market-adjusted baseline remain immutable and separate",
        "",
        "## Evidence gap",
        "",
        (
            "Independent support is accounts "
            f"{support['accounts']}, projects {support['projects']}, properties "
            f"{support['properties']}, scopes {support['scopes']}, and markets "
            f"{support['markets']}."
        ),
        "No factor, future evaluation, reviewer packet, or production decision can be produced from the current aggregate evidence.",
        "",
        "Manual overrides remain preference evidence only. A proposed 1.2 shortcut is forbidden; a candidate may equal the governed cap only when compatible private outcomes calculate and shrink to that value.",
        "",
        "This tracked report contains no real account identifiers, account factors, outcome rows, local paths, or production authorization.",
    ]
    return ("\n".join(lines) + "\n").encode()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = build_report()
    expected = {
        REPORT_PATH: render_json(report),
        MARKDOWN_PATH: render_markdown(report),
    }
    if args.check:
        stale = [
            path
            for path, value in expected.items()
            if not path.is_file() or path.read_bytes() != value
        ]
        if stale:
            raise SystemExit(
                "stale account personalization report: "
                + ", ".join(path.relative_to(ROOT).as_posix() for path in stale)
            )
        print("account personalization research report is current")
        return 0
    for path, value in expected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

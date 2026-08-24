#!/usr/bin/env python3
"""Build the deterministic public-safe geography challenger null report."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Mapping


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "data/contracts/governance/geography_market_challenger.v1.json"
REPORT_JSON_PATH = ROOT / "reports/geography_market_challenger.v1.json"
REPORT_MD_PATH = ROOT / "reports/geography_market_challenger.md"
REPORT_VERSION = "geography-market-challenger-report.v1"


class GeographyMarketReportError(ValueError):
    """Raised when a governed input or deterministic report is inconsistent."""


def _bytes(path: Path) -> bytes:
    return path.read_bytes()


def _sha(path: Path) -> str:
    return hashlib.sha256(_bytes(path)).hexdigest()


def _load_json(path: Path) -> Mapping[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise GeographyMarketReportError(f"{path.name} must contain an object")
    return payload


def _bound_path(
    record: Mapping[str, object],
    field: str = "path",
    hash_field: str = "sha256",
) -> Path:
    value = record.get(field)
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise GeographyMarketReportError(f"invalid repository-relative {field}")
    path = ROOT / value
    if not path.is_file():
        raise GeographyMarketReportError(f"bound input is missing: {value}")
    expected = record.get(hash_field)
    if expected != _sha(path):
        raise GeographyMarketReportError(f"bound input hash mismatch: {value}")
    return path


def build_report() -> dict[str, object]:
    """Return the current null challenger from aggregate, tracked inputs only."""

    contract = _load_json(CONTRACT_PATH)
    identity = contract["geographic_identity"]
    layers = contract["layers"]
    county_guardrail = contract["county_factor_guardrail"]
    authority = contract["outcome_authority"]
    normalization = contract["normalization"]
    if not all(
        isinstance(value, Mapping)
        for value in (identity, layers, county_guardrail, authority, normalization)
    ):
        raise GeographyMarketReportError("governance sections must be objects")

    crosswalk = identity["crosswalk"]
    blocker = identity["authoritative_snapshot_blocker"]
    provisional = layers["provisional_benchmark_overlay"]
    learned = layers["learned_market_effect"]
    if not all(
        isinstance(value, Mapping)
        for value in (crosswalk, blocker, provisional, learned)
    ):
        raise GeographyMarketReportError("layer bindings must be objects")

    crosswalk_path = _bound_path(crosswalk)
    blocker_path = _bound_path(blocker, "manifest_path", "manifest_sha256")
    state_path = _bound_path(provisional)
    county_path = _bound_path(county_guardrail)
    authority_path = _bound_path(authority)
    normalization_path = _bound_path(
        normalization, "contract_path", "contract_sha256"
    )

    report_path_value = authority.get("aggregate_report_path")
    if not isinstance(report_path_value, str):
        raise GeographyMarketReportError("aggregate report path is invalid")
    operational_path = ROOT / report_path_value
    if authority.get("aggregate_report_sha256") != _sha(operational_path):
        raise GeographyMarketReportError("operational aggregate hash mismatch")
    operational = _load_json(operational_path)
    acquisition = _load_json(blocker_path)

    crosswalk_rows = list(csv.DictReader(io.StringIO(crosswalk_path.read_text())))
    county_rows = list(csv.DictReader(io.StringIO(county_path.read_text())))
    state_rows = list(csv.DictReader(io.StringIO(state_path.read_text())))
    if len(crosswalk_rows) != crosswalk.get("row_count"):
        raise GeographyMarketReportError("crosswalk row count is stale")
    if len({row["zip_code"] for row in crosswalk_rows}) != crosswalk.get(
        "unique_zip_count"
    ):
        raise GeographyMarketReportError("crosswalk ZIP count is stale")
    if not county_rows or any(float(row["multiplier"]) != 1.0 for row in county_rows):
        raise GeographyMarketReportError("county factors must remain exactly 1.0")
    if not state_rows or any(
        row["validation_status"] != "provisional_benchmark_adjustment"
        or row["cost_role"] != "benchmark_prior"
        or row["eligible_for_training_truth"].lower() != "false"
        for row in state_rows
    ):
        raise GeographyMarketReportError("state overlay lost provisional disposition")
    if acquisition.get("hud_authenticated_request_made") is not False:
        raise GeographyMarketReportError("acquisition blocker is no longer current")
    if operational.get("eligible_reviewed_final_paid") != 0:
        raise GeographyMarketReportError(
            "nonzero private support requires an authorized row-level evaluation"
        )
    if operational.get("private_identifiers_included") is not False:
        raise GeographyMarketReportError("operational aggregate is not privacy-safe")

    support = operational.get("independent_support")
    if not isinstance(support, Mapping):
        raise GeographyMarketReportError("operational support is invalid")
    return {
        "report_version": REPORT_VERSION,
        "as_of": operational.get("as_of"),
        "status": "NOT_READY",
        "reason_codes": [
            "no_qualifying_reviewed_outcomes",
            "insufficient_independent_projects",
            "insufficient_independent_properties",
            "insufficient_independent_vendors",
            "insufficient_independent_markets",
            "insufficient_date_coverage",
            "authorized_national_hud_usps_snapshot_unavailable",
        ],
        "contract": {
            "path": CONTRACT_PATH.relative_to(ROOT).as_posix(),
            "sha256": _sha(CONTRACT_PATH),
            "schema_version": contract.get("schema_version"),
        },
        "geographic_identity": {
            "version": identity.get("version"),
            "price_factor": 1.0,
            "has_price_effect": False,
            "state_allocation_eligibility_threshold": identity.get(
                "state_allocation_eligibility_threshold"
            ),
            "crosswalk_version": crosswalk.get("version"),
            "crosswalk_sha256": _sha(crosswalk_path),
            "crosswalk_rows": len(crosswalk_rows),
            "unique_zips": len({row["zip_code"] for row in crosswalk_rows}),
            "authoritative_snapshot_status": acquisition.get("status"),
            "authenticated_request_made": False,
        },
        "provisional_benchmark_overlay": {
            "version": provisional.get("version"),
            "status": "research_comparison_only",
            "row_count": len(state_rows),
            "sha256": _sha(state_path),
            "eligible_for_training_truth": False,
            "can_promote_learned_effect": False,
        },
        "county_factor_guardrail": {
            "version": county_guardrail.get("version"),
            "row_count": len(county_rows),
            "all_factors": 1.0,
            "stakeholder_review_status": "pending",
            "sha256": _sha(county_path),
        },
        "learned_market_effect": {
            "version": learned.get("version"),
            "challenger_version": learned.get("challenger_version"),
            "evaluation_version": learned.get("evaluation_version"),
            "status": "NOT_READY",
            "learned_weight": 0.0,
            "candidate_factor_by_component": {"labor": 1.0, "nonlabor": 1.0},
            "applied_factor_by_component": {"labor": 1.0, "nonlabor": 1.0},
            "production_promoted": False,
        },
        "eligible_reviewed_final_paid": 0,
        "support": {
            "projects": int(support.get("projects", 0)),
            "properties": int(support.get("properties", 0)),
            "vendors": 0,
            "markets": int(support.get("markets", 0)),
            "zips": 0,
            "scopes": int(support.get("scopes", 0)),
        },
        "date_coverage": operational.get("date_coverage"),
        "split_policy": contract.get("split_policy"),
        "normalization": {
            "version": normalization.get("version"),
            "order": normalization.get("order"),
            "contract_sha256": _sha(normalization_path),
        },
        "metrics": {
            "baseline": None,
            "challenger": None,
            "per_scope": None,
            "per_market": None,
            "reason": "no_qualifying_reviewed_outcomes",
        },
        "promotion_packet": {
            "status": "not_generated",
            "reviewer_ready": False,
            "production_decision_present": False,
            "reason": "all governed evidence criteria were not met",
        },
        "private_identifiers_included": False,
        "local_paths_included": False,
        "source_rows_included": False,
        "automatic_training_or_promotion": False,
        "input_hashes": {
            "operational_authority": _sha(authority_path),
            "operational_aggregate": _sha(operational_path),
            "normalization_contract": _sha(normalization_path),
        },
    }


def render_json(report: Mapping[str, object]) -> bytes:
    return (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")


def render_markdown(report: Mapping[str, object]) -> bytes:
    identity = report["geographic_identity"]
    support = report["support"]
    learned = report["learned_market_effect"]
    lines = [
        "# Geography identity and market challenger",
        "",
        f"- Status: **{report['status']}**",
        f"- Qualifying reviewed final-paid outcomes: **{report['eligible_reviewed_final_paid']}**",
        f"- Identity version: `{identity['version']}`; factor **1.0** (no price effect)",
        f"- Governed crosswalk: `{identity['crosswalk_version']}` ({identity['crosswalk_rows']} rows / {identity['unique_zips']} ZIPs)",
        f"- Authorized national snapshot: **{identity['authoritative_snapshot_status']}**; authenticated request made: **no**",
        "- State benchmark: **provisional research comparison only**, never outcome truth",
        f"- County factors: **1.0** across {report['county_factor_guardrail']['row_count']} counties",
        f"- Learned market effect: **{learned['status']}**, weight **{learned['learned_weight']}**, labor/nonlabor applied factors **1.0 / 1.0**",
        "",
        "## Evidence and evaluation",
        "",
        f"Independent support is projects {support['projects']}, properties {support['properties']}, vendors {support['vendors']}, markets {support['markets']}, ZIPs {support['zips']}, and scopes {support['scopes']}.",
        "No baseline/challenger metrics or production promotion packet can be produced without qualifying outcomes. The governed split remains identity-closed across property, project, document, family, vendor, market, ZIP, and future time.",
        "",
        "The report is aggregate and public-safe: it contains no private identifiers, source rows, local paths, reviewer details, or production decision.",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = build_report()
    expected = {
        REPORT_JSON_PATH: render_json(report),
        REPORT_MD_PATH: render_markdown(report),
    }
    if args.check:
        stale = [path for path, value in expected.items() if not path.is_file() or path.read_bytes() != value]
        if stale:
            raise SystemExit("stale geography report: " + ", ".join(path.relative_to(ROOT).as_posix() for path in stale))
        print("geography market challenger report is current")
        return 0
    for path, value in expected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

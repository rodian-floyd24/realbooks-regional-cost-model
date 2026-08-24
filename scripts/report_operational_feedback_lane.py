"""Generate privacy-safe operational feedback and readiness reports.

The private request store is read-only. Report companions contain aggregate
counts and metrics only; request IDs, property IDs, project IDs, notes,
addresses, and source references are never serialized.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from realbooks_cost_model.data.estimate_requests import EstimateRequestStore
from realbooks_cost_model.evaluation.operational_readiness import (
    challenger_readiness_report,
    property_project_linkage_audit,
    scope_intake_coverage,
)
from realbooks_cost_model.evaluation.operational_feedback import (
    ReadOnlyOperationalFeedbackAdapter,
    read_operational_feedback_aggregate,
    validate_privacy_safe_aggregate,
)
from realbooks_cost_model.evaluation.prospective_pilot import (
    build_outcome_backlog,
    evaluate_prospective_pilot,
    feedback_lane_audit,
)
from realbooks_cost_model.external.official_adapter import (
    load_official_feature_fixture,
)


DEFAULT_STORE = Path("outputs/estimate_requests/estimate_requests.csv")
DEFAULT_REPORT_DIR = Path("reports")
FIXTURE_PATH = Path(
    "data/reference/external_features/bls_ppi_bitemporal_fixture.json"
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )


def _table(mapping: dict[str, Any]) -> str:
    rows = ["| Metric | Value |", "|---|---:|"]
    for key, value in mapping.items():
        if isinstance(value, float):
            rendered = f"{value:.4f}"
        else:
            rendered = str(value)
        rows.append(f"| {key.replace('_', ' ').title()} | {rendered} |")
    return "\n".join(rows)


def _markdown(title: str, summary: str, sections: list[tuple[str, str]]) -> str:
    body = [f"# {title}", "", summary]
    for heading, content in sections:
        body.extend(["", f"## {heading}", "", content])
    return "\n".join(body).rstrip() + "\n"


def generate_reports(
    frame: pd.DataFrame,
    *,
    report_dir: Path,
    as_of: date,
    lifecycle_aggregate: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    report_dir.mkdir(parents=True, exist_ok=True)
    raw_lifecycle = (
        lifecycle_aggregate
        if lifecycle_aggregate is not None
        else ReadOnlyOperationalFeedbackAdapter().aggregate_report(as_of=as_of)
    )
    lifecycle = validate_privacy_safe_aggregate(raw_lifecycle, as_of=as_of)
    audit = feedback_lane_audit(frame)
    audit.update(
        {
            "governed_lifecycle_final_paid_events": int(
                lifecycle["by_truth_stage"].get("final_paid", 0)
            ),
            "governed_lifecycle_eligible_reviewed_final_paid": int(
                lifecycle["eligible_reviewed_final_paid"]
            ),
            "governed_lifecycle_learning_weight": float(
                lifecycle["learning_weight_total"]
            ),
        }
    )
    queue = build_outcome_backlog(frame, as_of=as_of)
    lifecycle_follow_up = sum(
        int(lifecycle["by_censoring_state"].get(state, 0))
        for state in (
            "open",
            "partially_performed",
            "disputed",
            "lost_to_follow_up",
            "unknown",
        )
    )
    queue_summary = {
        "total_requests": int(len(queue)),
        "requests_awaiting_follow_up": int(queue["follow_up_needed"].sum())
        if not queue.empty
        else 0,
        "by_follow_up_type": {
            str(key): int(value)
            for key, value in queue["follow_up_type"].value_counts().to_dict().items()
        }
        if not queue.empty
        else {},
        "by_priority": {
            str(key): int(value)
            for key, value in queue["priority"].value_counts().to_dict().items()
        }
        if not queue.empty
        else {},
        "queue_contains_private_request_identifiers": False,
        "governed_lifecycle_requests_awaiting_follow_up": lifecycle_follow_up,
        "operational_queue_location": (
            "Streamlit outcome panel or EstimateRequestStore.outcome_backlog()"
        ),
    }
    scope = scope_intake_coverage(frame)
    safe_scope = {
        "overall": scope["overall"],
        "by_cohort": {
            key: value
            for key, value in scope["by_cohort"].items()
            if key not in {"property", "project"}
        },
        "property_and_project_cohort_identifiers_suppressed": True,
    }
    linkage = property_project_linkage_audit(frame)
    fixture = load_official_feature_fixture(FIXTURE_PATH)
    external = {
        "schema_version": fixture.schema_version,
        "fixture_observations": len(fixture.observations),
        "fixture_snapshot_id": fixture.snapshot_id,
        "historical_as_of_join_implemented": True,
        "join_rule": "external_feature.available_at <= estimate_request.ts_request",
        "duplicate_key_rejection": True,
        "revision_tracking": True,
        "missingness_preserved": True,
        "production_serving_access": False,
        "live_ingestion_status": "BLOCKED_NOT_RUN",
        "implemented_source_fixture": "BLS PPI official public series",
        "priority_sources_not_yet_live": [
            "BLS QCEW",
            "BLS OEWS",
            "BLS ECI",
            "BLS PPI",
            "Census CBP",
            "Census Nonemployer Statistics",
            "HUD ZIP crosswalks",
            "permit-process sources",
            "FEMA disaster indicators",
            "property/appraiser attributes",
        ],
        "historical_as_of_coverage_of_real_requests": 0.0,
    }
    prospective_private = evaluate_prospective_pilot(frame, as_of=as_of)
    prospective = dict(prospective_private)
    prospective["by_property"] = {
        "groups_suppressed": len(prospective_private.get("by_property", {}))
    }
    prospective["by_project"] = {
        "groups_suppressed": len(prospective_private.get("by_project", {}))
    }
    prospective["identity_group_keys_suppressed_in_tracked_report"] = True
    readiness = challenger_readiness_report(
        frame,
        as_of=as_of,
        historical_as_of_coverage=external[
            "historical_as_of_coverage_of_real_requests"
        ],
    )
    readiness["governed_operational_feedback"] = {
        "status": lifecycle["status"],
        "eligible_reviewed_final_paid": lifecycle[
            "eligible_reviewed_final_paid"
        ],
        "independent_support": lifecycle["independent_support"],
        "date_coverage": lifecycle["date_coverage"],
        "automatic_training_or_promotion": lifecycle[
            "automatic_training_or_promotion"
        ],
    }
    if lifecycle["status"] == "NOT_READY":
        readiness["blocking_reasons"].append(
            "Governed lifecycle has not reached compatible reviewed final-paid support gates."
        )

    _write_json(report_dir / "operational_feedback_lane_audit.json", audit)
    (report_dir / "operational_feedback_lane_audit.md").write_text(
        _markdown(
            "Operational Feedback Lane Audit",
            (
                "This is an aggregate, read-only audit of the private estimate "
                "request store. It does not alter or backfill any request."
            ),
            [
                ("Current counts", _table(audit)),
                (
                    "Finding",
                    (
                        f"The store contains **{audit['total_estimate_requests']} "
                        "requests and "
                        f"{audit['eligible_prospective_outcomes']} eligible finalized "
                        "outcomes**. Infrastructure does not count as collected data."
                    ),
                ),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "operational_feedback_lifecycle.json", lifecycle)
    (report_dir / "operational_feedback_lifecycle.md").write_text(
        _markdown(
            "Governed Operational Feedback Lifecycle",
            (
                "This allowlisted aggregate covers immutable estimate bindings, "
                "typed financial stages, censoring, compatibility, anomaly review, "
                "and readiness. It contains no private event rows or identities."
            ),
            [
                (
                    "Eligibility",
                    _table(
                        {
                            "status": lifecycle["status"],
                            "eligible_reviewed_final_paid": lifecycle[
                                "eligible_reviewed_final_paid"
                            ],
                            "learning_weight_total": lifecycle[
                                "learning_weight_total"
                            ],
                            "automatic_training_or_promotion": lifecycle[
                                "automatic_training_or_promotion"
                            ],
                        }
                    ),
                ),
                ("Truth stages", _table(lifecycle["by_truth_stage"])),
                ("Censoring states", _table(lifecycle["by_censoring_state"])),
                ("Review states", _table(lifecycle["by_review_state"])),
                (
                    "Privacy boundary",
                    (
                        "Tenant, account, property, project, reviewer, document, "
                        "source-reference, and local-path values are suppressed."
                        " Financial totals and exact date coverage are also "
                        "suppressed below five independent projects."
                    ),
                ),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "outcome_followup_queue.json", queue_summary)
    (report_dir / "outcome_followup_queue.md").write_text(
        _markdown(
            "Outcome Follow-up Queue",
            (
                "The live queue remains in the private store/UI. This tracked "
                "report contains counts only and sends no communications."
            ),
            [
                (
                    "Summary",
                    _table(
                        {
                            "total_requests": queue_summary["total_requests"],
                            "requests_awaiting_follow_up": queue_summary[
                                "requests_awaiting_follow_up"
                            ],
                        }
                    ),
                ),
                (
                    "Follow-up types",
                    _table(queue_summary["by_follow_up_type"]),
                ),
                ("Priority", _table(queue_summary["by_priority"])),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "scope_intake_coverage.json", safe_scope)
    (report_dir / "scope_intake_coverage.md").write_text(
        _markdown(
            "Scope Intake Coverage",
            (
                "Coverage measures request-time declarations only. Later invoices "
                "are never backfilled as request-time knowledge."
            ),
            [
                (
                    "Overall coverage",
                    _table(
                        {
                            key: value["coverage"]
                            for key, value in safe_scope["overall"].items()
                        }
                    ),
                ),
                (
                    "Model boundary",
                    (
                        "These fields support interpretation and future research. "
                        "The production model still uses only service category and "
                        "subcategory."
                    ),
                ),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "property_project_linkage_audit.json", linkage)
    (report_dir / "property_project_linkage_audit.md").write_text(
        _markdown(
            "Property and Project Linkage Audit",
            (
                "Stable internal IDs support grouping and leakage prevention; "
                "addresses and derived episodes are not identity keys."
            ),
            [("Aggregate linkage quality", _table(linkage))],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "external_feature_store_readiness.json", external)
    (report_dir / "external_feature_store_readiness.md").write_text(
        _markdown(
            "External Feature Store Readiness",
            (
                "The bitemporal foundation is implemented for research only. No "
                "external value changes production estimates."
            ),
            [
                (
                    "Contract status",
                    _table(
                        {
                            "fixture_observations": external["fixture_observations"],
                            "historical_as_of_join_implemented": external[
                                "historical_as_of_join_implemented"
                            ],
                            "live_ingestion_status": external[
                                "live_ingestion_status"
                            ],
                            "production_serving_access": external[
                                "production_serving_access"
                            ],
                        }
                    ),
                ),
                (
                    "Current source status",
                    (
                        "One recorded official BLS PPI fixture exercises the "
                        "contract offline. Live priority-source ingestion was not "
                        "run and is explicitly blocked, not represented as success."
                    ),
                ),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "prospective_performance.json", prospective)
    (report_dir / "prospective_performance.md").write_text(
        _markdown(
            "Prospective Performance",
            (
                "Prospective actuals remain separate from retrospective validation. "
                "Small samples are descriptive and suppress interval estimates."
            ),
            [
                (
                    "Availability",
                    _table(
                        {
                            "status": prospective["status"],
                            "eligible_completed_outcomes": prospective[
                                "eligible_completed_outcomes"
                            ],
                            "unique_properties": prospective["unique_properties"],
                            "unique_projects": prospective["unique_projects"],
                            "observation_days": prospective["observation_days"],
                        }
                    ),
                ),
                (
                    "Upper-tail monitoring",
                    (
                        "The prespecified upper-tail threshold is $1,712.00, the "
                        "90th percentile of the frozen training snapshot. Any "
                        "retrospective realized-outcome decile is labeled separately."
                    ),
                ),
            ],
        ),
        encoding="utf-8",
    )

    _write_json(report_dir / "challenger_reevaluation_readiness.json", readiness)
    (report_dir / "challenger_reevaluation_readiness.md").write_text(
        _markdown(
            "Challenger Reevaluation Readiness",
            (
                "ADR 0014 gates are eligibility conditions, never automatic "
                "authorization to retrain or promote a challenger."
            ),
            [
                (
                    "Decision",
                    _table(
                        {
                            "status": readiness["status"],
                            "mechanical_research_gate": readiness[
                                "mechanical_research_gate"
                            ],
                            "moratorium_lifted": readiness["moratorium_lifted"],
                            "human_promotion_decision_required": readiness[
                                "human_promotion_decision_required"
                            ],
                        }
                    ),
                ),
                (
                    "Blocking reasons",
                    "\n".join(
                        f"- {reason}" for reason in readiness["blocking_reasons"]
                    )
                    or "No mechanical blocker; explicit human approval is still required.",
                ),
            ],
        ),
        encoding="utf-8",
    )
    return {
        "audit": audit,
        "queue": queue_summary,
        "scope": safe_scope,
        "linkage": linkage,
        "external": external,
        "prospective": prospective,
        "readiness": readiness,
        "lifecycle": lifecycle,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument(
        "--lifecycle-store",
        type=Path,
        help=(
            "Optional existing private operational-feedback SQLite store. It is "
            "opened in read-only mode and is never created or migrated."
        ),
    )
    args = parser.parse_args()
    frame = EstimateRequestStore(args.store).load()
    lifecycle = (
        read_operational_feedback_aggregate(
            args.lifecycle_store, as_of=args.as_of
        )
        if args.lifecycle_store is not None
        else None
    )
    reports = generate_reports(
        frame,
        report_dir=args.report_dir,
        as_of=args.as_of,
        lifecycle_aggregate=lifecycle,
    )
    print(
        f"requests={reports['audit']['total_estimate_requests']} "
        f"eligible={reports['audit']['eligible_prospective_outcomes']} "
        f"readiness={reports['readiness']['status']}"
    )


if __name__ == "__main__":
    main()

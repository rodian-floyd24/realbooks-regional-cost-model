#!/usr/bin/env python3
"""Build the aggregate, privacy-safe scope-governance v2 progress report."""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from realbooks_cost_model.pricing.presentation_taxonomy import (  # noqa: E402
    DEFAULT_PRESENTATION_TAXONOMY_PATH,
    load_presentation_taxonomy,
)
from realbooks_cost_model.pricing.scope_governance_v2 import (  # noqa: E402
    DEFAULT_QUORUM_POLICY_PATH,
    DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH,
    EMPTY_SCOPE_DECISION_SET_SHA256,
    ScopeDecisionV2,
    audit_scope_decision_bindings_v2,
    build_scope_review_queue_v2,
    compile_scope_decisions_v2,
    load_scope_decision_ledger_v2,
    load_quorum_policy,
    review_queue_jsonl_bytes,
    trusted_scope_decision_set_sha256,
    validate_scope_decision_integrity,
    validate_scope_governance_contract,
)


SOURCE_MANIFEST = Path("data/manifests/unified_pricing_source_inputs.v1.json")
RELEASE_MANIFEST = Path("data/manifests/unified_pricing_release.v2.json")
LINEAGE_MANIFEST = Path("data/manifests/authoritative_costbook_version_lineage.v1.json")
MAPPING = Path(
    "data/processed/insurance_costbook/insurance_2026_q2_job_scope_mapping.v1.csv"
)
CANDIDATE_MAPPING = Path(
    "data/processed/insurance_costbook/insurance_scope_decision_compilation.v1/"
    "candidate_mapping.v1.csv"
)
SOURCE_ROWS = Path(
    "data/processed/insurance_costbook/insurance_2026_q2_costbook_all_rows.v1.csv"
)
TARGET_CATALOG = Path("data/reference/faster_freedom_scope_catalog.csv")
PRIORITY_SCOPE_REGISTRY = Path(
    "data/reference/rehab_priority_scope_registry.v1.csv"
)
DECISION_LEDGER = Path(
    "data/private/insurance_costbook/scope_family_decisions.v2.jsonl"
)
GOVERNANCE_STATE = Path(
    "data/manifests/scope_mapping_governance_state.v2.json"
)
OUTPUT_JSON = Path("reports/scope_mapping_governance.v2.json")
OUTPUT_MARKDOWN = Path("reports/scope_mapping_governance.md")
REPORT_VERSION = "scope-mapping-governance-report.v2"
BUILDER_VERSION = "scope-mapping-governance-report-builder.v2"
STATE_VERSION = "scope-mapping-governance-state.v2"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return payload


def _verified_private_frame(
    path: Path,
    *,
    expected_sha256: str,
    expected_rows: int,
) -> pd.DataFrame:
    if not path.is_file():
        raise ValueError(f"required authorized local aggregate input is unavailable: {path}")
    if _sha256(path) != expected_sha256:
        raise ValueError(f"authorized local input hash is stale: {path}")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, low_memory=False)
    if len(frame) != expected_rows:
        raise ValueError(f"authorized local input row count is stale: {path}")
    return frame


def _report_as_of(value: datetime | date | None = None) -> datetime:
    if value is None:
        if not GOVERNANCE_STATE.is_file():
            raise ValueError(
                "initial scope governance state requires an explicit --as-of date"
            )
        existing = _load_json(GOVERNANCE_STATE)
        raw_as_of = existing.get("as_of")
        if not isinstance(raw_as_of, str):
            raise ValueError("existing scope governance state lacks a valid as_of")
        value = datetime.fromisoformat(raw_as_of.replace("Z", "+00:00"))
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime.combine(value, time.min, tzinfo=timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("scope governance report as_of must be timezone-aware")
    return value.astimezone(timezone.utc)


def _load_decision_ledger() -> tuple[ScopeDecisionV2, ...]:
    return load_scope_decision_ledger_v2(
        DECISION_LEDGER,
        trusted_decision_set_sha256=trusted_scope_decision_set_sha256(),
    )


def _decision_set_sha256(decisions: tuple[ScopeDecisionV2, ...]) -> str:
    """Hash a validated decision set using the governed set-hash contract."""

    hashes = sorted(item.decision_sha256 for item in decisions)
    return hashlib.sha256("\n".join(hashes).encode("utf-8")).hexdigest()


def _validated_ledger_prefix(
    current_bytes: bytes,
    *,
    byte_count: int,
    decision_count: int,
    ledger_sha256: str | None,
    decision_set_sha256: str,
) -> tuple[ScopeDecisionV2, ...]:
    """Validate one historical ledger prefix without trusting current bytes."""

    if byte_count < 0 or decision_count < 0 or len(current_bytes) < byte_count:
        raise ValueError("existing scope governance state has invalid ledger prefix")
    prefix = current_bytes[:byte_count]
    prefix_sha256 = hashlib.sha256(prefix).hexdigest() if prefix else None
    if prefix_sha256 != ledger_sha256:
        raise ValueError(
            "append-only v2 decision ledger prefix was removed or rewritten"
        )
    try:
        decisions = tuple(
            validate_scope_decision_integrity(
                ScopeDecisionV2.model_validate_json(line)
            )
            for line in prefix.decode("utf-8").splitlines()
            if line.strip()
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("existing scope governance ledger prefix is invalid") from exc
    if len(decisions) != decision_count:
        raise ValueError("existing scope governance ledger prefix count is stale")
    if len({item.decision_id for item in decisions}) != len(decisions):
        raise ValueError("existing scope governance ledger prefix repeats a decision ID")
    if _decision_set_sha256(decisions) != decision_set_sha256:
        raise ValueError("existing scope governance decision-set digest is stale")
    return decisions


def _previous_compilation_basis(
    decisions: tuple[ScopeDecisionV2, ...],
) -> tuple[tuple[ScopeDecisionV2, ...], dict[str, Any]]:
    """Resolve the prior trusted ledger used to derive invalidation lineage.

    When the ledger has advanced, the existing tracked state is the prior
    checkpoint.  When it has not advanced, the state retains the earlier
    compilation basis so repeated builds remain byte-for-byte idempotent.
    """

    current_bytes = DECISION_LEDGER.read_bytes() if DECISION_LEDGER.is_file() else b""
    if not GOVERNANCE_STATE.is_file():
        return (), {
            "previous_decision_count": 0,
            "previous_decision_set_sha256": EMPTY_SCOPE_DECISION_SET_SHA256,
            "previous_ledger_byte_count": 0,
            "previous_ledger_sha256": None,
        }
    existing = _load_json(GOVERNANCE_STATE)
    if existing.get("schema_version") != STATE_VERSION:
        raise ValueError("existing scope governance state has an unsupported schema")
    previous_ledger = existing.get("decision_ledger")
    previous_inputs = existing.get("input_artifacts")
    if not isinstance(previous_ledger, dict) or not isinstance(previous_inputs, dict):
        raise ValueError("existing scope governance state lacks ledger prefix binding")
    bound_bytes = previous_ledger.get("byte_count")
    bound_count = previous_ledger.get("decision_count")
    bound_set_sha256 = previous_ledger.get("decision_set_sha256")
    bound_ledger_sha256 = previous_inputs.get("decision_ledger_sha256")
    if bound_bytes is None and bound_count == 0:
        bound_bytes = 0  # Safe migration from the initial empty-ledger state.
    if not isinstance(bound_bytes, int) or bound_bytes < 0:
        raise ValueError("existing scope governance state has invalid ledger byte count")
    if not isinstance(bound_count, int) or bound_count < 0:
        raise ValueError("existing scope governance state has invalid decision count")
    if not isinstance(bound_set_sha256, str):
        raise ValueError("existing scope governance state lacks a decision-set digest")
    bound_decisions = _validated_ledger_prefix(
        current_bytes,
        byte_count=bound_bytes,
        decision_count=bound_count,
        ledger_sha256=bound_ledger_sha256,
        decision_set_sha256=bound_set_sha256,
    )

    current_set_sha256 = _decision_set_sha256(decisions)
    if bound_set_sha256 != current_set_sha256:
        return bound_decisions, {
            "previous_decision_count": bound_count,
            "previous_decision_set_sha256": bound_set_sha256,
            "previous_ledger_byte_count": bound_bytes,
            "previous_ledger_sha256": bound_ledger_sha256,
        }

    persisted_basis = existing.get("compilation_basis")
    if not isinstance(persisted_basis, dict):
        return bound_decisions, {
            "previous_decision_count": bound_count,
            "previous_decision_set_sha256": bound_set_sha256,
            "previous_ledger_byte_count": bound_bytes,
            "previous_ledger_sha256": bound_ledger_sha256,
        }
    basis_count = persisted_basis.get("previous_decision_count")
    basis_set_sha256 = persisted_basis.get("previous_decision_set_sha256")
    basis_bytes = persisted_basis.get("previous_ledger_byte_count")
    basis_ledger_sha256 = persisted_basis.get("previous_ledger_sha256")
    if (
        not isinstance(basis_count, int)
        or not isinstance(basis_bytes, int)
        or not isinstance(basis_set_sha256, str)
    ):
        raise ValueError("scope governance compilation basis is malformed")
    basis_decisions = _validated_ledger_prefix(
        current_bytes,
        byte_count=basis_bytes,
        decision_count=basis_count,
        ledger_sha256=basis_ledger_sha256,
        decision_set_sha256=basis_set_sha256,
    )
    return basis_decisions, dict(persisted_basis)


def _report_compilation_summary(
    queue: tuple[Any, ...] | list[Any],
    valid_decisions: tuple[ScopeDecisionV2, ...],
    *,
    binding_findings: dict[str, tuple[str, ...]],
    timestamp: datetime,
    trusted_decision_set_sha256: str,
    previous_decision_set_sha256: str,
    previous_decisions: tuple[ScopeDecisionV2, ...],
) -> dict[str, Any]:
    """Return a servable compilation or a non-authorizing stale-ledger audit.

    A filtered decision subset is never presented to the production compiler
    with a digest derived from that subset.  When any complete-ledger binding
    is stale, the report records aggregate blockers and deliberately exposes
    no active mapping candidate.
    """

    queue_sha256 = hashlib.sha256(review_queue_jsonl_bytes(queue)).hexdigest()
    if binding_findings:
        statuses = {"stale_binding": len(binding_findings)}
        for decision in valid_decisions:
            if decision.reviewed_at > timestamp:
                status = "future_reviewed"
            elif decision.effective_from > timestamp.date():
                status = "future_effective"
            elif decision.effective_to < timestamp.date():
                status = "expired"
            else:
                status = "nonstale_current_window_uncompiled"
            statuses[status] = statuses.get(status, 0) + 1
        return {
            "queue_sha256": queue_sha256,
            "status_counts": statuses,
            "active_disposition_counts": {},
            "current_reviewed_source_family_keys": [],
            "compiled_candidate": {
                "status": "audit_blocked_stale_decision_bindings_not_compiled",
                "compilation_sha256": None,
                "active_exact_mapping_count": 0,
                "active_component_relationship_count": 0,
                "active_assembly_candidate_count": 0,
                "active_target_scope_ids": [],
                "active_mapping_materialized": False,
                "canonical_rebuild_allowed": False,
                "automatic_rebuild_allowed": False,
                "automatic_production_promotion_allowed": False,
            },
        }

    compilation = compile_scope_decisions_v2(
        queue,
        valid_decisions,
        as_of=timestamp,
        trusted_decision_set_sha256=trusted_decision_set_sha256,
        previous_decision_set_sha256=previous_decision_set_sha256,
        previous_decisions=previous_decisions,
    )
    statuses: dict[str, int] = {}
    dispositions: dict[str, int] = {}
    for item in compilation.decisions:
        statuses[item.derived_status] = statuses.get(item.derived_status, 0) + 1
        if item.derived_status == "active":
            key = item.disposition.value
            dispositions[key] = dispositions.get(key, 0) + 1
    active_exact = compilation.active_exact_mappings
    active_components = compilation.component_relationships
    active_assemblies = compilation.assembly_candidates
    current_reviewed_families = sorted(
        {
            item.source_family_key
            for item in compilation.decisions
            if item.derived_status == "active"
        }
    )
    return {
        "queue_sha256": compilation.queue_sha256,
        "status_counts": statuses,
        "active_disposition_counts": dispositions,
        "current_reviewed_source_family_keys": current_reviewed_families,
        "compiled_candidate": {
            "status": "compiled_candidate_not_materialized",
            "compilation_sha256": hashlib.sha256(
                json.dumps(
                    compilation.model_dump(mode="json"),
                    allow_nan=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest(),
            "previous_decision_set_sha256": (
                compilation.previous_decision_set_sha256
            ),
            "invalidated_downstream_artifacts": list(
                compilation.invalidated_downstream_artifacts
            ),
            "active_exact_mapping_count": len(active_exact),
            "active_component_relationship_count": len(active_components),
            "active_assembly_candidate_count": len(active_assemblies),
            "active_target_scope_ids": sorted(set(active_exact.values())),
            "active_mapping_materialized": False,
            "canonical_rebuild_allowed": not valid_decisions,
            "automatic_rebuild_allowed": False,
            "automatic_production_promotion_allowed": False,
        },
    }


def _priority_scope_effect_reason(
    *,
    decision_count: int,
    status_counts: dict[str, int],
    compiled_status: str,
) -> str:
    """Describe priority effects without calling uncompiled decisions active."""

    if compiled_status == "audit_blocked_stale_decision_bindings_not_compiled":
        return "stale_decision_bindings_block_active_compilation"
    if status_counts.get("active", 0):
        return "active_v2_decisions_invalidate_bound_dependencies"
    if decision_count:
        return "no_active_v2_decisions_at_report_as_of"
    return "no_final_v2_decision_set_exists"


def _review_progress_counts(
    candidate_mapping: pd.DataFrame,
    *,
    current_reviewed_source_family_keys: tuple[str, ...] | list[str],
) -> dict[str, int]:
    """Derive unique current-family backlog counts from governed state."""

    required = {
        "duplicate_family_id",
        "substantive_disposition",
        "human_signoff_required",
    }
    missing = sorted(required - set(candidate_mapping.columns))
    if missing:
        raise ValueError(
            "candidate mapping lacks reviewer-progress fields: "
            + ", ".join(missing)
        )
    family_ids = candidate_mapping["duplicate_family_id"].astype(str).str.strip()
    if family_ids.eq("").any() or family_ids.duplicated().any():
        raise ValueError("candidate mapping family IDs must be populated and unique")
    dispositions = (
        candidate_mapping["substantive_disposition"].astype(str).str.strip()
    )
    signoff = (
        candidate_mapping["human_signoff_required"]
        .astype(str)
        .str.strip()
        .str.casefold()
        .eq("true")
    )
    pending_initial = set(
        family_ids.loc[signoff & dispositions.ne("not_reviewed")]
    )
    unreviewed_initial = set(family_ids.loc[dispositions.eq("not_reviewed")])
    if pending_initial & unreviewed_initial:
        raise ValueError("candidate review backlog categories overlap")
    current_reviewed = {
        str(item).strip()
        for item in current_reviewed_source_family_keys
        if str(item).strip()
    }
    resolved_pending = pending_initial & current_reviewed
    resolved_unreviewed = unreviewed_initial & current_reviewed
    return {
        "current_reviewed_source_family_count": len(current_reviewed),
        "current_reviewed_quarantined_family_count": len(
            resolved_pending | resolved_unreviewed
        ),
        "pending_human_signoff_family_count": len(
            pending_initial - current_reviewed
        ),
        "unreviewed_family_count": len(unreviewed_initial - current_reviewed),
    }


def build_governance_state(
    *, as_of: datetime | date | None = None
) -> dict[str, Any]:
    """Build the release-bindable aggregate state from the complete local ledger."""

    timestamp = _report_as_of(as_of)
    source_manifest = _load_json(SOURCE_MANIFEST)
    insurance = source_manifest["sources"]["insurance_2026_q2"]
    crosswalk = insurance["governed_job_scope_crosswalk"]
    candidate = insurance["governed_job_scope_candidate_mapping"]
    source_artifact = insurance["artifact"]
    mapping = _verified_private_frame(
        MAPPING,
        expected_sha256=crosswalk["sha256"],
        expected_rows=int(crosswalk["row_count"]),
    )
    source = _verified_private_frame(
        SOURCE_ROWS,
        expected_sha256=source_artifact["sha256"],
        expected_rows=int(source_artifact["row_count"]),
    )
    candidate_mapping = _verified_private_frame(
        CANDIDATE_MAPPING,
        expected_sha256=candidate["sha256"],
        expected_rows=int(candidate["row_count"]),
    )
    contract = validate_scope_governance_contract()
    downstream = contract["downstream_dependency_graph"]
    trusted_current_decision_set = trusted_scope_decision_set_sha256()
    decisions = _load_decision_ledger()
    prior_decisions: dict[str, list[str]] = {}
    for decision in decisions:
        prior_decisions.setdefault(decision.source_family_key, []).append(
            decision.decision_id
        )
    queue = build_scope_review_queue_v2(
        mapping,
        source_rows=source,
        actual_source_rows_sha256=_sha256(SOURCE_ROWS),
        actual_target_catalog_sha256=_sha256(TARGET_CATALOG),
        downstream_artifacts=tuple(
            sorted(
                item
                for values in downstream.values()
                for item in values
            )
        ),
        prior_decisions_by_family=prior_decisions,
    )
    previous_decisions, compilation_basis = _previous_compilation_basis(decisions)
    binding_findings = audit_scope_decision_bindings_v2(queue, decisions)
    stale_ids = set(binding_findings)
    changed = True
    while changed:
        changed = False
        for decision in decisions:
            predecessor = decision.supersedes_decision_id
            if decision.decision_id not in stale_ids and predecessor in stale_ids:
                binding_findings[decision.decision_id] = (
                    "supersession_predecessor_binding_stale",
                )
                stale_ids.add(decision.decision_id)
                changed = True
    valid_decisions = tuple(
        decision for decision in decisions if decision.decision_id not in stale_ids
    )
    compilation_summary = _report_compilation_summary(
        queue,
        valid_decisions,
        binding_findings=binding_findings,
        timestamp=timestamp,
        trusted_decision_set_sha256=trusted_current_decision_set,
        previous_decision_set_sha256=compilation_basis[
            "previous_decision_set_sha256"
        ],
        previous_decisions=previous_decisions,
    )
    current_reviewed_source_family_keys = compilation_summary.pop(
        "current_reviewed_source_family_keys"
    )
    review_progress = _review_progress_counts(
        candidate_mapping,
        current_reviewed_source_family_keys=current_reviewed_source_family_keys,
    )
    statuses = compilation_summary["status_counts"]
    dispositions = compilation_summary["active_disposition_counts"]
    decision_set_sha256 = hashlib.sha256(
        "\n".join(sorted(item.decision_sha256 for item in decisions)).encode("utf-8")
    ).hexdigest()
    binding_reason_counts: dict[str, int] = {}
    for reasons in binding_findings.values():
        for reason in reasons:
            binding_reason_counts[reason] = binding_reason_counts.get(reason, 0) + 1
    return {
        "schema_version": STATE_VERSION,
        "builder_version": BUILDER_VERSION,
        "as_of": timestamp.isoformat().replace("+00:00", "Z"),
        "as_of_basis": "explicit_cli_or_existing_governance_state",
        "compilation_basis": compilation_basis,
        "review_progress": review_progress,
        "input_artifacts": {
            "source_manifest_sha256": _sha256(SOURCE_MANIFEST),
            "base_mapping_sha256": _sha256(MAPPING),
            "source_rows_sha256": _sha256(SOURCE_ROWS),
            "target_catalog_sha256": _sha256(TARGET_CATALOG),
            "governance_contract_sha256": _sha256(
                DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH
            ),
            "presentation_taxonomy_sha256": _sha256(
                DEFAULT_PRESENTATION_TAXONOMY_PATH
            ),
            "quorum_policy_sha256": _sha256(DEFAULT_QUORUM_POLICY_PATH),
            "decision_ledger_sha256": (
                _sha256(DECISION_LEDGER) if DECISION_LEDGER.is_file() else None
            ),
        },
        "queue": {
            "record_count": len(queue),
            "source_family_count": len({item.source_family_key for item in queue}),
            "queue_sha256": compilation_summary["queue_sha256"],
            "unseen_or_stale_binding_count": sum(
                "unseen_source_binding_requires_review" in item.reason_codes
                or "source_family_missing_from_current_source" in item.reason_codes
                for item in queue
            ),
        },
        "decision_ledger": {
            "status": (
                "blocked_stale_final_v2_decisions"
                if binding_findings
                else (
                    "present_validated_final_v2_decisions"
                    if decisions
                    else "absent_no_final_v2_decisions"
                )
            ),
            "decision_count": len(decisions),
            "decision_set_sha256": decision_set_sha256,
            "byte_count": (
                DECISION_LEDGER.stat().st_size if DECISION_LEDGER.is_file() else 0
            ),
            "stale_binding_count": len(binding_findings),
            "stale_binding_reason_counts": dict(sorted(binding_reason_counts.items())),
            "status_counts": dict(sorted(statuses.items())),
            "active_disposition_counts": dict(sorted(dispositions.items())),
        },
        "compiled_candidate": compilation_summary["compiled_candidate"],
        "historical_v1": {
            "mapping_sha256": crosswalk["sha256"],
            "rule_approved_exact_count": int(crosswalk["approved_mapping_count"]),
            "human_reviewed_decision_count": 0,
            "mutation_allowed": False,
        },
    }


def build_payload(
    *,
    as_of: datetime | date | None = None,
    governance_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recompute aggregate progress from the currently bound local artifacts."""

    governance_state = governance_state or build_governance_state(as_of=as_of)
    contract = validate_scope_governance_contract()
    taxonomy = load_presentation_taxonomy()
    quorum = load_quorum_policy()
    source_manifest = _load_json(SOURCE_MANIFEST)
    release = _load_json(RELEASE_MANIFEST)
    lineage = _load_json(LINEAGE_MANIFEST)
    insurance = source_manifest["sources"]["insurance_2026_q2"]
    crosswalk = insurance["governed_job_scope_crosswalk"]
    candidate = insurance["governed_job_scope_candidate_mapping"]
    mapping = _verified_private_frame(
        MAPPING,
        expected_sha256=crosswalk["sha256"],
        expected_rows=int(crosswalk["row_count"]),
    )
    candidate_mapping = _verified_private_frame(
        CANDIDATE_MAPPING,
        expected_sha256=candidate["sha256"],
        expected_rows=int(candidate["row_count"]),
    )

    mapping_counts = mapping["mapping_status"].value_counts().to_dict()
    if int(mapping_counts.get("approved", 0)) != int(
        crosswalk["approved_mapping_count"]
    ):
        raise ValueError("source manifest approved mapping count is stale")
    if int(mapping_counts.get("quarantined", 0)) != int(
        crosswalk["quarantined_mapping_count"]
    ):
        raise ValueError("source manifest quarantined mapping count is stale")
    status = candidate_mapping["substantive_disposition"].value_counts().to_dict()
    expected_candidate_counts = {
        "approve_component_relationship": int(candidate["component_relationship_count"]),
        "assembly_required": int(candidate["assembly_candidate_count"]),
        "reject_mapping": int(candidate["rejected_candidate_count"]),
        "needs_source_clarification": int(candidate["deferred_candidate_count"]),
    }
    for name, expected in expected_candidate_counts.items():
        if int(status.get(name, 0)) != expected:
            raise ValueError(f"candidate disposition count is stale: {name}")

    # Pandas converts a boolean Series to a scalar only through sum; keep the
    # expression explicit so family counts cannot be confused with rows.
    unit_blockers = int(
        (~mapping["unit_bridge_status"].isin({"exact", "convertible"})).sum()
    )
    action_blockers = int(
        (~mapping["action_bridge_status"].eq("compatible")).sum()
    )
    grain_blockers = int(
        mapping["bridge_kind"].isin({"assembly_component", "assembly_required"}).sum()
    )
    distinct_candidate_scopes = int(
        mapping.loc[mapping["target_scope_id"].ne(""), "target_scope_id"].nunique()
    )
    priority_registry = pd.read_csv(
        PRIORITY_SCOPE_REGISTRY,
        dtype=str,
        keep_default_na=False,
        low_memory=False,
    )
    required_priority_columns = {"scope_id", "priority_tier"}
    if not required_priority_columns.issubset(priority_registry.columns):
        raise ValueError("priority scope registry is missing governed identity fields")
    if priority_registry["scope_id"].eq("").any() or priority_registry[
        "scope_id"
    ].duplicated().any():
        raise ValueError("priority scope registry IDs must be populated and unique")
    decision_state = governance_state["decision_ledger"]
    compiled_state = governance_state["compiled_candidate"]
    review_progress = governance_state["review_progress"]
    status_counts = decision_state["status_counts"]
    active_dispositions = decision_state["active_disposition_counts"]
    priority_scope_ids = set(
        priority_registry.loc[
            priority_registry["priority_tier"].eq("priority"), "scope_id"
        ]
    )
    affected_priority_scopes = sorted(
        set(compiled_state["active_target_scope_ids"]) & priority_scope_ids
    )
    progress = {
        "source_family_count": int(crosswalk["row_count"]),
        "source_row_count": int(crosswalk["source_row_count"]),
        "historical_rule_approved_exact": int(crosswalk["approved_mapping_count"]),
        "quarantined_families": int(crosswalk["quarantined_mapping_count"]),
        "human_reviewed_decisions": int(decision_state["decision_count"]),
        "human_reviewed_current_families": int(
            review_progress["current_reviewed_source_family_count"]
        ),
        "human_reviewed_approved_exact": int(
            compiled_state["active_exact_mapping_count"]
        ),
        "pending_human_signoff": int(
            review_progress["pending_human_signoff_family_count"]
        ),
        "proposed_component_relationships": int(candidate["component_relationship_count"]),
        "proposed_assembly_candidates": int(candidate["assembly_candidate_count"]),
        "proposed_rejected": int(candidate["rejected_candidate_count"]),
        "proposed_deferred": int(candidate["deferred_candidate_count"]),
        "unreviewed_families": int(review_progress["unreviewed_family_count"]),
        "unit_compatibility_blockers": unit_blockers,
        "action_compatibility_blockers": action_blockers,
        "grain_relationship_blockers": grain_blockers,
        "active_human_rejected": int(active_dispositions.get("reject", 0)),
        "active_human_deferred": int(active_dispositions.get("defer", 0)),
        "expired_final_v2_decisions": int(status_counts.get("expired", 0)),
        "future_final_v2_decisions": int(
            status_counts.get("future_effective", 0)
            + status_counts.get("future_reviewed", 0)
        ),
        "stale_hash_final_v2_decisions": int(
            decision_state["stale_binding_count"]
        ),
        "distinct_candidate_target_scopes": distinct_candidate_scopes,
        "production_priority_scopes_changed": len(affected_priority_scopes),
    }
    if (
        progress["pending_human_signoff"]
        + progress["unreviewed_families"]
        + int(review_progress["current_reviewed_quarantined_family_count"])
        != int(crosswalk["quarantined_mapping_count"])
    ):
        raise ValueError("pending plus unreviewed does not reconcile to quarantine")

    return {
        "schema_version": REPORT_VERSION,
        "builder_version": BUILDER_VERSION,
        "as_of": governance_state["as_of"],
        "input_artifacts": {
            str(SOURCE_MANIFEST): _sha256(SOURCE_MANIFEST),
            str(RELEASE_MANIFEST): _sha256(RELEASE_MANIFEST),
            str(LINEAGE_MANIFEST): _sha256(LINEAGE_MANIFEST),
            str(DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH.relative_to(ROOT)): _sha256(
                DEFAULT_SCOPE_GOVERNANCE_CONTRACT_PATH
            ),
            str(DEFAULT_PRESENTATION_TAXONOMY_PATH.relative_to(ROOT)): _sha256(
                DEFAULT_PRESENTATION_TAXONOMY_PATH
            ),
            str(DEFAULT_QUORUM_POLICY_PATH.relative_to(ROOT)): _sha256(
                DEFAULT_QUORUM_POLICY_PATH
            ),
            str(MAPPING): _sha256(MAPPING),
            str(CANDIDATE_MAPPING): _sha256(CANDIDATE_MAPPING),
            str(PRIORITY_SCOPE_REGISTRY): _sha256(PRIORITY_SCOPE_REGISTRY),
            str(GOVERNANCE_STATE): hashlib.sha256(
                (
                    json.dumps(
                        governance_state,
                        allow_nan=False,
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n"
                ).encode("utf-8")
            ).hexdigest(),
        },
        "versions": {
            "base_crosswalk": crosswalk["schema_version"],
            "candidate_mapping": candidate["schema_version"],
            "scope_governance_contract": contract["contract_version"],
            "presentation_taxonomy": taxonomy.config_version,
            "quorum_policy": quorum.policy_version,
        },
        "progress": progress,
        "state_separation": {
            "generated_mapping_is_human_decision": False,
            "semantic_candidate_compilation_is_human_signoff": False,
            "compiled_v2_active_crosswalk_exists": bool(
                compiled_state["active_mapping_materialized"]
            ),
            "historical_v1_mapping_rewritten": False,
            "scope_decision_set_changed": bool(decision_state["decision_count"]),
            "calculator_presentation_configuration_changed": True,
            "release_manifest_refingerprinted_for_display_configuration": True,
            "production_model_or_head_promotion_changed": False,
            "production_pricing_semantics_changed": False,
            "release_version": release["release_version"],
            "lineage_human_reviewed_decisions": lineage["governance"][
                "insurance_scope_mapping_human_reviewed_decision_family_count"
            ],
        },
        "priority_scope_effects": {
            "active_decision_affected_scope_count": len(affected_priority_scopes),
            "active_decision_affected_scope_ids": affected_priority_scopes,
            "reason": _priority_scope_effect_reason(
                decision_count=int(decision_state["decision_count"]),
                status_counts=status_counts,
                compiled_status=str(compiled_state["status"]),
            ),
        },
        "quorum_notice": {
            "necessary_not_sufficient": True,
            "automatic_approval": False,
            "independent_identifiers_not_rows": True,
            "component_children_count_as_independent_support": False,
        },
        "downstream_invalidation": {
            "decision_change_requires_invalidation": True,
            "automatic_rebuild_allowed": False,
            "automatic_production_promotion_allowed": False,
            "dependency_graph": contract["downstream_dependency_graph"],
        },
        "privacy": {
            "aggregate_only": True,
            "contains_source_family_labels": False,
            "contains_private_rows": False,
            "contains_reviewer_identifiers": False,
            "contains_local_absolute_paths": False,
        },
    }


def governance_state_bytes(
    *,
    as_of: datetime | date | None = None,
    state: dict[str, Any] | None = None,
) -> bytes:
    state = state or build_governance_state(as_of=as_of)
    return (
        json.dumps(state, allow_nan=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def render_artifacts(
    *,
    as_of: datetime | date | None = None,
    governance_state: dict[str, Any] | None = None,
) -> tuple[bytes, bytes]:
    payload = build_payload(as_of=as_of, governance_state=governance_state)
    json_bytes = (
        json.dumps(payload, allow_nan=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    progress = payload["progress"]
    markdown = f"""# Scope mapping governance v2 progress

Status: `NOT_PROMOTED_MANUAL_REVIEW_REQUIRED`.

The current source artifacts reproduce {progress['source_family_count']:,}
Insurance families across {progress['source_row_count']:,} source rows. The
historical v1 mapping retains {progress['historical_rule_approved_exact']}
rule-approved exact families and {progress['pending_human_signoff']}
candidate families remain pending governed human sign-off. There are still
{progress['human_reviewed_decisions']:,} human-reviewed decision records and
{progress['human_reviewed_approved_exact']:,} active human-reviewed exact approvals.

## Aggregate progress

| State | Families |
|---|---:|
| Historical rule-approved exact | {progress['historical_rule_approved_exact']} |
| Quarantined | {progress['quarantined_families']:,} |
| Pending human sign-off | {progress['pending_human_signoff']} |
| Human decision records | {progress['human_reviewed_decisions']} |
| Current human-reviewed families | {progress['human_reviewed_current_families']} |
| Active human exact approvals | {progress['human_reviewed_approved_exact']} |
| Active human rejections | {progress['active_human_rejected']} |
| Active human deferrals | {progress['active_human_deferred']} |
| Expired final v2 decisions | {progress['expired_final_v2_decisions']} |
| Future final v2 decisions | {progress['future_final_v2_decisions']} |
| Stale-bound final v2 decisions | {progress['stale_hash_final_v2_decisions']} |
| Proposed component relationships | {progress['proposed_component_relationships']} |
| Proposed assembly candidates | {progress['proposed_assembly_candidates']} |
| Proposed rejected | {progress['proposed_rejected']} |
| Proposed deferred | {progress['proposed_deferred']} |
| Unreviewed | {progress['unreviewed_families']:,} |
| Unit compatibility blockers | {progress['unit_compatibility_blockers']:,} |
| Action compatibility blockers | {progress['action_compatibility_blockers']:,} |
| Grain/relationship blockers | {progress['grain_relationship_blockers']:,} |

The proposed component, assembly, rejected, and deferred counts are from the
existing semantic candidate compilation; they are not human decisions.
`component_of` and `assembly_candidate` remain non-pricing relationships and
cannot imply unit conversion, component summation, or all-in truth.

## Workflow and serving boundary

Use `python scripts/review_insurance_scope_family.py --family <opaque-family-id>`
to inspect one local family. The CLI is read-only and prints immutable source,
candidate, compatibility, normalization, lineage, and downstream-impact
fields. Decisions live in a separate append-only private input and bind the
exact family, variant, effective interval, source version/hashes, candidate,
and compatibility result. A non-empty ledger is accepted only when the operator
independently supplies its current decision-set digest through
`REALBOOKS_SCOPE_DECISION_SET_SHA256`; neither the ledger nor its tracked
aggregate state can authorize its own current digest. An absent variable trusts
only the canonical empty decision set and therefore fails closed for any
non-empty or missing expected ledger.

Any accepted decision-set change marks the configured mapping, canonical
evidence, estimator/evaluation, release, public bundle, and deployment
attestation dependencies stale. It never rebuilds or promotes them
automatically. The accepted release remains `{payload['state_separation']['release_version']}`.
Its tracked-input fingerprint includes the new display-only configuration and
loader, but no model, head, mapping decision, or production promotion changed.

The calculator's category order, display labels, stable-scope presentation
rules, and allowlisted display metadata now load from
`calculator_presentation_taxonomy.v2.json`. Pricing identities and serving
semantics remain stable scope IDs.

Quorum counts independent families, properties, projects, and markets—not
duplicated rows, repeated snapshots, or component children. Meeting a quorum
is necessary evidence for its stated use and never automatic approval.

This report is aggregate-only. It contains no source-family examples, private
rows, reviewer identifiers, or absolute local paths.
"""
    return json_bytes, markdown.encode("utf-8")


def _check(path: Path, expected: bytes) -> None:
    if not path.is_file() or path.read_bytes() != expected:
        raise SystemExit(f"{path} is stale; regenerate it")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help=(
            "UTC decision-evaluation date. Required for the initial build; "
            "later checks reuse the bound governance-state date by default."
        ),
    )
    args = parser.parse_args()
    state = build_governance_state(as_of=args.as_of)
    state_bytes = governance_state_bytes(state=state)
    json_bytes, markdown_bytes = render_artifacts(governance_state=state)
    if args.check:
        _check(GOVERNANCE_STATE, state_bytes)
        _check(OUTPUT_JSON, json_bytes)
        _check(OUTPUT_MARKDOWN, markdown_bytes)
        print(
            f"{GOVERNANCE_STATE}, {OUTPUT_JSON}, and {OUTPUT_MARKDOWN} are current"
        )
        return 0
    GOVERNANCE_STATE.parent.mkdir(parents=True, exist_ok=True)
    GOVERNANCE_STATE.write_bytes(state_bytes)
    OUTPUT_JSON.write_bytes(json_bytes)
    OUTPUT_MARKDOWN.write_bytes(markdown_bytes)
    print(f"Wrote {GOVERNANCE_STATE}")
    print(f"Wrote {OUTPUT_JSON}")
    print(f"Wrote {OUTPUT_MARKDOWN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

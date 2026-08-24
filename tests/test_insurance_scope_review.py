"""Focused tests for the hash-bound Insurance scope-review overlay."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat

import pandas as pd
import pytest

from realbooks_cost_model.pricing.insurance_scope_mapping import (
    MAPPING_COLUMNS,
    MAPPING_VERSION,
    mapping_csv_bytes,
)
from realbooks_cost_model.pricing.insurance_scope_review import (
    REVIEW_DECISION_COLUMNS,
    REVIEW_GOVERNANCE_COLUMNS,
    REVIEW_LEDGER_VERSION,
    REVIEW_MUTABLE_DECISION_COLUMNS,
    InsuranceScopeReviewError,
    apply_review_decisions,
    base_mapping_sha256,
    build_review_decision_template,
    build_review_queue,
    candidate_fingerprint_sha256,
    empty_review_decisions,
    review_decisions_csv_bytes,
    review_queue_csv_bytes,
    validate_effective_mapping,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_MAPPING_PATH = REPO_ROOT / "data/processed/insurance_costbook" / (
    "insurance_2026_q2_job_scope_mapping.v1.csv"
)
SCRIPT_PATH = REPO_ROOT / "scripts/build_insurance_scope_mapping.py"
SCRIPT_SPEC = importlib.util.spec_from_file_location(
    "insurance_scope_mapping_cli", SCRIPT_PATH
)
assert SCRIPT_SPEC is not None and SCRIPT_SPEC.loader is not None
SCRIPT_MODULE = importlib.util.module_from_spec(SCRIPT_SPEC)
SCRIPT_SPEC.loader.exec_module(SCRIPT_MODULE)


def _mapping_row(
    family: str,
    *,
    candidate_count: str = "1",
    bridge_kind: str = "direct_unit",
    unit_status: str = "exact",
    factor: str = "1",
    action_status: str = "compatible",
    status: str = "quarantined",
) -> dict[str, str]:
    row = {column: "" for column in MAPPING_COLUMNS}
    row.update(
        {
            "crosswalk_version": MAPPING_VERSION,
            "generator_version": "automation:insurance-job-scope-crosswalk.v1",
            "authorization_reference": "user_request:2026-08-19",
            "source_system": "insurance_2026_q2",
            "source_costbook_version": "insurance-2026-q2.v1",
            "source_category_key": f"ick_{family}",
            "duplicate_family_id": family,
            "source_item_family_id": family,
            "category_normalized": "laminate flooring",
            "description_normalized": "install laminate flooring",
            "controlled_unit": "square_foot",
            "work_action": "installation",
            "source_row_count": "1",
            "source_excel_row_first": "10",
            "source_excel_row_last": "10",
            "source_record_ids_sha256": hashlib.sha256(family.encode()).hexdigest(),
            "target_scope_namespace": "faster_freedom",
            "target_scope_catalog_version": "faster-freedom-scope-catalog.v2",
            "target_scope_id": "flooring__laminate",
            "target_canonical_scope_key": (
                "faster_freedom:faster-freedom-scope-catalog.v2:"
                "flooring__laminate"
            ),
            "target_category": "Flooring",
            "target_scope_name": "Laminate",
            "target_unit": "sqft",
            "target_normalized_unit": "square_foot",
            "target_operation": "installation",
            "target_work_action": "installation",
            "candidate_rule_id": "fallback:flooring",
            "candidate_rule_kind": "controlled_category_fallback",
            "candidate_scope_ids_json": '["flooring__laminate"]',
            "candidate_rank": "1",
            "candidate_count": candidate_count,
            "candidate_score": "0.5000",
            "bridge_kind": bridge_kind,
            "unit_bridge_status": unit_status,
            "unit_conversion_factor": factor,
            "action_bridge_status": action_status,
            "mapping_status": status,
            "mapping_confidence": "1.0000" if status == "approved" else "",
            "mapping_method": "controlled_category_fallback_candidate.v1",
            "manual_review_required": "false" if status == "approved" else "true",
            "is_new_source_category": "false",
            "is_new_source_variant": "false",
            "review_reason_codes_json": '["candidate_requires_review"]',
            "effective_from": "2026-08-19",
            "source_workbook_sha256": "a" * 64,
            "source_adapter_sha256": "b" * 64,
            "target_catalog_sha256": "c" * 64,
            "notes": "Automated candidate only; explicit review remains required.",
        }
    )
    return row


def _mapping(*rows: dict[str, str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=MAPPING_COLUMNS)


def _decision(
    mapping: pd.DataFrame,
    *,
    decision: str = "approve",
    decision_id: str = "insurance-review-0001",
) -> pd.DataFrame:
    queue_row = build_review_queue(mapping).iloc[0]
    row = {
        "ledger_version": REVIEW_LEDGER_VERSION,
        "base_crosswalk_version": queue_row["base_crosswalk_version"],
        "base_mapping_sha256": queue_row["base_mapping_sha256"],
        "source_workbook_sha256": queue_row["source_workbook_sha256"],
        "source_adapter_sha256": queue_row["source_adapter_sha256"],
        "target_catalog_sha256": queue_row["target_catalog_sha256"],
        "duplicate_family_id": queue_row["duplicate_family_id"],
        "source_category_key": queue_row["source_category_key"],
        "candidate_fingerprint_sha256": queue_row[
            "candidate_fingerprint_sha256"
        ],
        "target_scope_id": queue_row["target_scope_id"],
        "review_decision": decision,
        "review_decision_id": decision_id,
        "review_mapping_method": "human_semantic_identity_review.v1",
        "reviewed_by": "reviewer:raymond",
        "reviewed_at": "2026-08-19T10:30:00-04:00",
        "review_rationale": "Source and target describe the same installed unit scope.",
    }
    return pd.DataFrame([row], columns=REVIEW_DECISION_COLUMNS)


def test_review_queue_uses_only_governed_single_direct_exact_candidates() -> None:
    mapping = _mapping(
        _mapping_row("eligible"),
        _mapping_row("ambiguous", candidate_count="2"),
        _mapping_row(
            "assembly",
            bridge_kind="assembly_component",
            unit_status="assembly_required",
            factor="",
        ),
        _mapping_row("action", action_status="incompatible"),
        _mapping_row("already-approved", status="approved"),
    )

    queue = build_review_queue(mapping)

    assert list(queue["duplicate_family_id"]) == ["eligible"]
    assert queue.iloc[0]["candidate_count"] == "1"
    assert queue.iloc[0]["candidate_fingerprint_sha256"]
    assert queue.iloc[0]["review_decision"] == ""


def test_no_decisions_preserve_exact_base_mapping_bytes() -> None:
    mapping = _mapping(_mapping_row("eligible"))

    effective = apply_review_decisions(mapping, empty_review_decisions())

    assert mapping_csv_bytes(effective) == mapping_csv_bytes(mapping)
    validate_effective_mapping(mapping, effective, empty_review_decisions())


def test_valid_approval_changes_only_governance_and_is_deterministic() -> None:
    mapping = _mapping(_mapping_row("eligible"))
    decisions = _decision(mapping)

    first = apply_review_decisions(mapping, decisions)
    second = apply_review_decisions(mapping, decisions)
    row = first.iloc[0]

    assert mapping_csv_bytes(first) == mapping_csv_bytes(second)
    assert row["mapping_status"] == "approved"
    assert row["manual_review_required"] == "false"
    assert row["mapping_method"] == "human_semantic_identity_review.v1"
    assert row["authorization_reference"] == (
        "review_decision:insurance-review-0001"
    )
    assert json.loads(row["review_reason_codes_json"]) == ["human_review_approved"]
    immutable = [
        column for column in MAPPING_COLUMNS if column not in REVIEW_GOVERNANCE_COLUMNS
    ]
    assert mapping[immutable].equals(first[immutable])


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("base_mapping_sha256", "0" * 64, "stale base mapping hash"),
        ("source_workbook_sha256", "0" * 64, "stale source_workbook_sha256"),
        ("source_adapter_sha256", "0" * 64, "stale source_adapter_sha256"),
        ("target_catalog_sha256", "0" * 64, "stale target_catalog_sha256"),
        ("candidate_fingerprint_sha256", "0" * 64, "stale candidate_fingerprint"),
        ("target_scope_id", "exterior__soffits", "target override"),
    ],
)
def test_stale_hashes_fingerprint_and_target_override_fail_closed(
    field: str,
    value: str,
    error: str,
) -> None:
    mapping = _mapping(_mapping_row("eligible"))
    decisions = _decision(mapping)
    decisions.at[0, field] = value

    with pytest.raises(InsuranceScopeReviewError, match=error):
        apply_review_decisions(mapping, decisions)


@pytest.mark.parametrize(
    ("updates", "label"),
    [
        ({"candidate_count": "2"}, "ambiguous"),
        (
            {
                "bridge_kind": "assembly_component",
                "unit_bridge_status": "assembly_required",
                "unit_conversion_factor": "",
            },
            "assembly",
        ),
        ({"unit_bridge_status": "incompatible"}, "unit"),
        ({"action_bridge_status": "incompatible"}, "action"),
    ],
)
def test_ineligible_decisions_fail_closed(
    updates: dict[str, str],
    label: str,
) -> None:
    row = _mapping_row(label)
    row.update(updates)
    mapping = _mapping(row)
    mapping_hash = base_mapping_sha256(mapping)
    decision_row = {
        "ledger_version": REVIEW_LEDGER_VERSION,
        "base_crosswalk_version": MAPPING_VERSION,
        "base_mapping_sha256": mapping_hash,
        "source_workbook_sha256": row["source_workbook_sha256"],
        "source_adapter_sha256": row["source_adapter_sha256"],
        "target_catalog_sha256": row["target_catalog_sha256"],
        "duplicate_family_id": row["duplicate_family_id"],
        "source_category_key": row["source_category_key"],
        "candidate_fingerprint_sha256": candidate_fingerprint_sha256(
            row, mapping_sha256=mapping_hash
        ),
        "target_scope_id": row["target_scope_id"],
        "review_decision": "approve",
        "review_decision_id": f"review-{label}",
        "review_mapping_method": "human_semantic_identity_review.v1",
        "reviewed_by": "reviewer:raymond",
        "reviewed_at": "2026-08-19T10:30:00-04:00",
        "review_rationale": "Reviewed candidate.",
    }
    decisions = pd.DataFrame([decision_row], columns=REVIEW_DECISION_COLUMNS)

    with pytest.raises(InsuranceScopeReviewError, match="not approval eligible"):
        apply_review_decisions(mapping, decisions)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("reviewed_by", "automation:robot", "non-automation reviewer"),
        ("review_mapping_method", "", "partially filled"),
        ("reviewed_at", "2026-08-19T10:30:00", "timezone-aware"),
        ("review_rationale", "", "partially filled"),
        ("review_decision_id", "", "partially filled"),
    ],
)
def test_decisions_require_human_provenance(
    field: str,
    value: str,
    error: str,
) -> None:
    mapping = _mapping(_mapping_row("eligible"))
    decisions = _decision(mapping)
    decisions.at[0, field] = value

    with pytest.raises(InsuranceScopeReviewError, match=error):
        apply_review_decisions(mapping, decisions)


def test_duplicate_decision_id_and_unknown_family_fail_closed() -> None:
    mapping = _mapping(_mapping_row("a"), _mapping_row("b"))
    queue = build_review_queue(mapping)
    decisions = _decision(mapping)
    second = decisions.iloc[0].copy()
    queue_b = queue.loc[queue["duplicate_family_id"].eq("b")].iloc[0]
    for field in (
        "base_crosswalk_version",
        "base_mapping_sha256",
        "source_workbook_sha256",
        "source_adapter_sha256",
        "target_catalog_sha256",
        "duplicate_family_id",
        "source_category_key",
        "candidate_fingerprint_sha256",
        "target_scope_id",
    ):
        second[field] = queue_b[field]
    duplicate_id = pd.concat(
        [decisions, second.to_frame().T], ignore_index=True
    )[list(REVIEW_DECISION_COLUMNS)]

    with pytest.raises(InsuranceScopeReviewError, match="decision IDs must be unique"):
        apply_review_decisions(mapping, duplicate_id)

    unknown = _decision(mapping)
    unknown.at[0, "duplicate_family_id"] = "unknown"
    with pytest.raises(InsuranceScopeReviewError, match="unknown item family"):
        apply_review_decisions(mapping, unknown)


def test_effective_mapping_rejects_candidate_or_governance_tampering() -> None:
    mapping = _mapping(_mapping_row("eligible"))
    decisions = _decision(mapping)
    effective = apply_review_decisions(mapping, decisions)

    candidate_tamper = effective.copy()
    candidate_tamper.at[0, "target_scope_id"] = "exterior__soffits"
    with pytest.raises(InsuranceScopeReviewError, match="changed source, candidate"):
        validate_effective_mapping(mapping, candidate_tamper, decisions)

    governance_tamper = effective.copy()
    governance_tamper.at[0, "reviewed_by"] = "reviewer:someone-else"
    with pytest.raises(InsuranceScopeReviewError, match="authorized decision overlay"):
        validate_effective_mapping(mapping, governance_tamper, decisions)


def test_reject_is_terminal_and_defer_remains_queued() -> None:
    mapping = _mapping(_mapping_row("eligible"))

    rejected = apply_review_decisions(mapping, _decision(mapping, decision="reject"))
    deferred = apply_review_decisions(mapping, _decision(mapping, decision="defer"))

    assert rejected.iloc[0]["mapping_status"] == "quarantined"
    assert rejected.iloc[0]["manual_review_required"] == "false"
    assert "human_review_rejected" in json.loads(
        rejected.iloc[0]["review_reason_codes_json"]
    )
    assert deferred.iloc[0]["mapping_status"] == "quarantined"
    assert deferred.iloc[0]["manual_review_required"] == "true"
    assert "human_review_deferred" in json.loads(
        deferred.iloc[0]["review_reason_codes_json"]
    )


def test_queue_serialization_is_byte_deterministic() -> None:
    mapping = _mapping(_mapping_row("b"), _mapping_row("a"))
    first = build_review_queue(mapping)
    second = build_review_queue(mapping)

    assert list(first["duplicate_family_id"]) == ["a", "b"]
    assert review_queue_csv_bytes(first) == review_queue_csv_bytes(second)


def test_prefilled_ledger_template_binds_every_candidate_without_a_decision() -> None:
    mapping = _mapping(_mapping_row("b"), _mapping_row("a"))
    queue = build_review_queue(mapping)

    first = build_review_decision_template(queue)
    second = build_review_decision_template(queue)

    assert list(first["duplicate_family_id"]) == ["a", "b"]
    assert first["base_mapping_sha256"].eq(base_mapping_sha256(mapping)).all()
    assert first["candidate_fingerprint_sha256"].str.fullmatch(
        r"[0-9a-f]{64}"
    ).all()
    for column in (
        "review_decision",
        "review_decision_id",
        "review_mapping_method",
        "reviewed_by",
        "reviewed_at",
        "review_rationale",
    ):
        assert first[column].eq("").all()
    assert review_decisions_csv_bytes(first) == review_decisions_csv_bytes(second)
    assert mapping_csv_bytes(
        apply_review_decisions(mapping, empty_review_decisions())
    ) == mapping_csv_bytes(mapping)


def test_prefilled_template_applies_completed_rows_and_ignores_pristine_rows() -> None:
    mapping = _mapping(_mapping_row("b"), _mapping_row("a"))
    template = build_review_decision_template(build_review_queue(mapping))
    completed = _decision(mapping).iloc[0]
    for column in REVIEW_MUTABLE_DECISION_COLUMNS:
        template.at[0, column] = completed[column]

    effective = apply_review_decisions(mapping, template).set_index(
        "duplicate_family_id"
    )

    assert effective.loc["a", "mapping_status"] == "approved"
    assert effective.loc["b", "mapping_status"] == "quarantined"
    assert effective.loc["b", "reviewed_by"] == ""

    partial = build_review_decision_template(build_review_queue(mapping))
    partial.at[0, "review_decision"] = "approve"
    with pytest.raises(InsuranceScopeReviewError, match="partially filled"):
        apply_review_decisions(mapping, partial)


def test_whitespace_normalization_precedes_duplicate_checks() -> None:
    one = _mapping(_mapping_row("eligible"))
    duplicate_family = _decision(one)
    second = duplicate_family.iloc[0].copy()
    second["duplicate_family_id"] = " eligible "
    second["review_decision_id"] = "insurance-review-0002"
    duplicate_family = pd.concat(
        [duplicate_family, second.to_frame().T], ignore_index=True
    )[list(REVIEW_DECISION_COLUMNS)]
    with pytest.raises(InsuranceScopeReviewError, match="one decision per item family"):
        apply_review_decisions(one, duplicate_family)

    two = _mapping(_mapping_row("a"), _mapping_row("b"))
    queue = build_review_queue(two)
    duplicate_id = _decision(two)
    second = duplicate_id.iloc[0].copy()
    queue_b = queue.loc[queue["duplicate_family_id"].eq("b")].iloc[0]
    for field in (
        "base_crosswalk_version",
        "base_mapping_sha256",
        "source_workbook_sha256",
        "source_adapter_sha256",
        "target_catalog_sha256",
        "duplicate_family_id",
        "source_category_key",
        "candidate_fingerprint_sha256",
        "target_scope_id",
    ):
        second[field] = queue_b[field]
    second["review_decision_id"] = " insurance-review-0001 "
    duplicate_id = pd.concat(
        [duplicate_id, second.to_frame().T], ignore_index=True
    )[list(REVIEW_DECISION_COLUMNS)]
    with pytest.raises(InsuranceScopeReviewError, match="decision IDs must be unique"):
        apply_review_decisions(two, duplicate_id)


@pytest.mark.parametrize(
    "method",
    [
        "automation:semantic-review.v1",
        "Automation : semantic-review.v1",
        "name_only.v1",
        "human-name-only-review.v1",
        "Human Name Only Review v1",
    ],
)
def test_automation_and_name_only_review_methods_fail_closed(method: str) -> None:
    mapping = _mapping(_mapping_row("eligible"))
    decisions = _decision(mapping)
    decisions.at[0, "review_mapping_method"] = method

    with pytest.raises(
        InsuranceScopeReviewError, match="human review method|name-only"
    ):
        apply_review_decisions(mapping, decisions)


def test_review_outputs_are_constrained_to_private_or_processed_roots() -> None:
    private = REPO_ROOT / "data/private/insurance_costbook/queue.csv"
    processed = REPO_ROOT / "data/processed/insurance_costbook/queue.csv"

    assert SCRIPT_MODULE._review_output_path(  # noqa: SLF001
        private, label="queue"
    ) == private.resolve()
    assert SCRIPT_MODULE._review_output_path(  # noqa: SLF001
        processed, label="queue"
    ) == processed.resolve()
    with pytest.raises(ValueError, match="data/private or data/processed"):
        SCRIPT_MODULE._review_output_path(  # noqa: SLF001
            Path("/tmp/insurance-review.csv"), label="queue"
        )
    with pytest.raises(ValueError, match="data/private or data/processed"):
        SCRIPT_MODULE._review_output_path(  # noqa: SLF001
            REPO_ROOT / "reports/insurance-review.csv", label="queue"
        )


def test_legacy_v1_review_ledger_cli_path_is_retired_fail_closed(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "legacy-decisions.csv"
    ledger.write_text("review_decision\napprove\n", encoding="utf-8")

    with pytest.raises(ValueError, match="v1 review-ledger mutation path is retired"):
        SCRIPT_MODULE.main(["--review-ledger", str(ledger)])


def test_cli_protects_ledger_paths_and_existing_reviewer_work(
    tmp_path: Path,
) -> None:
    queue = tmp_path / "queue.csv"
    template = tmp_path / "template.csv"
    ledger = tmp_path / "ledger.csv"

    SCRIPT_MODULE._assert_distinct_review_paths(  # noqa: SLF001
        queue_path=queue,
        template_path=template,
        ledger_path=ledger,
    )
    with pytest.raises(ValueError, match="reviewer-edited copy"):
        SCRIPT_MODULE._assert_distinct_review_paths(  # noqa: SLF001
            queue_path=queue,
            template_path=template,
            ledger_path=template,
        )

    expected = b"ledger_version,review_decision\n"
    SCRIPT_MODULE._write_review_ledger_template(  # noqa: SLF001
        template, expected
    )
    assert template.read_bytes() == expected
    if os.name == "posix":
        assert stat.S_IMODE(template.stat().st_mode) == 0o600
        queue.write_bytes(b"private queue")
        queue.chmod(0o644)
        SCRIPT_MODULE._secure_review_artifact(queue)  # noqa: SLF001
        SCRIPT_MODULE._assert_secure_review_artifact(queue)  # noqa: SLF001
        assert stat.S_IMODE(queue.stat().st_mode) == 0o600
    SCRIPT_MODULE._write_review_ledger_template(  # noqa: SLF001
        template, expected
    )
    template.write_bytes(b"reviewer work")
    with pytest.raises(ValueError, match="non-template bytes"):
        SCRIPT_MODULE._write_review_ledger_template(  # noqa: SLF001
            template, expected
        )
    assert template.read_bytes() == b"reviewer work"


def test_pinned_local_snapshot_has_110_reviewable_families() -> None:
    if not LOCAL_MAPPING_PATH.exists():
        pytest.skip("local ignored Insurance mapping is unavailable")
    mapping = pd.read_csv(
        LOCAL_MAPPING_PATH,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
    )

    queue = build_review_queue(mapping)

    assert len(queue) == 110
    assert queue["source_row_count"].astype(int).sum() == 110
    assert queue["target_scope_id"].value_counts().to_dict() == {
        "exterior__roof_tear_off": 65,
        "flooring__laminate": 20,
        "exterior__vinyl_siding": 17,
        "miscellaneous__junk_removal_demo": 8,
    }

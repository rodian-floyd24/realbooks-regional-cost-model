"""Tests for governed Insurance scope-decision compilation."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
import pandas as pd

from realbooks_cost_model.pricing.insurance_scope_decision_compiler import (
    CANDIDATE_MAPPING_COLUMNS,
    DECISION_OUTPUT_COLUMNS,
    INPUT_HEADERS,
    OPTIONAL_INPUT_HEADERS,
    artifact_bytes,
    compile_reviewed_decisions,
    load_reviewed_decisions,
)
from realbooks_cost_model.pricing.insurance_scope_mapping import MAPPING_COLUMNS
from realbooks_cost_model.pricing.insurance_scope_review import (
    REVIEW_QUEUE_COLUMNS,
    REVIEW_QUEUE_VERSION,
)


BASE_HASH = "a" * 64
QUEUE_HASH = "b" * 64
DECISION_HASH = "c" * 64
SOURCE_HASH = "d" * 64
ADAPTER_HASH = "e" * 64
CATALOG_HASH = "f" * 64


def _base_row(family: str, *, approved: bool = False) -> dict[str, str]:
    row = {column: "" for column in MAPPING_COLUMNS}
    row.update(
        {
            "crosswalk_version": "insurance-job-scope-crosswalk.v1",
            "duplicate_family_id": family,
            "source_item_family_id": family,
            "mapping_status": "approved" if approved else "quarantined",
            "manual_review_required": "false" if approved else "true",
        }
    )
    return row


def _queue_row(
    family: str,
    *,
    target_scope_id: str = "flooring__laminate",
    target_scope_name: str = "Laminate",
    source_action: str = "installation",
    source_unit: str = "square_foot",
    target_operation: str = "installation",
    target_action: str = "new_installation",
    target_unit: str = "square_foot",
) -> dict[str, str]:
    row = {column: "" for column in REVIEW_QUEUE_COLUMNS}
    row.update(
        {
            "queue_version": REVIEW_QUEUE_VERSION,
            "base_crosswalk_version": "insurance-job-scope-crosswalk.v1",
            "base_mapping_sha256": BASE_HASH,
            "source_workbook_sha256": SOURCE_HASH,
            "source_adapter_sha256": ADAPTER_HASH,
            "target_catalog_sha256": CATALOG_HASH,
            "duplicate_family_id": family,
            "source_item_family_id": family,
            "source_category_key": f"ick_{family}",
            "candidate_fingerprint_sha256": family[-1] * 64,
            "category_normalized": f"category {family}",
            "description_normalized": f"description {family}",
            "controlled_unit": source_unit,
            "work_action": source_action,
            "target_scope_id": target_scope_id,
            "target_scope_name": target_scope_name,
            "target_operation": target_operation,
            "target_work_action": target_action,
            "target_normalized_unit": target_unit,
        }
    )
    return row


def _catalog() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "scope_id": "flooring__laminate",
                "scope_name": "Laminate",
                "operation": "installation",
                "work_action": "new_installation",
                "unit": "sqft",
                "material_class": "laminate",
            },
            {
                "scope_id": "miscellaneous__junk_removal_demo",
                "scope_name": "Junk Removal/Demo",
                "operation": "demolition",
                "work_action": "not_applicable",
                "unit": "cubic_yard",
                "material_class": "unspecified",
            },
            {
                "scope_id": "exterior__soffits",
                "scope_name": "Soffits",
                "operation": "installation",
                "work_action": "new_installation",
                "unit": "sqft",
                "material_class": "soffit",
            },
        ]
    )


def _decision_row(
    queue_row: dict[str, str],
    *,
    review_row: int,
    disposition: str,
) -> dict[str, object]:
    target_material = (
        "unspecified"
        if queue_row["target_scope_id"] == "miscellaneous__junk_removal_demo"
        else "laminate"
    )
    executable = {
        "approve_exact_mapping": "approve",
        "approve_component_relationship": "defer",
        "assembly_required": "defer",
        "reject_mapping": "reject",
        "defer": "defer",
        "needs_source_clarification": "defer",
    }[disposition]
    exact = disposition == "approve_exact_mapping"
    component = disposition == "approve_component_relationship"
    assembly = disposition == "assembly_required"
    pending = not exact
    values: dict[str, object] = {
        "Review Row": review_row,
        "Family ID": queue_row["duplicate_family_id"],
        "Native Insurance Category": "Native category",
        "Native Insurance Description": "Native description",
        "Normalized Category": queue_row["category_normalized"],
        "Normalized Description": queue_row["description_normalized"],
        "Source Action": queue_row["work_action"],
        "Source Unit": queue_row["controlled_unit"],
        "Material $/unit": 10.0 if exact else "",
        "Labor $/unit": 5.0,
        "Equipment $/unit": "",
        "Lump-sum $/unit": 15.0 if exact else 5.0,
        "Source Cost Coverage": "material + labor" if exact else "labor",
        "Financial Grain": (
            "complete all-in scope unit cost" if exact else "labor-only unit cost"
        ),
        "Target Scope ID": queue_row["target_scope_id"],
        "Target Scope": queue_row["target_scope_name"],
        "Target Operation": queue_row["target_operation"],
        "Target Action": queue_row["target_work_action"],
        "Target Unit": queue_row["target_normalized_unit"],
        "Target Material": target_material,
        "Unit Compatible": "yes",
        "Action Compatible": "yes",
        "Material/System Compatible": (
            "yes — same system"
            if exact
            else ("partial — valid component" if component or assembly else "no")
        ),
        "Complete Job vs Component": (
            "complete scope"
            if exact
            else ("labor component" if component or assembly else "different system")
        ),
        "Additional Requirements": "Document all omitted scope requirements.",
        "Substantive Disposition": disposition,
        "Executable Ledger Recommendation": executable,
        "Confidence": "high",
        "Supporting Explanation": "A substantive construction-scope explanation.",
        "Review Status": (
            "analysis_complete_pending_governed_human_signoff"
            if pending
            else "human_review_complete"
        ),
        "Human Sign-off Required": pending,
        "Base Mapping SHA-256": BASE_HASH,
        "Candidate Fingerprint SHA-256": queue_row[
            "candidate_fingerprint_sha256"
        ],
        "Source Workbook SHA-256": SOURCE_HASH,
        "Source Adapter SHA-256": ADAPTER_HASH,
        "Target Catalog SHA-256": CATALOG_HASH,
        "Decision ID": "" if pending else f"decision-{review_row}",
        "Review Method": "" if pending else "human_semantic_scope_review.v1",
        "Reviewed By": "" if pending else "reviewer:test",
        "Reviewed At": "" if pending else "2026-08-19T12:00:00-04:00",
        "Unit Conversion Factor": "",
    }
    return values


def _fixtures(tmp_path: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    queue_rows = [
        _queue_row("family1"),
        _queue_row("family2"),
        _queue_row(
            "family3",
            target_scope_id="miscellaneous__junk_removal_demo",
            target_scope_name="Junk Removal/Demo",
            source_action="removal_or_demolition",
            source_unit="cubic_yard",
            target_operation="demolition",
            target_action="not_applicable",
            target_unit="cubic_yard",
        ),
        _queue_row("family4"),
        _queue_row("family5"),
    ]
    queue = pd.DataFrame(queue_rows, columns=REVIEW_QUEUE_COLUMNS)
    base = pd.DataFrame(
        [
            _base_row("existing", approved=True),
            *[_base_row(f"family{index}") for index in range(1, 6)],
        ],
        columns=MAPPING_COLUMNS,
    )
    decision_rows = [
        _decision_row(queue_rows[0], review_row=1, disposition="approve_exact_mapping"),
        _decision_row(
            queue_rows[1],
            review_row=2,
            disposition="approve_component_relationship",
        ),
        _decision_row(queue_rows[2], review_row=3, disposition="assembly_required"),
        _decision_row(queue_rows[3], review_row=4, disposition="reject_mapping"),
        _decision_row(
            queue_rows[4],
            review_row=5,
            disposition="needs_source_clarification",
        ),
    ]
    csv_path = tmp_path / "decisions.csv"
    pd.DataFrame(
        decision_rows, columns=INPUT_HEADERS + OPTIONAL_INPUT_HEADERS
    ).to_csv(csv_path, index=False, lineterminator="\n")
    reviewed = load_reviewed_decisions(csv_path)
    return reviewed, queue, base, _catalog()


def _compile(tmp_path: Path):
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    return compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )


def test_valid_decisions_compile_into_lossless_non_overwriting_partitions(
    tmp_path: Path,
) -> None:
    artifacts = _compile(tmp_path)

    assert artifacts.approved_exact.empty
    assert len(artifacts.approved_components) == 1
    assert len(artifacts.assemblies) == 1
    assert len(artifacts.rejected) == 1
    assert len(artifacts.deferred) == 1
    assert len(artifacts.invalid) == 1
    assert tuple(artifacts.candidate_mapping.columns) == CANDIDATE_MAPPING_COLUMNS
    assert artifacts.summary["accepted"] is False
    assert artifacts.summary["counts"] == {
        "rows_in_decision_file": 5,
        "rows_reviewed": 4,
        "exact_mappings_approved": 0,
        "component_relationships_approved": 1,
        "assemblies_required": 1,
        "rejected": 1,
        "deferred": 1,
        "invalid": 1,
        "previously_approved_mappings_retained": 1,
        "candidate_mapping_rows": 6,
        "reviewed_family_count": 5,
        "queue_rows": 5,
        "queue_rows_without_decision": 0,
        "decision_families_not_in_queue": 0,
        "unexplained_decision_loss": 0,
        "human_signoff_still_required": 4,
    }
    invalid = artifacts.invalid.iloc[0]
    assert invalid["duplicate_family_id"] == "family1"
    assert "legacy_v1_exact_approval_requires_append_only_v2_decision" in json.loads(
        invalid["compiler_reason_codes_json"]
    )

    component = artifacts.approved_components.iloc[0]
    assert component["compiled_mapping_status"] == "quarantined_component"
    assert component["cross_source_pooling_eligible"] == "false"
    assembly = artifacts.assemblies.iloc[0]
    assert assembly["compiled_mapping_status"] == "quarantined_assembly"
    assert assembly["unit_conversion_factor"] == ""
    candidate = artifacts.candidate_mapping.set_index("duplicate_family_id")
    assert candidate.loc["existing", "compiled_mapping_status"] == "approved"
    assert candidate.loc["existing", "governance_status"] == (
        "retained_existing_approval"
    )


def test_compilation_is_byte_deterministic(tmp_path: Path) -> None:
    first = artifact_bytes(_compile(tmp_path))
    second = artifact_bytes(_compile(tmp_path))

    assert first == second
    assert json.loads(first["summary.v1.json"])["counts"][
        "unexplained_decision_loss"
    ] == 0


def test_duplicate_and_conflicting_family_decisions_are_invalid(
    tmp_path: Path,
) -> None:
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    duplicate = reviewed.iloc[[1]].copy()
    duplicate.at[duplicate.index[0], "review_row"] = "6"
    duplicate.at[duplicate.index[0], "substantive_disposition"] = "reject_mapping"
    duplicate.at[duplicate.index[0], "executable_ledger_recommendation"] = "reject"
    reviewed = pd.concat([reviewed, duplicate], ignore_index=True)

    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )

    assert len(artifacts.invalid) == 3
    reasons = " ".join(artifacts.invalid["compiler_reason_codes_json"])
    assert "conflicting_duplicate_decisions" in reasons
    assert artifacts.summary["accepted"] is False
    assert artifacts.summary["counts"]["unexplained_decision_loss"] == 0


def test_stale_hash_family_scope_action_and_unit_fail_closed(tmp_path: Path) -> None:
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    reviewed.at[0, "base_mapping_sha256"] = "0" * 64
    reviewed.at[1, "duplicate_family_id"] = "unknown-family"
    reviewed.at[2, "target_scope_id"] = "unknown__scope"
    reviewed.at[3, "source_action"] = "paint_everything"
    reviewed.at[4, "source_unit"] = "mystery_unit"

    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )

    assert len(artifacts.invalid) == 5
    reasons = " ".join(artifacts.invalid["compiler_reason_codes_json"])
    assert "stale_or_changed_base_mapping_sha256" in reasons
    assert "unknown_queue_family" in reasons
    assert "unknown_target_scope" in reasons
    assert "uncontrolled_source_action" in reasons
    assert "uncontrolled_source_unit" in reasons


def test_incomplete_exact_grain_and_assembly_conversion_are_invalid(
    tmp_path: Path,
) -> None:
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    reviewed.at[0, "financial_grain"] = "labor-only unit cost"
    reviewed.at[0, "source_cost_coverage"] = "labor"
    reviewed.at[2, "requested_unit_conversion_factor"] = "10"

    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )

    assert len(artifacts.invalid) == 2
    reasons = " ".join(artifacts.invalid["compiler_reason_codes_json"])
    assert "exact_mapping_financial_grain_incomplete" in reasons
    assert "exact_mapping_missing_material_or_labor_coverage" in reasons
    assert "assembly_has_unsupported_unit_conversion" in reasons


def test_missing_queue_decision_is_reported_as_unexplained_loss(
    tmp_path: Path,
) -> None:
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    reviewed = reviewed.iloc[:-1].reset_index(drop=True)

    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )

    assert artifacts.summary["accepted"] is False
    assert artifacts.summary["counts"]["queue_rows_without_decision"] == 1
    assert artifacts.summary["counts"]["unexplained_decision_loss"] == 1


def test_signed_review_timestamp_must_be_timezone_aware(tmp_path: Path) -> None:
    reviewed, queue, base, catalog = _fixtures(tmp_path)
    reviewed.at[0, "reviewed_at"] = "2026-08-19T12:00:00"

    artifacts = compile_reviewed_decisions(
        reviewed,
        queue,
        base,
        catalog,
        decision_file_sha256=DECISION_HASH,
        queue_file_sha256=QUEUE_HASH,
        base_mapping_sha256=BASE_HASH,
    )

    assert len(artifacts.invalid) == 1
    assert "reviewed_at_must_be_timezone_aware" in artifacts.invalid.iloc[0][
        "compiler_reason_codes_json"
    ]


def test_xlsx_loader_finds_governed_review_sheet_and_header(tmp_path: Path) -> None:
    queue_row = _queue_row("family1")
    decision = _decision_row(
        queue_row, review_row=1, disposition="approve_exact_mapping"
    )
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Review Decisions"
    worksheet.append(["Title"])
    worksheet.append(["Instructions"])
    worksheet.append(list(INPUT_HEADERS + OPTIONAL_INPUT_HEADERS))
    worksheet.append(
        [decision.get(column, "") for column in INPUT_HEADERS + OPTIONAL_INPUT_HEADERS]
    )
    path = tmp_path / "review.xlsx"
    workbook.save(path)

    loaded = load_reviewed_decisions(path)

    assert len(loaded) == 1
    assert loaded.iloc[0]["duplicate_family_id"] == "family1"
    assert loaded.iloc[0]["substantive_disposition"] == "approve_exact_mapping"
    assert loaded.iloc[0]["human_signoff_required"] == "false"
    assert tuple(loaded.columns) == tuple(
        {
            "Review Row": "review_row",
            "Family ID": "duplicate_family_id",
            **{
                header: field
                for header, field in zip(
                    INPUT_HEADERS[2:] + OPTIONAL_INPUT_HEADERS,
                    loaded.columns[2:],
                    strict=True,
                )
            },
        }.values()
    )


def test_empty_exact_output_partition_retains_machine_readable_headers(
    tmp_path: Path,
) -> None:
    payloads = artifact_bytes(_compile(tmp_path))

    header = payloads["approved_exact_mappings.v1.csv"].decode().strip()
    assert header == ",".join(DECISION_OUTPUT_COLUMNS)

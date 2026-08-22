"""Focused contract tests for the governed Insurance job-scope bridge."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.pricing.insurance_scope_mapping import (
    EXPECTED_SCOPE_IDS,
    GENERATOR_VERSION,
    InsuranceScopeMappingError,
    SOURCE_ADAPTER_SHA256,
    SOURCE_WORKBOOK_SHA256,
    build_insurance_scope_mapping,
    detect_unseen_mapping_keys,
    load_scope_catalog,
    mapping_csv_bytes,
    render_mapping_artifacts,
    validate_mapping_frame,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPO_ROOT / "data" / "reference" / "faster_freedom_scope_catalog.csv"


def _source_row(
    *,
    record_id: str,
    excel_row: int,
    family_id: str,
    category: str,
    description: str,
    controlled_unit: str,
    work_action: str,
    controlled_category: str,
    raw_category: str | None = None,
) -> dict[str, str]:
    """Return the minimum governed source surface used by the bridge."""

    return {
        "source_record_id": record_id,
        "source_excel_row": str(excel_row),
        "source_artifact_sha256": SOURCE_WORKBOOK_SHA256,
        "costbook_version": "insurance-2026-q2.v1",
        "raw_category": raw_category or category,
        "category_normalized": category,
        "raw_description": description,
        "description_normalized": description,
        "raw_unit": "SF" if controlled_unit == "square_foot" else "EA",
        "controlled_unit": controlled_unit,
        "work_action": work_action,
        "finish_tier": "standard",
        "material_class": "unspecified",
        "crew_code": "1A",
        "controlled_category": controlled_category,
        "duplicate_family_id": family_id,
        "duplicate_status": "unique",
        "identity_conflict_group_id": "",
        "taxonomy_mapping_status": "mapped",
        "unit_crosswalk_status": "mapped",
        "row_disposition": "usable",
        "reason_codes": "",
    }


@pytest.fixture()
def catalog() -> tuple[pd.DataFrame, str]:
    return load_scope_catalog(CATALOG_PATH)


@pytest.fixture()
def source() -> pd.DataFrame:
    rows = [
        _source_row(
            record_id="insurance:1",
            excel_row=10,
            family_id="icf_lvp",
            category="luxury vinyl plank flooring",
            description="install luxury vinyl plank flooring",
            controlled_unit="square_foot",
            work_action="installation",
            controlled_category="flooring",
            raw_category="Luxury vinyl plank",
        ),
        _source_row(
            record_id="insurance:2",
            excel_row=11,
            family_id="icf_lvp",
            category="luxury vinyl plank flooring",
            description="install luxury vinyl plank flooring",
            controlled_unit="square_foot",
            work_action="installation",
            controlled_category="flooring",
            raw_category="LVP flooring",
        ),
        _source_row(
            record_id="insurance:3",
            excel_row=12,
            family_id="icf_furnace",
            category="furnace",
            description="replace furnace",
            controlled_unit="each",
            work_action="replacement",
            controlled_category="hvac",
        ),
        _source_row(
            record_id="insurance:4",
            excel_row=13,
            family_id="icf_unknown",
            category="administrative allowance",
            description="unclassified allowance",
            controlled_unit="cubic_yard",
            work_action="removal_or_demolition",
            controlled_category="other_review",
        ),
    ]
    return pd.DataFrame(rows)


def _build(
    source: pd.DataFrame,
    catalog: tuple[pd.DataFrame, str],
) -> pd.DataFrame:
    catalog_frame, catalog_hash = catalog
    return build_insurance_scope_mapping(
        source,
        catalog_frame,
        source_adapter_sha256=SOURCE_ADAPTER_SHA256,
        target_catalog_sha256=catalog_hash,
    )


def test_mapping_reconciles_families_and_enforces_approval_gate(
    source: pd.DataFrame,
    catalog: tuple[pd.DataFrame, str],
) -> None:
    built = _build(source, catalog)
    assert built["duplicate_family_id"].equals(built["source_item_family_id"])
    mapping = built.set_index("duplicate_family_id")

    assert len(mapping) == 3
    assert mapping["source_row_count"].astype(int).sum() == 4
    assert mapping.loc["icf_lvp", "source_row_count"] == "2"
    assert mapping.loc["icf_lvp", "target_scope_id"] == (
        "flooring__luxury_vinyl_plank"
    )
    assert mapping.loc["icf_lvp", "mapping_status"] == "approved"
    assert mapping.loc["icf_lvp", "reviewed_by"] == GENERATOR_VERSION

    assert mapping.loc["icf_furnace", "target_scope_id"] == "mechanical__furnace"
    assert mapping.loc["icf_furnace", "mapping_status"] == "quarantined"
    assert mapping.loc["icf_furnace", "unit_bridge_status"] == "assembly_required"
    assert mapping.loc["icf_unknown", "mapping_status"] == "quarantined"
    assert mapping.loc["icf_unknown", "candidate_rule_kind"] == (
        "controlled_category_fallback"
    )
    assert not mapping["mapping_status"].eq("unmatched").any()


def test_generic_demolition_candidate_cannot_be_approved(
    catalog: tuple[pd.DataFrame, str],
) -> None:
    demolition = pd.DataFrame(
        [
            _source_row(
                record_id="insurance:demo",
                excel_row=20,
                family_id="icf_generic_demolition",
                category="demolition",
                description="remove foundation per cubic yard",
                controlled_unit="cubic_yard",
                work_action="removal_or_demolition",
                controlled_category="demolition_disposal",
            )
        ]
    )

    row = _build(demolition, catalog).iloc[0]

    assert row["target_scope_id"] == "miscellaneous__junk_removal_demo"
    assert row["candidate_rule_kind"] == "explicit_semantic"
    assert row["unit_bridge_status"] == "exact"
    assert row["action_bridge_status"] == "compatible"
    assert row["mapping_status"] == "quarantined"


def test_exact_56_scope_identity_preserves_canonical_typo(
    catalog: tuple[pd.DataFrame, str],
) -> None:
    catalog_frame, _ = catalog

    assert len(EXPECTED_SCOPE_IDS) == 56
    assert set(catalog_frame["scope_id"]) == EXPECTED_SCOPE_IDS
    assert "exterior__ashphalt_drivway" in EXPECTED_SCOPE_IDS
    assert "exterior__asphalt_driveway" not in EXPECTED_SCOPE_IDS


def test_validator_rejects_a_quarantined_job_scope_forged_as_approved(
    source: pd.DataFrame,
    catalog: tuple[pd.DataFrame, str],
) -> None:
    catalog_frame, catalog_hash = catalog
    mapping = _build(source, catalog)
    furnace = mapping["duplicate_family_id"].eq("icf_furnace")
    mapping.loc[furnace, "mapping_status"] = "approved"
    mapping.loc[furnace, "manual_review_required"] = "false"

    with pytest.raises(InsuranceScopeMappingError, match="approval gate"):
        validate_mapping_frame(
            mapping,
            source=source,
            catalog=catalog_frame,
            source_adapter_sha256=SOURCE_ADAPTER_SHA256,
            target_catalog_sha256=catalog_hash,
        )


def test_unseen_future_keys_fail_closed_as_new_category_or_variant(
    source: pd.DataFrame,
    catalog: tuple[pd.DataFrame, str],
) -> None:
    mapping = _build(source, catalog)
    future = pd.DataFrame(
        [
            {
                "duplicate_family_id": "icf_lvp_future",
                "category_normalized": "luxury vinyl plank flooring",
            },
            {
                "duplicate_family_id": "icf_new_category",
                "category_normalized": "robotic masonry",
            },
            {
                "duplicate_family_id": "icf_lvp",
                "category_normalized": "changed family identity",
            },
        ]
    )

    review = detect_unseen_mapping_keys(future, mapping).set_index(
        "duplicate_family_id"
    )

    assert set(review["mapping_status"]) == {"quarantined"}
    assert set(review["manual_review_required"]) == {"true"}
    assert review.loc["icf_lvp_future", "is_new_source_variant"] == "true"
    assert review.loc["icf_lvp_future", "is_new_source_category"] == "false"
    assert review.loc["icf_new_category", "is_new_source_category"] == "true"
    assert review.loc["icf_new_category", "is_new_source_variant"] == "false"
    assert "unseen_mapping_key_fail_closed" in json.loads(
        review.loc["icf_new_category", "review_reason_codes_json"]
    )
    assert "existing_source_family_category_conflict" in json.loads(
        review.loc["icf_lvp", "review_reason_codes_json"]
    )


def test_artifact_rendering_is_byte_deterministic_and_summarizes_all_scopes(
    source: pd.DataFrame,
    catalog: tuple[pd.DataFrame, str],
) -> None:
    catalog_frame, catalog_hash = catalog
    first = render_mapping_artifacts(
        source,
        catalog_frame,
        source_adapter_sha256=SOURCE_ADAPTER_SHA256,
        target_catalog_sha256=catalog_hash,
    )
    second = render_mapping_artifacts(
        source,
        catalog_frame,
        source_adapter_sha256=SOURCE_ADAPTER_SHA256,
        target_catalog_sha256=catalog_hash,
    )
    mapping, csv_bytes, summary, summary_bytes = first

    assert csv_bytes == second[1]
    assert summary_bytes == second[3]
    assert mapping_csv_bytes(mapping) == csv_bytes
    assert hashlib.sha256(csv_bytes).hexdigest() == summary["mapping"]["sha256"]
    assert summary["mapping"]["family_counts"] == {
        "approved": 1,
        "quarantined": 2,
        "unmatched": 0,
    }
    assert summary["mapping"]["source_row_counts"] == {
        "approved": 2,
        "quarantined": 2,
        "unmatched": 0,
    }
    assert len(summary["scope_coverage"]) == 56
    assert summary["mapping"]["source_rows_covered_exactly_once"] is True

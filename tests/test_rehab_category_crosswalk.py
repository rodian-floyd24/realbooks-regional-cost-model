"""Tests for the Cost To Renovate rehab-category crosswalk builder."""

import importlib.util
from pathlib import Path
import sys

from realbooks_cost_model.taxonomy.rehab_taxonomy import (
    CATEGORY_TO_SYSTEM_GROUP,
    SYSTEM_GROUPS,
    is_allowed_category,
)


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build_rehab_category_crosswalk.py"
SPEC = importlib.util.spec_from_file_location("build_rehab_category_crosswalk", SCRIPT_PATH)
assert SPEC is not None
assert SPEC.loader is not None
build_rehab_category_crosswalk = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = build_rehab_category_crosswalk
SPEC.loader.exec_module(build_rehab_category_crosswalk)

build_crosswalk_rows = build_rehab_category_crosswalk.build_crosswalk_rows


def _source_row(project_name: str, category: str, slug: str = "sample-project") -> dict[str, str]:
    return {
        "source_name": "Cost To Renovate",
        "project_category": category,
        "project_name": project_name,
        "observed_or_benchmark": "benchmark",
        "cost_role": "benchmark",
        "geography_precision": "national",
        "eligible_for_training_truth": "false",
        "eligible_for_geo_validation": "false",
        "raw_payload": f'{{"project_slug": "{slug}"}}',
    }


def test_crosswalk_rows_have_valid_taxonomy_fields():
    rows = build_crosswalk_rows(
        [
            _source_row("Roof Replacement (Asphalt Shingles)", "Exterior", "roof-replacement"),
            _source_row("Hardwood Floor Installation", "Flooring", "hardwood-floor-installation"),
        ]
    )

    assert len(rows) == 2
    for row in rows:
        assert row["source_name"] == "Cost To Renovate"
        assert row["system_group"] in SYSTEM_GROUPS
        assert row["controlled_category"] in CATEGORY_TO_SYSTEM_GROUP
        assert is_allowed_category(row["controlled_category"])
        assert row["item_label"] == row["source_project_name"]
        assert row["model_target_level"] != "item_label"
        assert "benchmark taxonomy only" in row["notes"]
        assert "geography_precision=national" in row["notes"]
        assert "eligible_for_geo_validation=false" in row["notes"]


def test_crosswalk_preserves_benchmark_evidence_and_blocks_geo_validation_claims():
    row = build_crosswalk_rows([_source_row("Interior Painting", "Painting & Walls")])[0]

    assert row["mapping_confidence"] == "high"
    assert row["manual_review_required"] == "false"
    assert "not transaction truth" in row["notes"]
    assert "Do not use for geographic validation" in row["notes"]


def test_crosswalk_unknowns_go_to_manual_review_not_new_categories():
    row = build_crosswalk_rows([_source_row("Mystery Custom Thing", "Unknown")])[0]

    assert row["controlled_category"] == "other_review"
    assert row["mapping_confidence"] == "manual_review"
    assert row["manual_review_required"] == "true"
    assert row["mapping_method"] == "fallback"


def test_crosswalk_ambiguous_multitrade_project_requires_manual_review():
    row = build_crosswalk_rows([_source_row("ADU / In-Law Suite Construction", "Outdoor Living")])[0]

    assert row["manual_review_required"] == "true"
    assert row["mapping_confidence"] == "manual_review"
    assert row["controlled_category"] != "adu_in_law_suite_construction"

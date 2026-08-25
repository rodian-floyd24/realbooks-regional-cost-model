"""Tests for validated, configuration-driven calculator presentation."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

from realbooks_cost_model.pricing.presentation_taxonomy import (
    DEFAULT_PRESENTATION_TAXONOMY_PATH,
    HomeownerProject,
    PRESENTATION_TAXONOMY_SCHEMA_VERSION,
    PRESENTATION_TAXONOMY_VERSION,
    PresentationTaxonomyError,
    load_presentation_taxonomy,
    presentation_taxonomy_sha256,
)


REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app/unified_pricing_calculator.py"
SPEC = importlib.util.spec_from_file_location("taxonomy_test_calculator", APP)
assert SPEC is not None and SPEC.loader is not None
CALCULATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CALCULATOR
SPEC.loader.exec_module(CALCULATOR)


def _payload() -> dict[str, object]:
    return json.loads(DEFAULT_PRESENTATION_TAXONOMY_PATH.read_text(encoding="utf-8"))


def _write(tmp_path: Path, payload: dict[str, object]) -> Path:
    path = tmp_path / "taxonomy.json"
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    return path


def test_default_taxonomy_is_versioned_display_only_and_matches_calculator() -> None:
    taxonomy = load_presentation_taxonomy()

    assert taxonomy.schema_version == PRESENTATION_TAXONOMY_SCHEMA_VERSION
    assert taxonomy.config_version == PRESENTATION_TAXONOMY_VERSION
    assert taxonomy.role == "display_only_no_pricing_semantics"
    assert taxonomy.pricing_semantics_mutable is False
    assert taxonomy.category_labels_in_order == CALCULATOR.CATEGORY_ORDER
    assert dict(taxonomy.head_display_labels) == CALCULATOR.HEAD_DISPLAY_LABELS
    assert taxonomy.category_label_for_scope("mechanical__heat_pump") == "HVAC"
    assert taxonomy.category_label_for_scope("roofing") == "Roofing"
    assert len(presentation_taxonomy_sha256()) == 64


def test_homeowner_projects_and_known_conflicts_are_configuration_driven() -> None:
    taxonomy = load_presentation_taxonomy()

    assert len(taxonomy.homeowner_projects) == 16
    assert taxonomy.homeowner_projects == CALCULATOR.HOMEOWNER_PROJECTS
    assert taxonomy.known_overlap_policy.catalog_complete is False
    assert taxonomy.known_overlap_policy.coverage == (
        "duplicates_and_enumerated_pairs_only"
    )
    assert len(taxonomy.known_scope_conflicts) == 19
    assert taxonomy.known_scope_conflicts == (
        CALCULATOR._HOMEOWNER_SCOPE_CONFLICT_PAIRS
    )


def test_homeowner_project_changes_do_not_require_calculator_source_edits(
    tmp_path: Path,
) -> None:
    payload = _payload()
    projects = payload["homeowner_projects"]
    assert isinstance(projects, list)
    projects.append(
        {
            "project_id": "small_accessibility_update",
            "label": "Small accessibility update",
            "description": "Select a configured governed scope for this update.",
            "scope_ids": ["bathroom__flooring"],
        }
    )

    taxonomy = load_presentation_taxonomy(_write(tmp_path, payload))

    assert taxonomy.homeowner_projects[-1].project_id == (
        "small_accessibility_update"
    )


def test_homeowner_project_accepts_stable_namespaced_public_scope_ids() -> None:
    project = HomeownerProject(
        project_id="available_fixture_work",
        label="Available project work",
        description="A public deployment fixture with an opaque stable scope.",
        scope_ids=("public_scope:ac36e36b22f37ccb92f4543800d1d8e",),
    )

    assert project.scope_ids == (
        "public_scope:ac36e36b22f37ccb92f4543800d1d8e",
    )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda payload: payload["homeowner_projects"].append(
            deepcopy(payload["homeowner_projects"][0])
        ),
        lambda payload: payload["known_scope_conflict_pairs"].append(
            ["missing__scope", "kitchen__full_replacement"]
        ),
        lambda payload: payload["known_overlap_policy"].update(
            {"catalog_complete": True}
        ),
    ],
)
def test_invalid_homeowner_configuration_fails_closed(
    tmp_path: Path, mutation
) -> None:
    payload = deepcopy(_payload())
    mutation(payload)

    with pytest.raises(PresentationTaxonomyError):
        load_presentation_taxonomy(_write(tmp_path, payload))


def test_new_category_and_safe_metadata_appear_without_calculator_source_edit(
    tmp_path: Path,
) -> None:
    payload = _payload()
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories.append(
        {
            "category_id": "masonry",
            "label": "Masonry",
            "order": 35,
            "parent_id": None,
        }
    )
    scope_rules = payload["scope_rules"]
    assert isinstance(scope_rules, list)
    scope_rules.append(
        {
            "rule_id": "exact_masonry",
            "match_kind": "exact",
            "match_value": "masonry",
            "category_id": "masonry",
        }
    )
    metadata = payload["safe_metadata_fields"]
    assert isinstance(metadata, list)
    metadata.append(
        {
            "field_id": "crew_trade",
            "label": "Trade",
            "order": 30,
            "public": True,
        }
    )
    variant = payload["variant_presentation"]
    assert isinstance(variant, dict)
    variant["maximum_items"] = 5
    variant_fields = variant["fields"]
    assert isinstance(variant_fields, list)
    variant_fields.append(
        {
            "field_id": "crew_trade",
            "label": "Trade",
            "order": 50,
            "include_field_label": True,
            "compare_to_work_subject": False,
            "suppressed_values": ["none", "unknown", "unspecified"],
        }
    )
    taxonomy = load_presentation_taxonomy(_write(tmp_path, payload))
    choices = pd.DataFrame(
        [
            {
                "scope_id": "masonry",
                "category_normalized": "Brick wall",
                "description_normalized": "",
                "work_action": "installation",
                "material_class": "brick",
                "finish_tier": "standard",
                "crew_trade": "masonry_specialist",
                "normalized_unit": "square_foot",
                "source_role": "authoritative_costbook_training_truth",
                "controlled_scope_key": "controlled:stable-masonry-scope",
            }
        ]
    )
    original = choices.copy(deep=True)

    presented = CALCULATOR.build_presentation_choices(choices, taxonomy=taxonomy)

    assert presented.loc[0, "presentation_category"] == "Masonry"
    assert "Trade: masonry specialist" in presented.loc[0, "variant_label"]
    assert presented.loc[0, "scope_id"] == "masonry"
    assert presented.loc[0, "controlled_scope_key"] == (
        "controlled:stable-masonry-scope"
    )
    pd.testing.assert_frame_equal(choices, original)


def test_unknown_scope_is_display_fallback_only_not_a_controlled_mapping() -> None:
    taxonomy = load_presentation_taxonomy()
    assert taxonomy.category_label_for_scope("known-looking-but-unseen") == "Other"
    assert "known-looking-but-unseen" not in {
        rule.match_value for rule in taxonomy.scope_rules
    }


def _duplicate_category_id(payload: dict[str, object]) -> None:
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories[1]["category_id"] = categories[0]["category_id"]


def _duplicate_category_order(payload: dict[str, object]) -> None:
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories[1]["order"] = categories[0]["order"]


def _missing_parent(payload: dict[str, object]) -> None:
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories[0]["parent_id"] = "missing"


def _cycle(payload: dict[str, object]) -> None:
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories[0]["parent_id"] = categories[1]["category_id"]
    categories[1]["parent_id"] = categories[0]["category_id"]


def _unsafe_label(payload: dict[str, object]) -> None:
    categories = payload["categories"]
    assert isinstance(categories, list)
    categories[0]["label"] = "<script>alert(1)</script>"


def _unknown_metadata(payload: dict[str, object]) -> None:
    fields = payload["safe_metadata_fields"]
    assert isinstance(fields, list)
    fields.append(
        {"field_id": "price", "label": "Price", "order": 30, "public": True}
    )


def _unknown_action(payload: dict[str, object]) -> None:
    actions = payload["action_display_labels"]
    assert isinstance(actions, dict)
    actions["fuzzy_replacement"] = "Replace-ish"


def _missing_action(payload: dict[str, object]) -> None:
    actions = payload["action_display_labels"]
    assert isinstance(actions, dict)
    del actions["installation"]


def _blank_meaningful_action(payload: dict[str, object]) -> None:
    actions = payload["action_display_labels"]
    assert isinstance(actions, dict)
    actions["installation"] = ""


def _pricing_semantics(payload: dict[str, object]) -> None:
    payload["normalized_unit"] = "job"


@pytest.mark.parametrize(
    "mutation",
    [
        _duplicate_category_id,
        _duplicate_category_order,
        _missing_parent,
        _cycle,
        _unsafe_label,
        _unknown_metadata,
        _unknown_action,
        _missing_action,
        _blank_meaningful_action,
        _pricing_semantics,
    ],
)
def test_invalid_malicious_or_pricing_semantic_config_fails_closed(
    tmp_path: Path, mutation
) -> None:
    payload = deepcopy(_payload())
    mutation(payload)

    with pytest.raises(PresentationTaxonomyError):
        load_presentation_taxonomy(_write(tmp_path, payload))

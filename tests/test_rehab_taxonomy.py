"""Tests for the controlled rehab taxonomy guardrails."""

from realbooks_cost_model.taxonomy.rehab_taxonomy import (
    CATEGORY_TO_SYSTEM_GROUP,
    CONTROLLED_SUBCATEGORIES,
    DEFAULT_MODEL_TARGET_CATEGORIES,
    MODEL_TARGET_CATEGORY,
    MODEL_TARGET_SUBCATEGORY,
    NON_REHAB_CATEGORIES,
    SYSTEM_GROUPS,
    category_depth,
    choose_model_target,
    is_allowed_category,
    is_training_eligible_category,
    map_project_to_category,
    requires_manual_review,
    rollup_category,
)


def test_category_count_guardrails_are_finite():
    assert len(SYSTEM_GROUPS) <= 12
    assert len(CATEGORY_TO_SYSTEM_GROUP) <= 55
    assert len(DEFAULT_MODEL_TARGET_CATEGORIES) <= 25
    assert 40 <= sum(len(values) for values in CONTROLLED_SUBCATEGORIES.values()) <= 80


def test_every_category_has_valid_system_group_and_subcategories_have_valid_parent():
    for category, system_group in CATEGORY_TO_SYSTEM_GROUP.items():
        assert system_group in SYSTEM_GROUPS
        assert is_allowed_category(category)

    for category, subcategories in CONTROLLED_SUBCATEGORIES.items():
        assert category in CATEGORY_TO_SYSTEM_GROUP
        assert len(subcategories) == len(set(subcategories))


def test_known_projects_map_to_controlled_categories_without_item_targets():
    mapping = map_project_to_category("Roof Replacement (Asphalt Shingles)", "Exterior")

    assert mapping.system_group == "structure_exterior_envelope"
    assert mapping.controlled_category == "roofing"
    assert mapping.controlled_subcategory == "roof_replacement"
    assert mapping.item_label == "Roof Replacement (Asphalt Shingles)"
    assert mapping.model_target_level == MODEL_TARGET_SUBCATEGORY
    assert mapping.model_target_level != "item_label"


def test_unknown_labels_do_not_create_new_categories():
    mapping = map_project_to_category("Unusual one-off mystery scope", "Made Up")

    assert mapping.controlled_category == "other_review"
    assert mapping.manual_review_required is True
    assert mapping.mapping_confidence == "manual_review"
    assert not is_allowed_category("unusual_one_off_mystery_scope")


def test_ambiguous_labels_go_to_manual_review():
    mapping = map_project_to_category("ADU / In-Law Suite Construction", "Outdoor Living")

    assert mapping.manual_review_required is True
    assert mapping.mapping_confidence == "manual_review"
    assert requires_manual_review("whole house renovation")


def test_non_rehab_categories_are_excluded_from_training():
    assert {"office_admin_non_rehab", "meals_travel_non_rehab", "other_review"} <= NON_REHAB_CATEGORIES
    for category in NON_REHAB_CATEGORIES:
        assert not is_training_eligible_category(category)


def test_rollup_and_depth_work_for_all_levels():
    assert category_depth("structure_exterior_envelope") == 1
    assert category_depth("roofing") == 2
    assert category_depth("roof_repair") == 3
    assert category_depth("not_real") == 0
    assert rollup_category("roof_repair") == "structure_exterior_envelope"
    assert rollup_category("roofing") == "structure_exterior_envelope"


def test_sparse_subcategory_falls_back_to_parent_category():
    mapping = map_project_to_category("Hardwood Floor Installation", "Flooring")

    target = choose_model_target(
        mapping,
        category_support=25,
        subcategory_support=3,
    )

    assert target == "flooring"


def test_supported_subcategory_can_be_model_target_but_item_label_is_not_default():
    mapping = map_project_to_category("Hardwood Floor Installation", "Flooring")

    target = choose_model_target(
        mapping,
        category_support=25,
        subcategory_support=15,
        item_label_support=100,
    )

    assert target == "hardwood"
    assert mapping.model_target_level == MODEL_TARGET_SUBCATEGORY
    assert MODEL_TARGET_CATEGORY in {"category"}

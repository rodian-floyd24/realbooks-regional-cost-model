"""Tests for the additive service-subcategory taxonomy and assignment helper."""

from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.taxonomy import (
    CONFIDENCE_HIGH,
    CONFIDENCE_LOW,
    CONFIDENCE_MEDIUM,
    CONFIDENCE_UNASSIGNED,
    SERVICE_SUBCATEGORY_TAXONOMY,
    get_subcategory_definitions,
    is_valid_subcategory,
    list_supported_parent_categories,
    propose_subcategories_for_frame,
    propose_subcategory,
)
from realbooks_cost_model.taxonomy.service_taxonomy import (
    METHOD_NO_MATCH,
    METHOD_TEXT_RULE,
    METHOD_UNSUPPORTED_PARENT,
    METHOD_VENDOR_RULE,
)


# ---------------------------------------------------------------------------
# Taxonomy structure
# ---------------------------------------------------------------------------
def test_supported_parents_are_the_two_broad_categories():
    assert set(list_supported_parent_categories()) == {"repairs_maintenance", "contractor_labor"}


def test_every_definition_carries_required_metadata():
    for parent, definitions in SERVICE_SUBCATEGORY_TAXONOMY.items():
        assert definitions, parent
        for definition in definitions:
            assert definition.parent_category == parent
            assert definition.label
            assert definition.description
            assert definition.ambiguity_notes


def test_expected_controlled_labels_exist():
    repairs = {d.label for d in get_subcategory_definitions("repairs_maintenance")}
    labor = {d.label for d in get_subcategory_definitions("contractor_labor")}
    assert {"plumbing_repair", "electrical_repair", "hvac_repair", "roof_repair",
            "appliance_repair", "general_handyman", "turnover_repair", "other_repair"} <= repairs
    assert {"painting_labor", "flooring_labor", "tile_labor", "carpentry_labor",
            "demolition_labor", "concrete_labor", "landscaping_labor", "cleanout_labor",
            "general_labor", "other_contractor_labor"} <= labor


def test_is_valid_subcategory_checks_parent_scoping():
    assert is_valid_subcategory("repairs_maintenance", "plumbing_repair")
    assert not is_valid_subcategory("repairs_maintenance", "painting_labor")
    assert not is_valid_subcategory("utilities", "plumbing_repair")


def test_manual_review_buckets_have_no_keywords():
    for parent, bucket in (("repairs_maintenance", "other_repair"),
                           ("contractor_labor", "other_contractor_labor")):
        definition = next(d for d in get_subcategory_definitions(parent) if d.label == bucket)
        assert definition.example_keywords == ()


# ---------------------------------------------------------------------------
# Known descriptions map to expected proposals
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "parent, description, expected",
    [
        ("repairs_maintenance", "Fixed leaking toilet and replaced faucet", "plumbing_repair"),
        ("repairs_maintenance", "replaced GFCI outlet and breaker", "electrical_repair"),
        ("repairs_maintenance", "patched drywall and retextured wall", "drywall_repair"),
        ("repairs_maintenance", "HVAC condenser repair", "hvac_repair"),
        ("repairs_maintenance", "roof shingle repair after storm", "roof_repair"),
        ("repairs_maintenance", "dishwasher and refrigerator repair", "appliance_repair"),
        ("repairs_maintenance", "tenant turnover make ready and rekey", "turnover_repair"),
        ("contractor_labor", "interior paint and primer, two rooms", "painting_labor"),
        ("contractor_labor", "tile and grout backsplash install", "tile_labor"),
        ("contractor_labor", "demolition and tear out of kitchen", "demolition_labor"),
        ("contractor_labor", "poured concrete slab for driveway", "concrete_labor"),
        ("contractor_labor", "junk haul and cleanout", "cleanout_labor"),
    ],
)
def test_known_descriptions_map_to_expected_subcategories(parent, description, expected):
    proposal = propose_subcategory(parent, description=description)
    assert proposal.proposed_subcategory == expected
    assert proposal.assignment_method == METHOD_TEXT_RULE
    assert proposal.confidence in {CONFIDENCE_HIGH, CONFIDENCE_MEDIUM}
    assert proposal.matched_keywords


def test_two_keyword_hits_yield_high_confidence_one_yields_medium():
    two = propose_subcategory("repairs_maintenance", description="leaking toilet repair")
    one = propose_subcategory("repairs_maintenance", description="replaced the toilet")
    assert two.confidence == CONFIDENCE_HIGH and len(two.matched_keywords) >= 2
    assert one.confidence == CONFIDENCE_MEDIUM and len(one.matched_keywords) == 1


def test_existing_structured_subcategory_is_used_as_text_evidence():
    proposal = propose_subcategory("contractor_labor", existing_subcategory="painting")
    assert proposal.proposed_subcategory == "painting_labor"


# ---------------------------------------------------------------------------
# Ambiguous / weak-evidence behavior
# ---------------------------------------------------------------------------
def test_ambiguous_description_stays_unassigned():
    proposal = propose_subcategory("repairs_maintenance", description="misc supplies for the property")
    assert proposal.proposed_subcategory is None
    assert proposal.confidence == CONFIDENCE_UNASSIGNED
    assert proposal.assignment_method == METHOD_NO_MATCH
    assert "unassigned" in proposal.warning


def test_general_contractor_is_not_force_labeled():
    """K5's biggest contractor bucket is multi-trade; do not guess a trade."""
    proposal = propose_subcategory("contractor_labor", existing_subcategory="general_contractor")
    assert proposal.proposed_subcategory is None
    assert proposal.confidence == CONFIDENCE_UNASSIGNED


def test_vendor_only_match_is_low_confidence_with_warning():
    proposal = propose_subcategory("contractor_labor", vendor_name="vendor_marble_technique")
    assert proposal.proposed_subcategory == "tile_labor"
    assert proposal.confidence == CONFIDENCE_LOW
    assert proposal.assignment_method == METHOD_VENDOR_RULE
    assert "vendor" in proposal.warning.lower()


def test_strong_text_outranks_vendor_evidence():
    proposal = propose_subcategory(
        "contractor_labor", description="paint two bedrooms", vendor_name="vendor_marble_technique"
    )
    assert proposal.proposed_subcategory == "painting_labor"
    assert proposal.assignment_method == METHOD_TEXT_RULE


def test_redacted_notes_match_nothing():
    proposal = propose_subcategory("repairs_maintenance", notes="[REDACTED_FOR_PRIVACY]")
    assert proposal.proposed_subcategory is None
    assert proposal.confidence == CONFIDENCE_UNASSIGNED


# ---------------------------------------------------------------------------
# Parent preservation & unknown categories
# ---------------------------------------------------------------------------
def test_parent_category_is_preserved_in_proposal():
    proposal = propose_subcategory("repairs_maintenance", description="roof leak")
    assert proposal.parent_category == "repairs_maintenance"


def test_unknown_categories_do_not_crash():
    for parent in ("utilities", "landscaping", "made_up_category", "", None):
        proposal = propose_subcategory(parent, description="fixed leaking toilet")
        assert proposal.proposed_subcategory is None
        assert proposal.confidence == CONFIDENCE_UNASSIGNED
        assert proposal.assignment_method == METHOD_UNSUPPORTED_PARENT


def test_proposals_are_deterministic():
    args = {"description": "drywall patch and paint touch up", "vendor_name": "vendor_x"}
    first = propose_subcategory("repairs_maintenance", **args)
    second = propose_subcategory("repairs_maintenance", **args)
    assert first == second


# ---------------------------------------------------------------------------
# Frame helper
# ---------------------------------------------------------------------------
def test_frame_helper_is_additive_and_handles_missing_columns():
    df = pd.DataFrame({
        "service_category": ["repairs_maintenance", "contractor_labor", "utilities"],
        "sub_category": ["general_materials", "painting", "electric"],
        "vendor_id": ["vendor_lowes", "vendor_painter_joe", None],
        "amount": [100.0, 1500.0, 120.0],
    })
    out = propose_subcategories_for_frame(df)
    # additive: original columns and row count preserved, input not mutated
    assert list(df.columns) == ["service_category", "sub_category", "vendor_id", "amount"]
    assert len(out) == len(df)
    for column in ("proposed_service_subcategory", "subcategory_assignment_method",
                   "subcategory_confidence", "subcategory_matched_keywords", "subcategory_warning"):
        assert column in out.columns
    # row 0: general_materials has no trade keywords -> unassigned
    assert out.loc[0, "subcategory_confidence"] == CONFIDENCE_UNASSIGNED
    # row 1: structured sub_category 'painting' -> painting_labor
    assert out.loc[1, "proposed_service_subcategory"] == "painting_labor"
    # row 2: unsupported parent -> unassigned, no crash
    assert out.loc[2, "subcategory_confidence"] == CONFIDENCE_UNASSIGNED


def test_frame_helper_without_any_text_columns_yields_unassigned():
    df = pd.DataFrame({"service_category": ["repairs_maintenance"], "amount": [50.0]})
    out = propose_subcategories_for_frame(df)
    assert out.loc[0, "proposed_service_subcategory"] is None
    assert out.loc[0, "subcategory_confidence"] == CONFIDENCE_UNASSIGNED


# ---------------------------------------------------------------------------
# Guardrails: taxonomy layer must stay out of the pricing path
# ---------------------------------------------------------------------------
def test_taxonomy_module_does_not_import_pricing_or_resolver():
    import realbooks_cost_model.taxonomy.service_taxonomy as module

    source = open(module.__file__, encoding="utf-8").read()
    assert "realbooks_cost_model.pricing" not in source
    assert "resolve_price_for_location" not in source
    assert "zone_promotion" not in source

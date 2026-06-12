"""Tests for the proposed seed-category -> service-taxonomy crosswalk."""

import pytest

from realbooks_cost_model.seed import (
    PROPOSED_SEED_TO_SERVICE_CROSSWALK,
    SeedCategoryCrosswalkEntry,
    reviewed_crosswalk_entries,
)
from realbooks_cost_model.taxonomy.service_taxonomy import (
    SERVICE_SUBCATEGORY_TAXONOMY,
    is_valid_subcategory,
)


class TestCrosswalkProposals:
    def test_every_entry_has_confidence_review_flag_and_rationale(self):
        for entry in PROPOSED_SEED_TO_SERVICE_CROSSWALK:
            assert entry.confidence in {"high", "medium", "low"}
            assert isinstance(entry.review_required, bool)
            assert entry.rationale.strip(), f"{entry.seed_category} has no rationale"

    def test_subcategories_are_controlled_taxonomy_labels(self):
        for entry in PROPOSED_SEED_TO_SERVICE_CROSSWALK:
            if entry.service_subcategory is not None:
                assert is_valid_subcategory(entry.service_category, entry.service_subcategory), (
                    f"{entry.seed_category}: {entry.service_subcategory!r} is not a "
                    f"controlled subcategory of {entry.service_category!r}"
                )

    def test_parent_categories_exist_in_taxonomy(self):
        for entry in PROPOSED_SEED_TO_SERVICE_CROSSWALK:
            assert entry.service_category in SERVICE_SUBCATEGORY_TAXONOMY

    def test_uncertain_matches_are_not_forced(self):
        # Multi-trade sections must not carry a forced subcategory label.
        by_seed = {e.seed_category: e for e in PROPOSED_SEED_TO_SERVICE_CROSSWALK}
        for multi_trade in ("kitchen", "bathroom", "exterior", "basement_foundation"):
            assert by_seed[multi_trade].service_subcategory is None
            assert by_seed[multi_trade].confidence == "low"

    def test_invalid_confidence_rejected(self):
        with pytest.raises(ValueError):
            SeedCategoryCrosswalkEntry(
                seed_category="x",
                service_category="contractor_labor",
                service_subcategory=None,
                confidence="certain",
                review_required=True,
                rationale="nope",
            )


class TestReviewGate:
    def test_no_entry_is_approved_before_stakeholder_signoff(self):
        # Deliberate pin: the blend may only consume reviewed entries, and
        # none exist until Aaron/Michael sign off (register S3/A5). When
        # sign-off lands, rewrite this test in the same change that flips
        # review_required — never silently.
        assert reviewed_crosswalk_entries() == ()
        assert all(e.review_required for e in PROPOSED_SEED_TO_SERVICE_CROSSWALK)

"""Governance tests for the additive zone registry.

These assert the registry tells the truth about zone status: no candidate or
diagnostic vocabulary is canonical, administrative geography is not presented as
pricing validation, and the only canonical-for-pricing entry is the conservative
service-category baseline (which is explicitly not a geographic pricing zone).
"""

from __future__ import annotations

from realbooks_cost_model.geo import zone_registry as zr


def test_candidate_c_is_experimental():
    entry = zr.get_zone_vocabulary("candidate_c_revised_market")
    assert entry is not None
    assert entry.status == "experimental"
    assert entry.canonical_for_pricing is False


def test_diagnostic_clusters_not_canonical():
    entry = zr.get_zone_vocabulary("diagnostic_clusters")
    assert entry is not None
    assert entry.status in {"diagnostic_only", "experimental"}
    assert entry.canonical_for_pricing is False


def test_only_baseline_is_canonical_for_pricing_and_is_not_a_zone():
    canonical = [e for e in zr.list_zone_vocabularies() if e.canonical_for_pricing]
    assert len(canonical) == 1
    baseline = canonical[0]
    assert baseline.registry_id == "service_category_baseline"
    # canonical baseline must NOT be represented as a geographic pricing zone
    assert baseline.is_geographic_pricing_zone is False


def test_no_geographic_pricing_zone_is_canonical():
    for entry in zr.list_zone_vocabularies():
        if entry.is_geographic_pricing_zone:
            assert entry.canonical_for_pricing is False, entry.registry_id


def test_existing_static_and_provisional_zones_are_provisional():
    for registry_id in ("provisional_four_zone_sarasota", "static_coarse_zip_zone"):
        entry = zr.get_zone_vocabulary(registry_id)
        assert entry is not None
        assert entry.status == "provisional"
        assert entry.canonical_for_pricing is False


def test_administrative_geography_is_not_pricing_validated():
    entry = zr.get_zone_vocabulary("administrative_crosswalk_geography")
    assert entry is not None
    assert entry.validation_status == "administrative_only"
    assert entry.pricing_role == "reference_geography"
    assert entry.canonical_for_pricing is False


def test_provider_geography_is_market_supply_context_only():
    entry = zr.get_zone_vocabulary("provider_listing_geography")
    assert entry is not None
    assert entry.pricing_role == "market_supply_context_only"
    assert entry.canonical_for_pricing is False


def test_every_entry_has_intended_use_and_notes():
    for entry in zr.list_zone_vocabularies():
        assert entry.intended_use.strip(), entry.registry_id
        assert entry.notes.strip(), entry.registry_id


def test_no_entry_uses_pricing_validated_status_language():
    # No registry entry may claim pricing validation via status/validation_status.
    for entry in zr.list_zone_vocabularies():
        assert entry.status in zr.ZONE_STATUSES, entry.status
        assert entry.validation_status in zr.VALIDATION_STATUSES, entry.validation_status
        text = f"{entry.validation_status} {entry.pricing_role}".lower()
        assert "validated_pricing" not in text
        assert "pricing_validated" not in text

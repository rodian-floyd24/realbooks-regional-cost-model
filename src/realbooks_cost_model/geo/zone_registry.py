"""Additive registry of ZIP -> zone vocabularies and geography lanes.

This module is governance metadata only. It does not assign zones, change the
resolver, promote any candidate, or affect pricing. It exists so that every zone
vocabulary in the repo has one explicit, auditable status record — preventing
experimental / administrative / provider geography from being confused with
canonical pricing geography.

Key invariants (enforced by ``tests/test_zone_registry.py``):
- Candidate C is ``experimental``.
- Diagnostic clusters are ``diagnostic_only`` and never canonical.
- The existing static/provisional zone vocabularies are ``provisional``.
- The ONLY entry with ``canonical_for_pricing=True`` is the service-category
  baseline / resolver fallback path, and even that is **not** a geographic
  pricing zone (``is_geographic_pricing_zone=False``).
- Administrative crosswalk geography is reference/administrative only — never
  marked as pricing-validated.
- Provider/listing geography is market-supply context only.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ZoneVocabularyEntry:
    """One auditable status record for a zone vocabulary or geography lane."""

    registry_id: str
    display_name: str
    source_module: str
    status: str            # experimental | provisional | diagnostic_only | baseline | administrative_reference
    validation_status: str  # not_validated | experimental | administrative_only | conservative_baseline
    pricing_role: str      # candidate_feature | diagnostic_only | fallback_baseline | reference_geography | market_supply_context_only
    source: str
    created_date: str | None
    owner_role: str
    intended_use: str
    canonical_for_pricing: bool
    is_geographic_pricing_zone: bool
    notes: str

    def to_dict(self) -> dict[str, object]:
        return {
            "registry_id": self.registry_id,
            "display_name": self.display_name,
            "source_module": self.source_module,
            "status": self.status,
            "validation_status": self.validation_status,
            "pricing_role": self.pricing_role,
            "source": self.source,
            "created_date": self.created_date,
            "owner_role": self.owner_role,
            "intended_use": self.intended_use,
            "canonical_for_pricing": self.canonical_for_pricing,
            "is_geographic_pricing_zone": self.is_geographic_pricing_zone,
            "notes": self.notes,
        }


# Controlled status / role vocabularies (no "validated pricing zone" status exists).
ZONE_STATUSES = {"experimental", "provisional", "diagnostic_only", "baseline", "administrative_reference"}
VALIDATION_STATUSES = {"not_validated", "experimental", "administrative_only", "conservative_baseline"}

ZONE_REGISTRY: tuple[ZoneVocabularyEntry, ...] = (
    ZoneVocabularyEntry(
        registry_id="provisional_four_zone_sarasota",
        display_name="Provisional four-zone Sarasota vocabulary",
        source_module="realbooks_cost_model.geo.zones",
        status="provisional",
        validation_status="not_validated",
        pricing_role="candidate_feature",
        source="get_initial_sarasota_zones() / assign_zip_to_initial_zone()",
        created_date=None,
        owner_role="modeling/geo",
        intended_use="Provisional hypothesis grouping for diagnostics and fallback; not a validated pricing market.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=True,
        notes="Provisional. Pinned by tests/test_zones.py. Has not passed out-of-sample pricing validation.",
    ),
    ZoneVocabularyEntry(
        registry_id="static_coarse_zip_zone",
        display_name="Coarse static ZIP -> zone vocabulary",
        source_module="realbooks_cost_model.geo.zones",
        status="provisional",
        validation_status="not_validated",
        pricing_role="candidate_feature",
        source="STATIC_ZIP_TO_ZONE / assign_regional_cost_zone()",
        created_date=None,
        owner_role="modeling/geo",
        intended_use="Coarse provisional grouping; deliberately distinct from the four-zone set (ADR 0002).",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=True,
        notes="Provisional. Pinned by tests/test_zones.py. Not pricing-validated.",
    ),
    ZoneVocabularyEntry(
        registry_id="candidate_c_revised_market",
        display_name="Candidate C — revised market vocabulary",
        source_module="realbooks_cost_model.geo.zone_design",
        status="experimental",
        validation_status="experimental",
        pricing_role="diagnostic_only",
        source="REVISED_MARKET_ZONE_CANDIDATE",
        created_date="2026-06-09",
        owner_role="data-science (evaluation)",
        intended_use="Experimental candidate evaluated by the zone-design study; leading directional candidate only.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=True,
        notes="Experimental. Failed promotion criteria; not used by the resolver or demo. See reports/zone_candidate_evaluation_summary.md.",
    ),
    ZoneVocabularyEntry(
        registry_id="diagnostic_clusters",
        display_name="Diagnostic clusters (Candidate D)",
        source_module="realbooks_cost_model.geo.zone_design / realbooks_cost_model.geo.clustering",
        status="diagnostic_only",
        validation_status="experimental",
        pricing_role="diagnostic_only",
        source="assign_diagnostic_clusters() / clustering.py",
        created_date="2026-06-09",
        owner_role="data-science (evaluation)",
        intended_use="Exploratory diagnostic only; never canonical, never in production/demo pricing.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=True,
        notes="Diagnostic only. Defined on full data (mild optimism, disclosed). Not a pricing zone.",
    ),
    ZoneVocabularyEntry(
        registry_id="experimental_residual_candidate_zones",
        display_name="Experimental residual-built candidate zones",
        source_module="realbooks_cost_model.geo.experimental_candidate_zones",
        status="experimental",
        validation_status="not_validated",
        pricing_role="diagnostic_only",
        source="Train-fold residual clustering against the service-category median baseline",
        created_date="2026-06-11",
        owner_role="data-science (evaluation)",
        intended_use="Opt-in experiment for testing whether residual-homogeneous ZIP groups improve held-out cost prediction.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=True,
        notes="Constructed zones are rebuilt inside validation folds, remain experimental, and are never resolver defaults.",
    ),
    ZoneVocabularyEntry(
        registry_id="administrative_crosswalk_geography",
        display_name="Administrative ZIP/county/CBSA crosswalk geography",
        source_module="realbooks_cost_model.geo.geo_crosswalks / realbooks_cost_model.geo.validated_zones",
        status="administrative_reference",
        validation_status="administrative_only",
        pricing_role="reference_geography",
        source="documented K5 crosswalk subset (HUD-USPS/Census style)",
        created_date="2026-06-04",
        owner_role="geo/reference-data",
        intended_use="Administrative reference: checks observed geography aligns with crosswalk reference.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=False,
        notes="Administrative crosswalk consistency only. 'validated_exact'/'validated_with_warning' mean administrative consistency, NOT pricing validation.",
    ),
    ZoneVocabularyEntry(
        registry_id="provider_listing_geography",
        display_name="Provider/listing geolocation metadata",
        source_module="realbooks_cost_model.geo.provider_schema / realbooks_cost_model.pricing.provider_geo_support",
        status="diagnostic_only",
        validation_status="administrative_only",
        pricing_role="market_supply_context_only",
        source="provider entity resolution + listing geolocation",
        created_date=None,
        owner_role="geo/provider",
        intended_use="Market-supply context and data-quality diagnostics only. Never affects price.",
        canonical_for_pricing=False,
        is_geographic_pricing_zone=False,
        notes="Diagnostic-only; forbidden pricing columns are actively rejected. vendor_base_zip is provider HQ, not job location.",
    ),
    ZoneVocabularyEntry(
        registry_id="service_category_baseline",
        display_name="Service-category baseline / resolver fallback path",
        source_module="realbooks_cost_model.pricing.geographic_pricing_resolution",
        status="baseline",
        validation_status="conservative_baseline",
        pricing_role="fallback_baseline",
        source="service-category median fallback in resolve_price_for_location()",
        created_date=None,
        owner_role="pricing",
        intended_use="Conservative service-category median baseline / canonical resolver fallback. NOT a geographic pricing zone.",
        canonical_for_pricing=True,
        is_geographic_pricing_zone=False,
        notes="The conservative baseline everything is compared against. It is a fallback path, not a geographic pricing market.",
    ),
)


def list_zone_vocabularies() -> list[ZoneVocabularyEntry]:
    """Return all registered zone vocabularies / geography lanes."""
    return list(ZONE_REGISTRY)


def get_zone_vocabulary(registry_id: str) -> ZoneVocabularyEntry | None:
    """Return one registry entry by id, or None if unknown."""
    for entry in ZONE_REGISTRY:
        if entry.registry_id == registry_id:
            return entry
    return None


def to_records() -> list[dict[str, object]]:
    """Return the registry as JSON-serializable dicts (for reports/docs)."""
    return [entry.to_dict() for entry in ZONE_REGISTRY]

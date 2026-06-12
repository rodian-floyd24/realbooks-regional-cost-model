"""Schema, orchestration-fallback, and resolver-integration tests (offline)."""

from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.geo.enrichment import enrich_location
from realbooks_cost_model.geo.providers.base import GeoProvider
from realbooks_cost_model.geo.schemas import (
    CanonicalLocation,
    GeoEnrichmentResult,
    HazardContext,
    LocationQuery,
    PropertyContext,
    ProviderResult,
    SupplierContext,
)
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    resolve_price_for_location,
)


class _StubGeocoder(GeoProvider):
    name = "stub_geocoder"

    def enrich(self, query: LocationQuery) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            canonical_location=CanonicalLocation(
                input_address=query.address,
                latitude=27.33,
                longitude=-82.53,
                zip_code=query.zip_code or "34236",
                county="Sarasota",
                state="FL",
                census_tract="12115000102",
                match_quality="exact",
                provider=self.name,
            ),
        )


class _StubFailing(GeoProvider):
    name = "stub_failing"

    def enrich(self, query: LocationQuery) -> ProviderResult:
        raise RuntimeError("provider blew up")


class _StubUnconfigured(GeoProvider):
    name = "stub_paid"
    required_env_vars = ("DEFINITELY_NOT_SET_ENV_VAR_12345",)

    def enrich(self, query: LocationQuery) -> ProviderResult:  # pragma: no cover
        raise AssertionError("must not be called when unconfigured")


class _StubHazard(GeoProvider):
    name = "stub_hazard"

    def enrich(self, query: LocationQuery) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            hazard_context=HazardContext(flood_zone="AE", provider=self.name),
        )


# -- schemas -------------------------------------------------------------------
def test_location_query_and_canonical_location_validate():
    query = LocationQuery(zip_code="34236")
    assert not query.has_point and not query.is_empty
    location = CanonicalLocation(zip_code="34236", match_quality="zip_centroid", provider="x")
    assert location.warnings == []
    with pytest.raises(Exception):
        CanonicalLocation(latitude="not-a-float")  # type: ignore[arg-type]


def test_enrichment_result_levels_default_safe():
    result = GeoEnrichmentResult(canonical_location=CanonicalLocation())
    assert result.enrichment_level == "none"
    assert result.providers_used == []


# -- orchestration -------------------------------------------------------------
def test_orchestration_merges_blocks_and_levels():
    result = enrich_location(
        address="1660 Ringling Blvd", providers=[_StubGeocoder(), _StubHazard()]
    )
    assert result.canonical_location.county == "Sarasota"
    assert result.hazard_context is not None
    assert result.enrichment_level == "partial"
    assert result.providers_used == ["stub_geocoder", "stub_hazard"]


def test_orchestration_survives_raising_and_unconfigured_providers():
    result = enrich_location(
        zip_code="34236",
        providers=[_StubFailing(), _StubUnconfigured(), _StubGeocoder()],
    )
    assert result.canonical_location.zip_code == "34236"
    assert any("unexpected error" in w for w in result.warnings)
    assert any("not configured" in w for w in result.warnings)
    assert "stub_geocoder" in result.providers_used


def test_orchestration_zip_only_no_providers_still_returns_zip_precision():
    result = enrich_location(zip_code="34236", providers=[])
    assert result.canonical_location.zip_code == "34236"
    assert result.canonical_location.match_quality == "zip_centroid"
    assert result.enrichment_level in ("location", "none")


def test_orchestration_empty_query_warns_not_raises():
    result = enrich_location(providers=[])
    assert result.enrichment_level == "none"
    assert any("empty location query" in w for w in result.warnings)


# -- resolver integration (Invariant 5: MVP unchanged without enrichment) ------
NAMED_WARNINGS = (
    "external_geo_features_available_but_not_validated_for_pricing",
    "parcel_context_used_as_covariate_not_cost_label",
    "flood_context_available_not_direct_price_observation",
    "supplier_context_available_not_direct_price_observation",
)


def _mvp_inputs():
    transactions = pd.DataFrame(
        [
            {"service_category": "painting", "zip_code": "34236", "amount": 100.0 + i,
             "county": "Sarasota", "state": "FL", "zone_id": "SRQ_TEST"}
            for i in range(12)
        ]
    )
    geo_reference = pd.DataFrame(
        [{"zip_code": "34236", "latitude": 27.33, "longitude": -82.53,
          "zone_id": "SRQ_TEST", "county": "Sarasota", "state": "FL"}]
    )
    return transactions, geo_reference


def _full_enrichment() -> GeoEnrichmentResult:
    return GeoEnrichmentResult(
        canonical_location=CanonicalLocation(
            zip_code="34236", county="Sarasota", state="FL",
            census_tract="12115000102", cbsa="35840",
            match_quality="exact", provider="census_geocoder",
        ),
        property_context=PropertyContext(parcel_id="0000-00-0000", year_built=1987,
                                         building_area_sqft=1500.0, provider="sarasota_county_gis"),
        hazard_context=HazardContext(flood_zone="X", provider="fema_nfhl"),
        supplier_context=SupplierContext(nearest_big_box_supplier_miles=2.5,
                                         supplier_count_5mi=3, supplier_count_10mi=6,
                                         provider="overpass_suppliers"),
        enrichment_level="full",
        providers_used=["census_geocoder", "sarasota_county_gis", "fema_nfhl", "overpass_suppliers"],
    )


def test_resolver_without_enrichment_is_unchanged_baseline_path():
    transactions, geo_reference = _mvp_inputs()
    result = resolve_price_for_location("painting", "34236", transactions, geo_reference)
    assert result["final_estimate"] is not None
    assert "geo_enrichment" not in (result.get("metadata") or {})
    assert not any(w in NAMED_WARNINGS for w in result["warnings"])


def test_resolver_accepts_enrichment_without_changing_the_estimate():
    transactions, geo_reference = _mvp_inputs()
    plain = resolve_price_for_location("painting", "34236", transactions, geo_reference)
    enriched = resolve_price_for_location(
        "painting", "34236", transactions, geo_reference, enrichment=_full_enrichment()
    )
    # Identical pricing outcome: enrichment is context, never an estimator input.
    assert enriched["final_estimate"] == pytest.approx(plain["final_estimate"])
    assert enriched["support_count"] == plain["support_count"]
    assert enriched["credibility_weight"] == plain["credibility_weight"]
    assert enriched["selected_geo_level"] == plain["selected_geo_level"]
    # All four named warnings present; context attached as metadata.
    for warning in NAMED_WARNINGS:
        assert warning in enriched["warnings"]
    geo_metadata = enriched["metadata"]["geo_enrichment"]
    assert geo_metadata["pricing_role"] == "context_feature_only"
    assert geo_metadata["census_tract"] == "12115000102"
    assert geo_metadata["property_context"]["year_built"] == 1987


def test_resolver_accepts_enrichment_as_plain_dict():
    transactions, geo_reference = _mvp_inputs()
    enriched = resolve_price_for_location(
        "painting", "34236", transactions, geo_reference,
        enrichment=_full_enrichment().model_dump(),
    )
    assert "geo_enrichment" in enriched["metadata"]

"""Schemas for multi-resolution geography metadata.

These dataclasses describe geography evidence; they do not perform pricing.
Official/reference geography is intentionally separate from candidate pricing
zones so administrative validity cannot be mistaken for market-price validity.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class OfficialGeography:
    """Official/reference geography resolved from input and reference data."""

    input_zip: str | None = None
    normalized_zip: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    city: str | None = None
    county: str | None = None
    state: str | None = None
    cbsa_code: str | None = None
    cbsa_name: str | None = None
    geo_entity_type: str = "zip"
    geo_precision: str = "unknown"
    geo_evidence_source: str = "transaction_record"
    geo_pricing_role: str = "reference_geography"
    geo_validation_status: str = "official_reference"
    source_name: str | None = None
    source_vintage: str | None = None
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class CandidatePricingZone:
    """Experimental pricing-zone vocabulary entry."""

    zone_id: str
    zone_name: str
    included_zips: tuple[str, ...]
    assumption_basis: tuple[str, ...]
    validation_status: str
    pricing_role: str
    known_limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class DistanceFeatureResult:
    """Distance metadata for sparse geography fallback."""

    nearest_known_zip: str | None = None
    nearest_known_transaction_distance_miles: float | None = None
    nearest_transaction_support_count: int = 0
    warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class GeographyResolution:
    """Combined geography metadata payload for resolver/reporting outputs."""

    official_geography: OfficialGeography
    candidate_pricing_zone: CandidatePricingZone | None = None
    distance_features: DistanceFeatureResult = field(default_factory=DistanceFeatureResult)
    fallback_trace: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary."""
        return {
            "official_geography": self.official_geography.to_dict(),
            "candidate_pricing_zone": (
                self.candidate_pricing_zone.to_dict()
                if self.candidate_pricing_zone is not None
                else None
            ),
            "distance_features": self.distance_features.to_dict(),
            "fallback_trace": list(self.fallback_trace),
        }

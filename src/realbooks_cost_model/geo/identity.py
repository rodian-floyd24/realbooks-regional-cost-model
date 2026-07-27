"""Stable, provenance-bearing geography identities for external-feature joins.

This module does not price work and does not perform live network resolution.
It converts an already-governed ZIP crosswalk into an explicit one-to-many
identity.  ZIP ambiguity is retained through weights instead of being collapsed
to a single county or CBSA.
"""

from __future__ import annotations

from enum import StrEnum
from math import isclose, isfinite
from typing import Mapping

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from realbooks_cost_model.geo.zipcodes import normalize_zip_code


WEIGHT_SUM_TOLERANCE = 0.01


class ResolutionMethod(StrEnum):
    """Governed methods that may establish a geographic identity."""

    PROPERTY_GEOCODE = "property_geocode"
    ZIP_WEIGHTED_CROSSWALK = "zip_weighted_crosswalk"
    UNRESOLVED = "unresolved"


class ResolutionConfidence(StrEnum):
    """Evidence strength of a resolution, not model confidence."""

    EXACT = "exact"
    WEIGHTED = "weighted"
    UNRESOLVED = "unresolved"


class WeightedGeographyMembership(BaseModel):
    """One weighted ZIP membership in stable county/CBSA identifiers."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    county_fips: str
    cbsa_code: str | None = None
    state_fips: str
    weight: float = Field(..., ge=0.0, le=1.0)
    weight_basis: str = Field(..., min_length=1)
    crosswalk_source: str = Field(..., min_length=1)
    crosswalk_vintage: str = Field(..., min_length=1)
    cbsa_delineation_vintage: str | None = None
    county_name: str | None = None
    cbsa_name: str | None = None

    @field_validator("county_fips")
    @classmethod
    def _county_fips(cls, value: str) -> str:
        if len(value) != 5 or not value.isdigit():
            raise ValueError("county_fips must be a five-digit Census code")
        return value

    @field_validator("state_fips")
    @classmethod
    def _state_fips(cls, value: str) -> str:
        if len(value) != 2 or not value.isdigit():
            raise ValueError("state_fips must be a two-digit Census code")
        return value

    @field_validator("cbsa_code")
    @classmethod
    def _cbsa_code(cls, value: str | None) -> str | None:
        if value is not None and (len(value) != 5 or not value.isdigit()):
            raise ValueError("cbsa_code must be a five-digit code when present")
        return value

    @model_validator(mode="after")
    def _consistent_codes(self) -> "WeightedGeographyMembership":
        if not self.county_fips.startswith(self.state_fips):
            raise ValueError("county_fips must begin with state_fips")
        if self.cbsa_code is not None and not self.cbsa_delineation_vintage:
            raise ValueError(
                "cbsa_delineation_vintage is required when cbsa_code is present"
            )
        return self


class GeographyIdentity(BaseModel):
    """Canonical request-time geography plus explicit weighted memberships."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    input_zip: str | None = None
    normalized_zip: str | None = None
    parcel_id: str | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    tract_geoid: str | None = None
    county_fips: str | None = None
    cbsa_code: str | None = None
    cbsa_delineation_vintage: str | None = None
    state_fips: str | None = None
    resolution_method: ResolutionMethod
    resolution_confidence: ResolutionConfidence
    crosswalk_source: str | None = None
    crosswalk_vintage: str | None = None
    memberships: tuple[WeightedGeographyMembership, ...] = ()
    warnings: tuple[str, ...] = ()

    @field_validator("normalized_zip")
    @classmethod
    def _normalized_zip(cls, value: str | None) -> str | None:
        return normalize_zip_code(value) if value is not None else None

    @field_validator("tract_geoid")
    @classmethod
    def _tract_geoid(cls, value: str | None) -> str | None:
        return _stable_code(value, 11, "tract_geoid") if value is not None else None

    @field_validator("county_fips")
    @classmethod
    def _identity_county_fips(cls, value: str | None) -> str | None:
        return _stable_code(value, 5, "county_fips") if value is not None else None

    @field_validator("cbsa_code")
    @classmethod
    def _identity_cbsa_code(cls, value: str | None) -> str | None:
        return _stable_code(value, 5, "cbsa_code") if value is not None else None

    @field_validator("state_fips")
    @classmethod
    def _identity_state_fips(cls, value: str | None) -> str | None:
        return _stable_code(value, 2, "state_fips") if value is not None else None

    @model_validator(mode="after")
    def _membership_contract(self) -> "GeographyIdentity":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be present together")
        if self.county_fips and self.state_fips:
            if not self.county_fips.startswith(self.state_fips):
                raise ValueError("county_fips must begin with state_fips")
        if self.tract_geoid and self.county_fips:
            if not self.tract_geoid.startswith(self.county_fips):
                raise ValueError("tract_geoid must begin with county_fips")
        if self.cbsa_code and not self.cbsa_delineation_vintage:
            raise ValueError(
                "cbsa_delineation_vintage is required when cbsa_code is present"
            )
        if self.resolution_method == ResolutionMethod.PROPERTY_GEOCODE:
            if self.parcel_id is None and self.latitude is None:
                raise ValueError(
                    "property geocode resolution requires parcel_id or coordinates"
                )
        if self.resolution_method == ResolutionMethod.ZIP_WEIGHTED_CROSSWALK:
            if not self.normalized_zip or not self.memberships:
                raise ValueError("weighted ZIP resolution requires ZIP and memberships")
            total = sum(item.weight for item in self.memberships)
            if not isclose(total, 1.0, abs_tol=WEIGHT_SUM_TOLERANCE):
                raise ValueError(
                    f"weighted ZIP memberships must sum to 1.0 (+/- "
                    f"{WEIGHT_SUM_TOLERANCE}); got {total:.6f}"
                )
            if not self.crosswalk_source or not self.crosswalk_vintage:
                raise ValueError("weighted ZIP resolution requires crosswalk provenance")
        if self.resolution_method == ResolutionMethod.UNRESOLVED and self.memberships:
            raise ValueError("unresolved identities cannot contain memberships")
        return self


class WeightedFeatureResult(BaseModel):
    """Result of applying the governed weighted ZIP aggregation formula."""

    model_config = ConfigDict(frozen=True)

    value: float | None
    covered_weight: float = Field(..., ge=0.0, le=1.0)
    missing_reason: str | None = None
    contributing_geo_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _missingness(self) -> "WeightedFeatureResult":
        if self.value is None and not self.missing_reason:
            raise ValueError("a missing weighted feature requires missing_reason")
        if self.value is not None and self.missing_reason is not None:
            raise ValueError("a present weighted feature cannot have missing_reason")
        return self


def resolve_zip_identity(
    input_zip: object,
    crosswalk: pd.DataFrame,
    *,
    cbsa_delineation_vintage: str,
    weight_basis: str = "residential_address_ratio",
    expected_crosswalk_vintage: str | None = None,
    weight_sum_tolerance: float = WEIGHT_SUM_TOLERANCE,
) -> GeographyIdentity:
    """Resolve a ZIP without discarding cross-county or cross-CBSA ambiguity.

    The dataframe must already be a governed local snapshot.  No network call
    occurs here. ``allocation_ratio`` is interpreted using the caller-declared
    ``weight_basis``; an authoritative HUD-USPS ingest should pass
    ``residential_address_ratio`` when the source column is ``RES_RATIO``.
    """
    normalized_zip = normalize_zip_code(input_zip)
    required = {
        "zip_code",
        "county_fips",
        "cbsa_code",
        "allocation_ratio",
        "source_name",
        "source_vintage",
    }
    missing = required.difference(crosswalk.columns)
    if missing:
        raise ValueError(f"crosswalk is missing required columns: {sorted(missing)}")

    work = crosswalk.copy()
    work["_zip"] = work["zip_code"].map(normalize_zip_code)
    rows = work.loc[work["_zip"] == normalized_zip].copy()
    if rows.empty:
        return GeographyIdentity(
            input_zip=str(input_zip),
            normalized_zip=normalized_zip,
            resolution_method=ResolutionMethod.UNRESOLVED,
            resolution_confidence=ResolutionConfidence.UNRESOLVED,
            warnings=("ZIP not found in the governed crosswalk snapshot.",),
        )

    vintages = tuple(sorted(rows["source_vintage"].dropna().astype(str).unique()))
    sources = tuple(sorted(rows["source_name"].dropna().astype(str).unique()))
    if len(vintages) != 1 or len(sources) != 1:
        raise ValueError("one ZIP resolution cannot mix crosswalk sources or vintages")
    if expected_crosswalk_vintage and vintages[0] != expected_crosswalk_vintage:
        raise ValueError(
            f"crosswalk vintage mismatch: expected {expected_crosswalk_vintage!r}, "
            f"found {vintages[0]!r}"
        )

    ratios = pd.to_numeric(rows["allocation_ratio"], errors="coerce")
    if ratios.isna().any() or (ratios < 0).any():
        raise ValueError("weighted ZIP memberships require nonnegative numeric weights")
    total = float(ratios.sum())
    if not isclose(total, 1.0, abs_tol=weight_sum_tolerance):
        raise ValueError(
            f"weighted ZIP memberships must sum to 1.0 (+/- "
            f"{weight_sum_tolerance}); got {total:.6f}"
        )

    memberships: list[WeightedGeographyMembership] = []
    for (_, row), weight in zip(rows.iterrows(), ratios):
        county_fips = _stable_code(row["county_fips"], 5, "county_fips")
        raw_cbsa = row["cbsa_code"]
        cbsa_code = (
            None
            if pd.isna(raw_cbsa) or str(raw_cbsa).strip() in {"", "99999"}
            else _stable_code(raw_cbsa, 5, "cbsa_code")
        )
        memberships.append(
            WeightedGeographyMembership(
                county_fips=county_fips,
                cbsa_code=cbsa_code,
                state_fips=county_fips[:2],
                weight=float(weight),
                weight_basis=weight_basis,
                crosswalk_source=sources[0],
                crosswalk_vintage=vintages[0],
                cbsa_delineation_vintage=(
                    cbsa_delineation_vintage if cbsa_code is not None else None
                ),
                county_name=_optional_text(row.get("county")),
                cbsa_name=_optional_text(row.get("cbsa_name")),
            )
        )

    memberships.sort(key=lambda item: (item.county_fips, item.cbsa_code or ""))
    membership_keys = {
        (item.county_fips, item.cbsa_code) for item in memberships
    }
    if len(membership_keys) != len(memberships):
        raise ValueError("crosswalk contains duplicate county/CBSA memberships")
    county_ids = {item.county_fips for item in memberships}
    cbsa_ids = {item.cbsa_code for item in memberships if item.cbsa_code}
    state_ids = {item.state_fips for item in memberships}
    warnings: list[str] = []
    if len(county_ids) > 1:
        warnings.append("ZIP has weighted membership in multiple counties.")
    if len(cbsa_ids) > 1:
        warnings.append("ZIP has weighted membership in multiple CBSAs.")

    return GeographyIdentity(
        input_zip=str(input_zip),
        normalized_zip=normalized_zip,
        county_fips=next(iter(county_ids)) if len(county_ids) == 1 else None,
        cbsa_code=next(iter(cbsa_ids)) if len(cbsa_ids) == 1 else None,
        cbsa_delineation_vintage=(
            cbsa_delineation_vintage if len(cbsa_ids) == 1 else None
        ),
        state_fips=next(iter(state_ids)) if len(state_ids) == 1 else None,
        resolution_method=ResolutionMethod.ZIP_WEIGHTED_CROSSWALK,
        resolution_confidence=ResolutionConfidence.WEIGHTED,
        crosswalk_source=sources[0],
        crosswalk_vintage=vintages[0],
        memberships=tuple(memberships),
        warnings=tuple(warnings),
    )


def weighted_zip_feature(
    identity: GeographyIdentity,
    values_by_geo_id: Mapping[str, float | None],
    *,
    geo_type: str,
    weight_sum_tolerance: float = WEIGHT_SUM_TOLERANCE,
) -> WeightedFeatureResult:
    """Compute ``sum(weight_zip_g * x_g)`` only when coverage is complete.

    Partial coverage remains missing.  The function never renormalizes a
    subset of memberships, because doing so would hide unresolved geography.
    """
    if geo_type not in {"county", "cbsa"}:
        raise ValueError("geo_type must be 'county' or 'cbsa'")
    if not identity.memberships:
        return WeightedFeatureResult(
            value=None,
            covered_weight=0.0,
            missing_reason="unresolved_geography",
        )

    contributions: list[tuple[float, float, str]] = []
    for membership in identity.memberships:
        geo_id = (
            membership.county_fips
            if geo_type == "county"
            else membership.cbsa_code
        )
        if geo_id is None:
            continue
        raw_value = values_by_geo_id.get(geo_id)
        if raw_value is None or pd.isna(raw_value):
            continue
        feature_value = float(raw_value)
        if not isfinite(feature_value):
            raise ValueError("weighted geographic feature values must be finite")
        contributions.append((membership.weight, feature_value, geo_id))

    covered_weight = sum(weight for weight, _, _ in contributions)
    if not isclose(covered_weight, 1.0, abs_tol=weight_sum_tolerance):
        return WeightedFeatureResult(
            value=None,
            covered_weight=covered_weight,
            missing_reason="unresolved_geography",
            contributing_geo_ids=tuple(sorted({item[2] for item in contributions})),
        )
    value = sum(weight * feature for weight, feature, _ in contributions)
    return WeightedFeatureResult(
        value=value,
        covered_weight=covered_weight,
        contributing_geo_ids=tuple(sorted({item[2] for item in contributions})),
    )


def _stable_code(value: object, length: int, field_name: str) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    text = text.zfill(length)
    if len(text) != length or not text.isdigit():
        raise ValueError(f"{field_name} must be a {length}-digit code")
    return text


def _optional_text(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None

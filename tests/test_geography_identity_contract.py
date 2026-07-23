from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.geo.identity import (
    GeographyIdentity,
    ResolutionConfidence,
    ResolutionMethod,
    resolve_zip_identity,
    weighted_zip_feature,
)


def _crosswalk() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "zip_code": "34224",
                "county": "Sarasota",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "cbsa_name": "North Port-Bradenton-Sarasota, FL",
                "allocation_ratio": 0.62,
                "source_name": "HUD-USPS ZIP-county snapshot",
                "source_vintage": "2025Q4",
            },
            {
                "zip_code": "34224",
                "county": "Charlotte",
                "county_fips": "12015",
                "cbsa_code": "39460",
                "cbsa_name": "Punta Gorda, FL",
                "allocation_ratio": 0.38,
                "source_name": "HUD-USPS ZIP-county snapshot",
                "source_vintage": "2025Q4",
            },
        ]
    )


def test_zip_resolution_preserves_cross_county_and_cbsa_ambiguity():
    identity = resolve_zip_identity(
        "34224",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
        expected_crosswalk_vintage="2025Q4",
    )

    assert identity.resolution_method == ResolutionMethod.ZIP_WEIGHTED_CROSSWALK
    assert identity.county_fips is None
    assert identity.cbsa_code is None
    assert [item.county_fips for item in identity.memberships] == ["12015", "12115"]
    assert sum(item.weight for item in identity.memberships) == pytest.approx(1.0)
    assert "multiple counties" in " ".join(identity.warnings)
    assert "multiple CBSAs" in " ".join(identity.warnings)


def test_weighted_zip_feature_uses_all_memberships_without_renormalizing():
    identity = resolve_zip_identity(
        "34224",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
    )

    result = weighted_zip_feature(
        identity, {"12115": 1.2, "12015": 0.8}, geo_type="county"
    )
    partial = weighted_zip_feature(
        identity, {"12115": 1.2}, geo_type="county"
    )

    assert result.value == pytest.approx(0.62 * 1.2 + 0.38 * 0.8)
    assert result.missing_reason is None
    assert partial.value is None
    assert partial.covered_weight == pytest.approx(0.62)
    assert partial.missing_reason == "unresolved_geography"


def test_missing_crosswalk_is_explicit_and_deterministic():
    first = resolve_zip_identity(
        "03301",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
    )
    second = resolve_zip_identity(
        "03301",
        _crosswalk(),
        cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
    )

    assert first == second
    assert first.resolution_method == ResolutionMethod.UNRESOLVED
    assert not first.memberships


def test_crosswalk_vintage_mismatch_is_rejected():
    with pytest.raises(ValueError, match="vintage mismatch"):
        resolve_zip_identity(
            "34224",
            _crosswalk(),
            cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
            expected_crosswalk_vintage="2024Q4",
        )


def test_invalid_code_and_bad_weights_are_rejected():
    invalid_code = _crosswalk()
    invalid_code.loc[0, "county_fips"] = "FL115"
    with pytest.raises(ValueError, match="county_fips"):
        resolve_zip_identity(
            "34224",
            invalid_code,
            cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
        )

    bad_weights = _crosswalk()
    bad_weights["allocation_ratio"] = [0.5, 0.4]
    with pytest.raises(ValueError, match="sum to 1.0"):
        resolve_zip_identity(
            "34224",
            bad_weights,
            cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
        )


def test_exact_property_identity_requires_stable_consistent_codes():
    identity = GeographyIdentity(
        input_zip="34293",
        normalized_zip="34293",
        parcel_id="parcel-123",
        latitude=27.1,
        longitude=-82.4,
        tract_geoid="12115002712",
        county_fips="12115",
        cbsa_code="35840",
        cbsa_delineation_vintage="OMB-23-01 (2023-07-21)",
        state_fips="12",
        resolution_method=ResolutionMethod.PROPERTY_GEOCODE,
        resolution_confidence=ResolutionConfidence.EXACT,
    )

    assert identity.county_fips == "12115"
    with pytest.raises(ValueError, match="tract_geoid"):
        GeographyIdentity(
            parcel_id="parcel-123",
            tract_geoid="12081000100",
            county_fips="12115",
            state_fips="12",
            resolution_method=ResolutionMethod.PROPERTY_GEOCODE,
            resolution_confidence=ResolutionConfidence.EXACT,
        )

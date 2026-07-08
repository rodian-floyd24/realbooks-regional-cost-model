"""Stage 5 acceptance tests (reliability loop §6 Stage 5).

Acceptance criteria encoded here:
- labor_cost_index and material_cost_index are built, sourced, provenance-stamped.
- Every other mechanism is either populated with a documented profile or explicitly
  marked unavailable — never backfilled with admin labels (assert: no mechanism
  column silently equals administrative location).
- permit_cost and permit_friction are distinct symbols; friction is not faked from cost.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from realbooks_cost_model.features import geography_mechanisms as s5

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")

# build_geography_mechanisms reads the gitignored OEWS labor index; without it
# every test in this module errors in the shared fixture (CI checkout).
pytestmark = pytest.mark.skipif(
    not Path(s5.OEWS_INDEX_PATH).exists(),
    reason="gitignored OEWS labor index not present (CI checkout)",
)


def _frame() -> pd.DataFrame:
    if CANONICAL_CSV.exists():
        return pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    return pd.DataFrame(
        {
            "amount": [100.0, 200.0, 300.0, 400.0],
            "service_category": ["hvac", "plumbing", "repairs_maintenance", "electrical"],
            "metro_area": ["North Port-Sarasota-Bradenton"] * 4,
            "county": ["Sarasota"] * 4,
            "zip_code": ["34293", "34243", "34275", "34293"],
            "transaction_date": pd.to_datetime(["2023-03-01", "2023-06-01", "2023-09-01", "2023-12-01"]),
            "state": "FL",
        }
    )


@pytest.fixture(scope="module")
def registry():
    return s5.build_geography_mechanisms(_frame())


# ---------------------------------------------------------------------------
# labor + material indices built, sourced, provenance-stamped
# ---------------------------------------------------------------------------
def test_labor_and_material_indices_built_and_sourced(registry):
    profiles = {p.name: p for p in registry.profiles}
    labor, material = profiles["labor_cost_index"], profiles["material_cost_index"]
    assert labor.build_status == s5.BUILT
    assert material.build_status in (s5.BUILT, s5.BUILT_PROVISIONAL)
    for p in (labor, material):
        assert p.source and "BLS" in p.source           # sourced
        assert p.freshness and p.freshness != "n/a"      # provenance/freshness stamped
        assert p.feature_column in registry.enriched.columns
        assert registry.enriched[p.feature_column].notna().all()


def test_labor_index_is_numeric_and_varies(registry):
    col = registry.enriched["labor_cost_index"]
    assert pd.api.types.is_numeric_dtype(col)
    assert col.nunique() > 1  # not a constant


# ---------------------------------------------------------------------------
# No mechanism silently equals administrative location
# ---------------------------------------------------------------------------
def test_no_built_mechanism_equals_admin_location(registry):
    s5.assert_no_mechanism_equals_admin_location(registry)  # must not raise


def test_labor_index_varies_within_county(registry):
    df = registry.enriched
    if "county" in df.columns:
        within = df.groupby("county")["labor_cost_index"].nunique()
        assert (within > 1).any()  # trade-driven variation, not a county relabel


def test_assertion_catches_admin_relabel(registry):
    # Tamper: make labor_cost_index a pure county relabel (constant within county).
    tampered = registry.enriched.copy()
    tampered["labor_cost_index"] = tampered["county"].map({"Sarasota": 1.0, "Charlotte": 1.1}).fillna(1.0)
    bad = s5.MechanismRegistry(enriched=tampered, profiles=registry.profiles, n_rows=registry.n_rows)
    with pytest.raises(AssertionError):
        s5.assert_no_mechanism_equals_admin_location(bad)


# ---------------------------------------------------------------------------
# permit_cost vs permit_friction are distinct; friction not faked from cost
# ---------------------------------------------------------------------------
def test_permit_cost_and_friction_are_distinct_symbols(registry):
    profiles = {p.name: p for p in registry.profiles}
    assert "permit_cost" in profiles and "permit_friction" in profiles
    assert profiles["permit_cost"].name != profiles["permit_friction"].name
    assert profiles["permit_friction"].build_status == s5.RESEARCH_ONLY
    # Friction carries no feature column (not fabricated from cost or anything else).
    assert profiles["permit_friction"].feature_column is None
    assert "never fabricated from" in profiles["permit_friction"].notes.lower() or \
           "never" in profiles["permit_friction"].notes.lower()


# ---------------------------------------------------------------------------
# Unavailable mechanisms explicitly marked, not faked
# ---------------------------------------------------------------------------
def test_unavailable_mechanisms_marked_not_backfilled(registry):
    profiles = {p.name: p for p in registry.profiles}
    for name in ("permit_cost", "property_site_access"):
        assert profiles[name].build_status == s5.UNAVAILABLE
        assert profiles[name].feature_column is None  # no fabricated column
    # administrative_location is present but flagged a weak proxy, not a mechanism.
    assert profiles["administrative_location"].build_status == s5.WEAK_PROXY


def test_every_mechanism_has_a_profile(registry):
    names = {p.name for p in registry.profiles}
    expected = {
        "labor_cost_index", "material_cost_index", "demand_pressure_index",
        "administrative_location", "permit_cost", "permit_friction", "property_site_access",
    }
    assert expected <= names
    # No profile is an empty scientific-looking stub: each has source + notes.
    for p in registry.profiles:
        assert p.source and p.notes


@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_frame_demand_pressure_resolves(registry):
    # Zillow ZHVI should resolve most K5 ZIPs (real sub-state variation).
    col = registry.enriched["demand_pressure_index"]
    assert col.notna().mean() > 0.9
    assert col.nunique() > 1

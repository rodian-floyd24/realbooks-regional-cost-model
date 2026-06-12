"""Additive geo-governance safety guards (Phase 0 of the geo-layer review).

These tests change no behavior. They prove:
1. The canonical resolver ignores non-pricing geography fields
   (``candidate_pricing_zone``, ``vendor_base_zip``, provider/listing fields).
2. Canonical/demo-facing modules do not import experimental geography code.
3. Stakeholder docs do not affirmatively overclaim pricing validation.
4. (Optional) Multi-county ZIPs are flagged as multi-county (diagnostic only).

Heavy imports (the resolver, crosswalks) are done lazily inside the tests that
need them, so the pure-Python guard tests run without pydantic/sklearn.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src" / "realbooks_cost_model"

EXPERIMENTAL_MODULE_MARKERS = ("geo.zone_design", "geo.clustering")


# ---------------------------------------------------------------------------
# 1. Resolver invariance to non-pricing geography fields
# ---------------------------------------------------------------------------
def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"zip_code": "34232", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.30, "longitude": -82.47},
            {"zip_code": "34233", "zone_id": "ZONE_A", "zone_name": "Central", "county_fips": "12115", "county_name": "Sarasota County", "cbsa_code": "35840", "cbsa_name": "North Port-Sarasota", "state": "FL", "latitude": 27.29, "longitude": -82.47},
        ]
    )


def _rows(n: int = 12, zip_code: str = "34232", service: str = "painting") -> list[dict]:
    return [{"service_category": service, "zip_code": zip_code, "observed_cost": 120.0 + i} for i in range(n)]


_PRICING_KEYS = (
    "final_estimate", "local_estimate", "baseline_estimate", "selected_geo_level",
    "selected_geo_id", "support_count", "credibility_weight", "confidence", "credibility_label",
)


def test_candidate_pricing_zone_and_vendor_base_zip_do_not_change_pricing():
    from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location

    base_tx = pd.DataFrame(_rows(n=12))
    enriched = base_tx.copy()
    # Non-pricing fields that must never influence the canonical estimate.
    enriched["candidate_pricing_zone"] = "CAND_EXPERIMENTAL_X"
    enriched["vendor_base_zip"] = "99999"
    enriched["provider_entity_id"] = "provider_1"
    enriched["provider_geo_confidence_score"] = 0.1
    enriched["property_address"] = "redacted"

    geo = _geo_reference()
    base = resolve_price_for_location("painting", "34232", base_tx, geo)
    other = resolve_price_for_location("painting", "34232", enriched, geo)

    for key in _PRICING_KEYS:
        assert base.get(key) == other.get(key), f"{key} changed: {base.get(key)} != {other.get(key)}"


def test_provider_geo_support_does_not_change_pricing():
    from realbooks_cost_model.pricing.geographic_pricing_resolution import resolve_price_for_location

    tx = pd.DataFrame(_rows(n=12))
    geo = _geo_reference()
    provider = pd.DataFrame([{"provider_entity_id": "p1", "provider_geo_confidence_score": 0.0, "provider_geo_risk_score": 1.0}])
    base = resolve_price_for_location("painting", "34232", tx, geo)
    other = resolve_price_for_location("painting", "34232", tx, geo, provider_geo_support=provider)
    for key in _PRICING_KEYS:
        assert base.get(key) == other.get(key)


# ---------------------------------------------------------------------------
# 2. Static import guard: canonical/demo paths must not import experimental geo
# ---------------------------------------------------------------------------
def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.add(node.module)
    return modules


def _canonical_demo_python_files() -> list[Path]:
    targets: list[Path] = []
    for sub in ("pricing", "models"):
        targets += list((SRC / sub).rglob("*.py"))
    targets += list((REPO_ROOT / "app").rglob("*.py"))
    streamlit = REPO_ROOT / "streamlit_app.py"
    if streamlit.exists():
        targets.append(streamlit)
    targets += list((REPO_ROOT / "scripts").glob("demo*.py"))
    return targets


def test_canonical_and_demo_modules_do_not_import_experimental_geo():
    offenders: list[str] = []
    for path in _canonical_demo_python_files():
        for module in _imported_modules(path):
            if any(marker in module for marker in EXPERIMENTAL_MODULE_MARKERS):
                offenders.append(f"{path.relative_to(REPO_ROOT)} imports {module}")
    assert not offenders, "Experimental geo imported by canonical/demo path:\n" + "\n".join(offenders)


# ---------------------------------------------------------------------------
# 3. Stakeholder docs must not affirmatively overclaim pricing validation
# ---------------------------------------------------------------------------
# Only unambiguous AFFIRMATIVE overclaims are banned (these do not appear in
# careful negated text such as "not validated pricing zones").
_BANNED_AFFIRMATIVE_PHRASES = (
    "production geographic model",
    "official pricing zone",
    "candidate c is validated",
    "candidate c is canonical",
    "regional zones are validated",
)


def _stakeholder_markdown() -> list[Path]:
    files: list[Path] = []
    for sub in ("docs", "reports"):
        d = REPO_ROOT / sub
        if d.exists():
            files += list(d.rglob("*.md"))
    return files


def test_no_affirmative_pricing_validation_overclaims_in_docs():
    offenders: list[str] = []
    for path in _stakeholder_markdown():
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for phrase in _BANNED_AFFIRMATIVE_PHRASES:
            if phrase in text:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: '{phrase}'")
    assert not offenders, "Affirmative pricing-validation overclaim found:\n" + "\n".join(offenders)


def test_readme_has_geography_terminology_banner():
    readme = REPO_ROOT / "README.md"
    assert readme.exists()
    text = readme.read_text(encoding="utf-8", errors="ignore").lower()
    assert "administrative crosswalk consistency is not pricing validation" in text


# ---------------------------------------------------------------------------
# 4. Optional: multi-county ZIP diagnostic (does not become pricing validation)
# ---------------------------------------------------------------------------
def test_known_multi_county_zips_are_flagged_multi_county():
    from realbooks_cost_model.geo.geo_crosswalks import built_in_k5_zip_crosswalk, summarize_zip_crosswalk

    summary = summarize_zip_crosswalk(built_in_k5_zip_crosswalk())
    for zip_code in ("34243", "34224"):
        row = summary[summary["zip_code"] == zip_code]
        assert not row.empty, f"{zip_code} missing from crosswalk"
        assert bool(row.iloc[0]["is_multi_county_zip"]), f"{zip_code} should be multi-county"

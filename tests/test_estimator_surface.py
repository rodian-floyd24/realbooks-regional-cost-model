from pathlib import Path
import re

import pandas as pd

import realbooks_cost_model
from realbooks_cost_model.pricing import resolve_price_for_location
from realbooks_cost_model.pricing import credibility as pricing_credibility
from realbooks_cost_model.pricing import geographic_pricing_resolution as gpr


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_public_api_points_to_canonical_resolver():
    assert resolve_price_for_location is gpr.resolve_price_for_location
    assert realbooks_cost_model.resolve_price_for_location is gpr.resolve_price_for_location


def test_canonical_resolver_payload_keeps_auditable_fields():
    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())

    assert result["selected_geo_level"] == "zip"
    assert "fallback_trace" in result
    assert "credibility_label" in result
    assert "warnings" in result
    assert "credibility_breakdown" in result
    assert result["metadata"]["provider_geo_ignored"] is True


def test_resolver_uses_pricing_credibility_path(monkeypatch):
    calls = []

    def wrapped(support_count, min_support, cost_cv=None, recency_days=None):
        calls.append((support_count, min_support, cost_cv, recency_days))
        return pricing_credibility.compute_credibility_weight(
            support_count, min_support, cost_cv, recency_days
        )

    monkeypatch.setattr(gpr, "compute_credibility_weight", wrapped)

    result = resolve_price_for_location("painting", "34232", pd.DataFrame(_rows(n=12)), _geo_reference())

    assert calls
    assert result["selected_geo_level"] == "zip"
    assert result["credibility_weight"] == 0
    assert result["credibility_breakdown"]["research_credibility_weight"] == (
        pricing_credibility.compute_credibility_weight(12, 10)
    )


def test_seed_rows_do_not_count_as_live_support():
    transactions = pd.DataFrame(
        [
            *_rows(n=9, source_type="live_transaction"),
            *_rows(n=20, cost=1000.0, source_type="seed"),
        ]
    )

    result = resolve_price_for_location("painting", "34232", transactions, _geo_reference())

    assert result["selected_geo_level"] == "service_category_baseline"
    assert result["support_count"] == 9
    assert all(step.get("geo_level") != "zip" or step.get("decision") != "accepted" for step in result["fallback_trace"])


def test_canonical_resolver_has_no_legacy_modeling_leakage():
    source = (PROJECT_ROOT / "src/realbooks_cost_model/pricing/geographic_pricing_resolution.py").read_text(
        encoding="utf-8"
    )

    assert "modeling.credibility" not in source
    assert "GroupedMedianEstimator" not in source


def test_estimator_surface_docs_do_not_call_k5_baseline_canonical():
    offenders = []
    for path in _text_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"canonical\s+K5\s+MVP\s+estimator", text, flags=re.IGNORECASE):
            offenders.append(path.relative_to(PROJECT_ROOT).as_posix())

    assert offenders == []


def test_candidate_c_is_not_described_as_canonical():
    offenders = []
    for path in _text_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in (
            r"candidate c\s+is\s+canonical",
            r"candidate c\s+is\s+our\s+pricing\s+map",
            r"candidate c\s+is\s+the\s+pricing\s+map",
            r"canonical\s+candidate c",
        ):
            if re.search(pattern, text, flags=re.IGNORECASE):
                offenders.append(path.relative_to(PROJECT_ROOT).as_posix())
                break

    assert offenders == []


def test_seed_records_are_not_called_live_observations():
    offenders = []
    for path in _text_files():
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        if "seed records are live observations" in text or "seed records count as live" in text:
            offenders.append(path.relative_to(PROJECT_ROOT).as_posix())

    assert offenders == []


def _text_files() -> list[Path]:
    roots = [
        PROJECT_ROOT / "README.md",
        PROJECT_ROOT / "docs",
        PROJECT_ROOT / "src",
        PROJECT_ROOT / "scripts",
        PROJECT_ROOT / "app",
        PROJECT_ROOT / "examples",
    ]
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
            continue
        if not root.exists():
            continue
        files.extend(path for path in root.rglob("*") if path.suffix in {".py", ".md"})
    return files


def _geo_reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "zip_code": "34232",
                "zone_id": "ZONE_A",
                "county_fips": "12115",
                "cbsa_code": "35840",
                "state": "FL",
                "latitude": 27.30,
                "longitude": -82.47,
            }
        ]
    )


def _rows(n: int, cost: float = 120.0, source_type: str = "live_transaction") -> list[dict[str, object]]:
    return [
        {
            "service_category": "painting",
            "zip_code": "34232",
            "observed_cost": cost + idx,
            "source_type": source_type,
        }
        for idx in range(n)
    ]

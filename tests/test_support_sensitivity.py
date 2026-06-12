"""Tests for the k / min-support sensitivity analysis."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import support_sensitivity as ss
from realbooks_cost_model.evaluation import statistical_validation as sv


def _synthetic_transactions(seed=11) -> pd.DataFrame:
    rng = np.random.RandomState(seed)
    rows = []
    zips = ["34232", "34233", "34234"]
    for i in range(180):
        category = ["painting", "plumbing", "hvac"][i % 3]
        base = {"painting": 400.0, "plumbing": 600.0, "hvac": 900.0}[category]
        rows.append({
            "amount": round(base * (0.7 + 0.6 * rng.rand()), 2),
            "service_category": category,
            "state": "FL",
            "county": "Sarasota",
            "zip_code": zips[i % 3],
        })
    return pd.DataFrame(rows).astype({"zip_code": "string"})


@pytest.fixture(scope="module")
def result() -> ss.SensitivityResult:
    config = ss.SensitivityConfig(n_splits=5, n_bootstrap=100)
    return ss.run_support_sensitivity(_synthetic_transactions(), config)


def test_all_k_min_support_combinations_run(result):
    combos = set(zip(result.summary["k"], result.summary["min_support"]))
    expected = {(k, m) for k in ss.DEFAULT_K_VALUES for m in ss.DEFAULT_MIN_SUPPORT_VALUES}
    assert combos == expected
    assert len(result.summary) == 9


def test_summary_table_includes_required_columns(result):
    required = {"k", "min_support", "mae_category_baseline", "mae_geographic_fallback",
                "mae_credibility_weighted", "geo_coverage_pct",
                "credibility_beats_baseline", "geography_beats_baseline"}
    assert required <= set(result.summary.columns)
    assert result.summary["mae_credibility_weighted"].notna().all()


def test_fallback_distribution_covers_every_setting_and_sums_to_100(result):
    for (k, m), segment in result.fallback_distribution.groupby(["k", "min_support"]):
        assert segment["share_pct"].sum() == pytest.approx(100.0, abs=0.01), (k, m)


def test_credibility_distribution_covers_every_setting(result):
    for (_k, _m), segment in result.credibility_distribution.groupby(["k", "min_support"]):
        assert set(segment["credibility_label"]) == set(ss.CREDIBILITY_LABELS)
        assert segment["share_pct"].sum() == pytest.approx(100.0, abs=0.01)


def test_higher_min_support_never_increases_geo_coverage(result):
    """With a fixed k, raising min-support can only keep or shrink coverage."""
    for k, segment in result.summary.groupby("k"):
        ordered = segment.sort_values("min_support")["geo_coverage_pct"].to_numpy()
        assert all(ordered[i] >= ordered[i + 1] - 1e-9 for i in range(len(ordered) - 1))


def test_larger_k_shrinks_average_credibility_weight(result):
    for m, segment in result.summary.groupby("min_support"):
        ordered = segment.sort_values("k")["avg_credibility_weight"].to_numpy()
        assert all(ordered[i] >= ordered[i + 1] - 1e-9 for i in range(len(ordered) - 1))


def test_results_deterministic_with_fixed_seed():
    config = ss.SensitivityConfig(k_values=(10, 25), min_support_values=(5,), n_splits=3, n_bootstrap=50)
    df = _synthetic_transactions()
    first = ss.run_support_sensitivity(df, config)
    second = ss.run_support_sensitivity(df, config)
    pd.testing.assert_frame_equal(first.summary, second.summary)


def test_credibility_label_matches_resolver_buckets():
    assert ss.credibility_label(0.7, 30) == "high"
    assert ss.credibility_label(0.7, 10) == "medium"  # high weight, thin support
    assert ss.credibility_label(0.4, 5) == "medium"
    assert ss.credibility_label(0.1, 2) == "low"
    assert ss.credibility_label(0.0, 0) == "none"


def test_stability_summary_logic():
    stable_negative = pd.DataFrame({
        "credibility_beats_baseline": [False] * 4,
        "geography_beats_baseline": [False] * 4,
    })
    stable, conclusion = ss.summarize_stability(stable_negative)
    assert stable and "STABLE NEGATIVE" in conclusion

    fragile = pd.DataFrame({
        "credibility_beats_baseline": [True, False, False, False],
        "geography_beats_baseline": [False] * 4,
    })
    stable, conclusion = ss.summarize_stability(fragile)
    assert not stable and "FRAGILE" in conclusion


# ---------------------------------------------------------------------------
# Guardrails: no setting promotes Candidate C or any zone
# ---------------------------------------------------------------------------
def test_no_setting_promotes_candidate_c_or_any_zone(result, tmp_path):
    for frame in (result.summary, result.fallback_distribution, result.credibility_distribution):
        text = frame.to_csv().lower()
        assert "canonical_validated" not in text
        assert "promoted" not in text
    summary_path = ss.write_sensitivity_summary(result, tmp_path)
    text = summary_path.read_text().lower()
    assert "candidate c" in text  # the guardrail statement is present
    assert "experimental" in text or "non-canonical" in text
    assert "canonical_validated" not in text


def test_resolver_per_level_thresholds_documented_and_unchanged():
    """The sweep documents the resolver's per-level thresholds and must match
    the resolver's actual defaults (which this analysis never modifies)."""
    from realbooks_cost_model.pricing.geographic_pricing_resolution import (
        DEFAULT_MIN_SUPPORT_CONFIG,
    )

    for level, value in ss.RESOLVER_PER_LEVEL_THRESHOLDS.items():
        assert DEFAULT_MIN_SUPPORT_CONFIG[level] == value
    # The canonical defaults themselves are what they have always been.
    assert DEFAULT_MIN_SUPPORT_CONFIG == {
        "zip": 10, "nearest_zip": 10, "zone": 15, "county": 20,
        "cbsa": 25, "state": 30, "max_distance_miles": 25.0,
    }


def test_sensitivity_module_does_not_import_resolver():
    import realbooks_cost_model.evaluation.support_sensitivity as module

    source = open(module.__file__, encoding="utf-8").read()
    assert "from realbooks_cost_model.pricing" not in source
    assert "import realbooks_cost_model.pricing" not in source
    assert "zone_promotion" not in source

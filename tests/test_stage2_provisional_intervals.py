"""Stage 2 acceptance tests (reliability loop §6 Stage 2).

Acceptance criteria encoded here:
- Global empirical coverage within tolerance of nominal on held-out data.
- Coverage reported by scope_tier and by job_size (exposed, not hidden).
- Output and artifact both carry the `provisional_marginal` label; nothing is
  described as conditionally reliable.
- Calibration artifact emitted with all §5 fields populated.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.modeling import calibration_artifact as ca
from realbooks_cost_model.modeling import provisional_intervals as s2

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


def _synthetic(n: int = 600) -> pd.DataFrame:
    rng = np.random.RandomState(1)
    cats = rng.choice(["repairs", "landscaping", "hvac"], size=n)
    base = {"repairs": 300, "landscaping": 500, "hvac": 1200}
    amount = np.array([base[c] for c in cats]) * rng.lognormal(0, 0.4, n)
    return pd.DataFrame(
        {
            "amount": amount,
            "service_category": cats,
            "property_id": [f"prop_{i % 14}" for i in range(n)],
            "vendor_id": [f"vendor_{i % 20}" for i in range(n)],
            "canonical_event_date": pd.to_datetime("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
            "zip_code": "34293",
            "state": "FL",
        }
    )


# ---------------------------------------------------------------------------
# Marginal coverage
# ---------------------------------------------------------------------------
def test_global_coverage_within_tolerance():
    res = s2.run_stage2(_synthetic())
    assert res.within_tolerance, (res.overall_coverage, res.coverage_level)


def test_conformal_quantile_marginal_property():
    # Split conformal must achieve >= nominal coverage marginally on exchangeable data.
    rng = np.random.RandomState(0)
    resid = rng.normal(0, 100, 500)
    q = s2.conformal_quantile(resid, 0.90)
    new = rng.normal(0, 100, 5000)
    covered = np.mean(np.abs(new) <= q)
    assert covered >= 0.86  # ~0.90 with sampling slack


# ---------------------------------------------------------------------------
# Coverage broken down by scope_tier and job_size
# ---------------------------------------------------------------------------
def test_coverage_reported_by_scope_tier_and_job_size():
    res = s2.run_stage2(_synthetic())
    assert "scope_tier" in res.by_scope_tier.columns
    assert "coverage" in res.by_scope_tier.columns
    assert "job_size" in res.by_job_size.columns
    assert set(res.by_job_size["job_size"]) <= set(("small", "medium", "large"))
    # Both breakdowns must actually contain rows (exposed, not empty).
    assert len(res.by_scope_tier) >= 1 and len(res.by_job_size) >= 1


# ---------------------------------------------------------------------------
# Labeling — provisional_marginal everywhere; not conditionally reliable
# ---------------------------------------------------------------------------
def test_every_interval_row_labeled_provisional_marginal():
    res = s2.run_stage2(_synthetic())
    assert (res.test_with_intervals["interval_label"] == "provisional_marginal").all()
    assert res.artifact.label == "provisional_marginal"


def test_warning_states_not_conditionally_reliable():
    res = s2.run_stage2(_synthetic())
    assert any("NOT conditionally reliable" in w for w in res.warnings)


def test_lower_bound_never_negative():
    res = s2.run_stage2(_synthetic())
    assert (res.test_with_intervals["interval_lower"] >= 0).all()


# ---------------------------------------------------------------------------
# §5 calibration artifact
# ---------------------------------------------------------------------------
def test_artifact_has_all_section5_fields():
    res = s2.run_stage2(_synthetic())
    ca.assert_all_section5_fields_present(res.artifact)  # raises if any missing
    d = res.artifact.to_dict()
    assert d["grouping_strategy"] == "global"
    assert d["coverage_level"] == 0.90
    assert d["n_calibration_rows"] > 0
    assert d["exchangeability_flag"] in ca.VALID_FLAGS
    assert d["fallback_action"]


def test_artifact_rejects_invalid_fields():
    kwargs = dict(
        calibration_window_start="2023-01-01", calibration_window_end="2023-12-31",
        n_calibration_rows=100, coverage_level=0.90, model_version="m", feature_version="f",
        recent_vs_historical_coverage_delta=0.0, exchangeability_flag="PASS",
        fallback_action="widen",
    )
    with pytest.raises(ValueError):
        ca.CalibrationArtifact(grouping_strategy="not_a_strategy", **kwargs)
    with pytest.raises(ValueError):
        ca.CalibrationArtifact(grouping_strategy="global", **{**kwargs, "exchangeability_flag": "MAYBE"})
    with pytest.raises(ValueError):
        ca.CalibrationArtifact(grouping_strategy="global", **{**kwargs, "coverage_level": 1.5})


def test_exchangeability_classification_boundaries():
    assert ca.classify_exchangeability(0.0) == ca.FLAG_PASS
    assert ca.classify_exchangeability(0.12) == ca.FLAG_WARN
    assert ca.classify_exchangeability(0.25) == ca.FLAG_FAIL
    assert ca.classify_exchangeability(None) == ca.FLAG_WARN  # absence != stability


def test_fail_artifact_does_not_serve_silently():
    art = ca.CalibrationArtifact(
        calibration_window_start=None, calibration_window_end=None, n_calibration_rows=10,
        grouping_strategy="global", coverage_level=0.90, model_version="m", feature_version="f",
        recent_vs_historical_coverage_delta=0.3, exchangeability_flag=ca.FLAG_FAIL,
        fallback_action="route_to_human",
    )
    assert art.serves_silently is False


# ---------------------------------------------------------------------------
# Reproducibility + real frame
# ---------------------------------------------------------------------------
def test_reproducible():
    df = _synthetic()
    a, b = s2.run_stage2(df), s2.run_stage2(df)
    assert a.overall_coverage == b.overall_coverage
    pd.testing.assert_frame_equal(a.by_job_size, b.by_job_size)


@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_frame_coverage_and_blunt_signature():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    res = s2.run_stage2(df)
    assert res.within_tolerance
    # Blunt-instrument signature: small jobs over-covered vs large jobs.
    by = res.by_job_size.set_index("job_size")["coverage"]
    assert by["small"] >= by["large"]

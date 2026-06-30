"""Stage 3 acceptance tests (reliability loop §6 Stage 3).

Acceptance criteria encoded here:
- Promotion is per-scope AND per-job_size coverage (not just global); a grouping
  level is used only where its mass gate passed; under-mass cells pool upward.
- exchangeability_flag computed from the recent-vs-historical delta; a FAIL fires
  and logs the fallback (verified by an injected synthetic price-regime shift).
- No calibration window is narrowed below the mass its grouping requires (joint gate).
- A promotion-gating coverage regression vs a frozen historical holdout exists.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.data import stage0_governance as gov
from realbooks_cost_model.modeling import calibration_artifact as ca
from realbooks_cost_model.modeling import conditional_intervals as s3

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


def _synthetic(n: int = 1200, recent_shift: float = 1.0) -> pd.DataFrame:
    """A year of data; the latest 25% by date can be cost-shifted (regime shift)."""
    rng = np.random.RandomState(7)
    dates = pd.to_datetime("2023-01-01") + pd.to_timedelta(np.sort(rng.randint(0, 360, n)), unit="D")
    cats = rng.choice(["repairs", "landscaping", "hvac", "plumbing"], size=n, p=[0.5, 0.25, 0.15, 0.10])
    base = {"repairs": 300, "landscaping": 500, "hvac": 1200, "plumbing": 800}
    amount = np.array([base[c] for c in cats]) * rng.lognormal(0, 0.35, n)
    df = pd.DataFrame(
        {
            "amount": amount,
            "service_category": cats,
            "property_id": [f"prop_{i % 16}" for i in range(n)],
            "vendor_id": [f"vendor_{i % 24}" for i in range(n)],
            "canonical_event_date": dates,
            "zip_code": "34293",
            "state": "FL",
        }
    )
    if recent_shift != 1.0:
        cutoff = df["canonical_event_date"].quantile(0.75)
        df.loc[df["canonical_event_date"] > cutoff, "amount"] *= recent_shift
    return df


# ---------------------------------------------------------------------------
# Mass-gated descent + pooling
# ---------------------------------------------------------------------------
def test_under_mass_cells_pool_upward():
    res = s3.run_stage3(_synthetic())
    # Every fitted conditional cell cleared the gate; thin cells are absent (pooled).
    for (level, key), info in res.model.widths.items():
        assert info.n >= gov.CALIBRATION_MASS_GATE
    # interval_level documents the level actually used per row.
    levels = set(res.model.predict_intervals(s3._prepare(_synthetic()))["interval_level"])
    assert levels <= set(s3.HIERARCHY)


def test_region_level_never_built():
    res = s3.run_stage3(_synthetic())
    assert all(level != "scope_x_region" for (level, _k) in res.model.widths)
    assert "scope_x_region" not in s3.HIERARCHY
    assert gov.REGION_CONDITIONAL_COVERAGE_ENABLED is False


# ---------------------------------------------------------------------------
# Joint mass gate
# ---------------------------------------------------------------------------
def test_joint_mass_gate_holds():
    res = s3.run_stage3(_synthetic())
    res.model.assert_joint_mass_gate()  # raises if any used cell < gate in-window
    # A rolling global window that dropped below the gate would have been rejected.
    g = res.model.widths[(s3.LEVEL_GLOBAL, ("__global__",))]
    assert g.n >= gov.CALIBRATION_MASS_GATE


def test_joint_gate_detects_violation():
    res = s3.run_stage3(_synthetic())
    res.model.widths[("scope_tier", ("tampered",))] = s3.WidthInfo(
        width=10.0, n=3, window_start=None, window_end=None, window_policy="rolling"
    )
    with pytest.raises(AssertionError):
        res.model.assert_joint_mass_gate()


# ---------------------------------------------------------------------------
# Drift -> fallback (load-bearing)
# ---------------------------------------------------------------------------
def test_synthetic_regime_shift_fires_fallback():
    res = s3.run_stage3(_synthetic(recent_shift=3.0))
    assert res.artifact.exchangeability_flag == ca.FLAG_FAIL
    assert res.drift.fallback_fired is True
    assert res.artifact.serves_silently is False
    assert res.model.widened is True
    assert any("DRIFT FALLBACK FIRED" in w for w in res.warnings)


def test_no_regime_shift_flag_pass_no_fallback():
    res = s3.run_stage3(_synthetic(recent_shift=1.0))
    assert res.artifact.exchangeability_flag == ca.FLAG_PASS
    assert res.drift.fallback_fired is False
    assert res.model.widened is False


def test_exchangeability_delta_drives_flag():
    delta, flag = s3.assess_exchangeability(recent_coverage=0.60, historical_coverage=0.90)
    assert flag == ca.FLAG_FAIL and delta == pytest.approx(-0.30)
    delta, flag = s3.assess_exchangeability(0.88, 0.90)
    assert flag == ca.FLAG_PASS


# ---------------------------------------------------------------------------
# Promotion gate (coverage regression + per-scope/per-size)
# ---------------------------------------------------------------------------
def _cov_frame(col, names, covs, ns):
    return pd.DataFrame({col: names, "coverage": covs, "n": ns})


def test_promotion_requires_per_scope_and_per_size_not_just_global():
    good_scope = _cov_frame("scope_tier", ["a", "b"], [0.90, 0.88], [40, 50])
    bad_scope = _cov_frame("scope_tier", ["a", "b"], [0.90, 0.50], [40, 50])
    good_size = _cov_frame("job_size", ["small", "large"], [0.91, 0.89], [60, 40])
    # global ok + all cells ok -> promotable
    ok = s3.evaluate_promotion(0.90, good_scope, good_size, 0.90)
    assert ok.promotable is True
    # global ok but one scope under-covers -> NOT promotable
    bad = s3.evaluate_promotion(0.90, bad_scope, good_size, 0.90)
    assert bad.promotable is False and any("under-covers" in r for r in bad.reasons)


def test_promotion_rejects_holdout_coverage_regression():
    good = _cov_frame("scope_tier", ["a"], [0.90], [40])
    size = _cov_frame("job_size", ["small"], [0.90], [40])
    decision = s3.evaluate_promotion(0.70, good, size, 0.90)  # holdout well below floor
    assert decision.promotable is False
    assert any("coverage regression" in r for r in decision.reasons)


def test_thin_cells_not_judged_for_promotion():
    # A cell below MIN_CELL_TEST_N must not block promotion even if it under-covers.
    thin_bad = _cov_frame("scope_tier", ["x"], [0.0], [s3.MIN_CELL_TEST_N - 1])
    size = _cov_frame("job_size", ["small"], [0.90], [40])
    assert s3.evaluate_promotion(0.90, thin_bad, size, 0.90).promotable is True


# ---------------------------------------------------------------------------
# Artifact + reproducibility + real frame
# ---------------------------------------------------------------------------
def test_artifact_section5_and_grouping_strategy():
    res = s3.run_stage3(_synthetic())
    ca.assert_all_section5_fields_present(res.artifact)
    assert res.artifact.grouping_strategy in ca.VALID_GROUPING_STRATEGIES
    assert res.artifact.grouping_strategy != "scope_x_region"


def test_reproducible():
    df = _synthetic()
    a, b = s3.run_stage3(df), s3.run_stage3(df)
    assert a.overall_coverage == b.overall_coverage
    assert a.artifact.grouping_strategy == b.artifact.grouping_strategy


@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_frame_runs_and_pools():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    res = s3.run_stage3(df)
    res.model.assert_joint_mass_gate()
    # At least the global cell exists; some scopes pool upward on this thin book.
    assert (s3.LEVEL_GLOBAL, ("__global__",)) in res.model.widths
    assert any("pooled upward to global" in w for w in res.warnings)

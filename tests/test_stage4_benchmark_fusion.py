"""Stage 4 acceptance tests (reliability loop §6 Stage 4).

Acceptance criteria encoded here:
- No `source_type = benchmark` (or prior) row enters the observed-training set (§3.5).
- Benchmark influence degrades gracefully with internal mass (fixture).
- Internal-minus-benchmark residual series is emitted per scope.
- Removing benchmarks entirely still yields a runnable model.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.modeling import benchmark_fusion as s4

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


def _internal(n: int = 600) -> pd.DataFrame:
    rng = np.random.RandomState(3)
    cats = rng.choice(["repairs", "hvac"], size=n, p=[0.85, 0.15])
    base = {"repairs": 300, "hvac": 1200}
    return pd.DataFrame(
        {
            "amount": np.array([base[c] for c in cats]) * rng.lognormal(0, 0.3, n),
            "service_category": cats,
            "state": "FL",
        }
    )


# ---------------------------------------------------------------------------
# §3.5 — no benchmark row in the training set
# ---------------------------------------------------------------------------
def test_no_benchmark_in_training_passes_on_clean_frame():
    s4.assert_no_benchmark_in_training(_internal())  # must not raise


def test_benchmark_row_in_training_is_rejected():
    df = _internal()
    df["evidence_role"] = "live_observation"
    df.loc[0, "evidence_role"] = "external_seed_prior"  # a benchmark sneaks in
    with pytest.raises(ValueError, match="benchmark"):
        s4.assert_no_benchmark_in_training(df)


def test_load_refuses_training_eligible_benchmarks(tmp_path):
    bad = tmp_path / "seed.csv"
    pd.DataFrame(
        {"taxonomy_category": ["hvac"], "value": [2000.0], "eligible_for_training_truth": [True]}
    ).to_csv(bad, index=False)
    with pytest.raises(ValueError, match="training"):
        s4.load_benchmark_priors(bad)


# ---------------------------------------------------------------------------
# Benchmark influence degrades with internal mass
# ---------------------------------------------------------------------------
def test_benchmark_pull_shrinks_as_internal_mass_grows():
    priors = s4.BenchmarkPriors(per_scope={"x": 2000.0}, global_prior=2000.0)
    thin = s4.fuse_estimate(internal_estimate=500.0, internal_n=2, scope="x", priors=priors)
    thick = s4.fuse_estimate(internal_estimate=500.0, internal_n=1000, scope="x", priors=priors)
    assert thin.weight_internal < thick.weight_internal
    # Thin cell is pulled toward the benchmark; thick cell sits much nearer internal.
    assert abs(thin.point - 500.0) > abs(thick.point - 500.0)
    assert abs(thick.point - 500.0) < abs(thick.point - 2000.0)  # nearer internal than benchmark


def test_fuse_monotonic_in_mass():
    priors = s4.BenchmarkPriors(per_scope={"x": 3000.0}, global_prior=3000.0)
    weights = [s4.fuse_estimate(400.0, n, "x", priors).weight_internal for n in (1, 10, 100, 1000)]
    assert weights == sorted(weights)  # non-decreasing in internal mass


def test_real_frame_high_mass_scope_barely_pulled():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str}) if CANONICAL_CSV.exists() else _internal()
    res = s4.run_stage4(df)
    fused = res.fused_by_scope.set_index("scope_tier")
    if "repairs_maintenance" in fused.index:
        assert fused.loc["repairs_maintenance", "weight_internal"] > 0.9


# ---------------------------------------------------------------------------
# Reconciliation residual series
# ---------------------------------------------------------------------------
def test_residual_series_emitted_per_scope():
    res = s4.run_stage4(_internal())
    r = res.residuals
    assert {"scope_tier", "internal_median", "benchmark_prior", "internal_minus_benchmark", "reconciliation_flag"} <= set(r.columns)
    assert len(r) == res.fused_by_scope["scope_tier"].nunique()


def test_scale_mismatch_flagged():
    internal = {"pool_service": (110.0, 9)}
    priors = s4.BenchmarkPriors(per_scope={"pool_service": 41400.0}, global_prior=2000.0)
    r = s4.internal_minus_benchmark_residuals(internal, priors)
    assert r.iloc[0]["reconciliation_flag"] == "review_scale_mismatch"


# ---------------------------------------------------------------------------
# Removing benchmarks still yields a runnable model
# ---------------------------------------------------------------------------
def test_model_runs_with_benchmarks_removed():
    res = s4.run_stage4(_internal(), benchmark_path=None)
    assert res.benchmarks_used is False
    # Fusion reduces to the internal estimate.
    assert (res.fused_by_scope["fused_estimate"] == res.fused_by_scope["internal_estimate"]).all()
    assert (res.fused_by_scope["benchmark_pull"] == 0.0).all()
    assert any("Benchmarks REMOVED" in w for w in res.warnings)


def test_fuse_internal_only_when_priors_none():
    out = s4.fuse_estimate(500.0, 10, "x", priors=None)
    assert out.source == "internal_only" and out.point == 500.0 and out.weight_internal == 1.0


def test_unseen_scope_falls_back_to_benchmark():
    priors = s4.BenchmarkPriors(per_scope={}, global_prior=2000.0)
    out = s4.fuse_estimate(internal_estimate=None, internal_n=0, scope="brand_new", priors=priors)
    assert out.source == "benchmark_fallback" and out.point == 2000.0


@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_frame_runs():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    res = s4.run_stage4(df)
    assert res.benchmarks_used is True and res.n_rows == 1202
    assert len(res.residuals) == 17  # 17 K5 service categories

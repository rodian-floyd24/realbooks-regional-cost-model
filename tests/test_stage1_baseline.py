"""Stage 1 acceptance tests (reliability loop §6 Stage 1).

Acceptance criteria encoded here:
- All accepted grouped/temporal splits implemented; no group spans a split.
- Project-held-out is NOT run (data limitation), and that is recorded.
- Full metric stack reported; MASE is present and MAPE is absent.
- Random-CV-vs-grouped-CV gap reported.
- Baseline reproducible from a pinned seed + feature_version.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.data import stage0_governance as gov
from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import stage1_baseline as s1

CANONICAL_CSV = Path("data/processed/k5_canonical_transactions.csv")


def _synthetic() -> pd.DataFrame:
    rng = np.random.RandomState(0)
    n = 240
    cats = rng.choice(["repairs", "landscaping", "hvac"], size=n)
    base = {"repairs": 300, "landscaping": 500, "hvac": 1200}
    amount = np.array([base[c] for c in cats]) * rng.lognormal(0, 0.4, n)
    return pd.DataFrame(
        {
            "amount": amount,
            "service_category": cats,
            "property_id": [f"prop_{i % 12}" for i in range(n)],
            "vendor_id": [f"vendor_{i % 18}" for i in range(n)],
            "transaction_date": pd.to_datetime("2023-01-01") + pd.to_timedelta(np.arange(n), unit="D"),
            "zip_code": "34293",
            "state": "FL",
        }
    )


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------
def test_accepted_modes_run_project_excluded():
    res = s1.run_stage1(_synthetic())
    modes = set(res.by_mode["mode"])
    assert {gv.MODE_PROPERTY, gv.MODE_VENDOR, gv.MODE_TIME} <= modes
    assert "project_held_out" not in modes
    assert res.project_held_out_available is False
    assert any("project_held_out NOT run" in w for w in res.warnings)


def test_accepted_modes_match_governance():
    assert s1.ACCEPTED_MODES == (gv.MODE_PROPERTY, gv.MODE_VENDOR, gv.MODE_TIME)
    assert gov.PROJECT_HELD_OUT_AVAILABLE is False


def test_no_group_spans_a_split():
    work = s1.prepare_stage1_frame(_synthetic())
    splits, _ = s1._build_splits(work)
    for col, mode in (("property_id", gv.MODE_PROPERTY), ("vendor_id", gv.MODE_VENDOR)):
        for train_idx, test_idx in splits[mode]:
            train_groups = set(work.iloc[train_idx][col])
            test_groups = set(work.iloc[test_idx][col])
            assert not (train_groups & test_groups), f"{mode} leaks groups"


def test_time_split_is_chronological():
    work = s1.prepare_stage1_frame(_synthetic())
    splits, _ = s1._build_splits(work)
    train_idx, test_idx = splits[gv.MODE_TIME][0]
    d = pd.to_datetime(work["transaction_date"])
    assert d.iloc[train_idx].max() < d.iloc[test_idx].min()


# ---------------------------------------------------------------------------
# Metric stack
# ---------------------------------------------------------------------------
def test_metric_stack_present():
    res = s1.run_stage1(_synthetic())
    required = {
        "mae_dollar", "mase_cost", "mae_log_cost", "median_error", "signed_bias",
        "underestimation_rate", "high_cost_tail_miss_rate",
    }
    assert required <= set(res.by_mode.columns)
    assert res.by_mode["mae_dollar"].notna().all()
    assert res.by_mode["mase_cost"].notna().all()


def test_mape_is_absent_from_metrics_warnings_and_report(tmp_path):
    res = s1.run_stage1(_synthetic())
    assert not any("mape" in c.lower() for c in res.by_mode.columns)
    assert not any("mape" in w.lower() for w in res.warnings)
    report = s1.write_stage1_report(res, tmp_path).read_text()
    assert "mape" not in report.lower()


def test_high_cost_tail_miss_rate_in_unit_interval():
    res = s1.run_stage1(_synthetic())
    tail = res.by_mode["high_cost_tail_miss_rate"]
    assert ((tail >= 0) & (tail <= 1)).all()


# ---------------------------------------------------------------------------
# Optimism gap
# ---------------------------------------------------------------------------
def test_optimism_gap_reported():
    res = s1.run_stage1(_synthetic())
    assert not res.optimism_gap.empty
    assert {"random_mae", "grouped_mae", "optimism_gap"} <= set(res.optimism_gap.columns)
    # grouped_mae - random_mae must equal optimism_gap by construction.
    g = res.optimism_gap
    assert np.allclose((g["grouped_mae"] - g["random_mae"]).to_numpy(), g["optimism_gap"].to_numpy())


# ---------------------------------------------------------------------------
# Reproducibility
# ---------------------------------------------------------------------------
def test_reproducible_from_seed_and_feature_version():
    df = _synthetic()
    a = s1.run_stage1(df).by_mode.set_index("mode")
    b = s1.run_stage1(df).by_mode.set_index("mode")
    pd.testing.assert_frame_equal(a.sort_index(), b.sort_index())
    assert s1.FEATURE_VERSION == "stage1-baseline.v1"


# ---------------------------------------------------------------------------
# Baseline fallback ladder
# ---------------------------------------------------------------------------
def test_unseen_category_falls_back_to_global():
    train = s1.prepare_stage1_frame(_synthetic())
    model = s1.fit_baseline(train)
    test = pd.DataFrame({s1.CATEGORY_KEY: ["never_seen_category"], s1.COST_KEY: [1.0]})
    pred = s1.predict_baseline(model, test)
    assert pred[0] == pytest.approx(model.global_median)


def test_coarse_tier_is_documented_noop_without_mapping():
    train = s1.prepare_stage1_frame(_synthetic())
    model = s1.fit_baseline(train)  # no coarse_mapping
    assert model.coarse_mapping_used is False
    assert model.coarse_medians == {}


# ---------------------------------------------------------------------------
# Real frame
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not CANONICAL_CSV.exists(), reason="canonical frame not present")
def test_real_frame_runs_and_shows_optimism():
    df = pd.read_csv(CANONICAL_CSV, dtype={"zip_code": str})
    res = s1.run_stage1(df)
    assert res.n_rows == 1202
    # Time-held-out is the hardest split here -> positive optimism gap expected.
    time_gap = res.optimism_gap.set_index("mode").loc[gv.MODE_TIME, "optimism_gap"]
    assert time_gap > 0

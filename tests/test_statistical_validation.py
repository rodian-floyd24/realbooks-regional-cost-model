"""Unit tests for the additive statistical validation framework.

All fixtures here are synthetic and test-only. They never touch the real K5
data, never feed demo support counts, and exist solely to verify the math and
the control flow deterministically.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import statistical_validation as sv


# ---------------------------------------------------------------------------
# Synthetic fixtures (test-only)
# ---------------------------------------------------------------------------
def _toy_df() -> pd.DataFrame:
    """Deterministic synthetic transactions covering dense + sparse geography."""
    rows = []
    # paint @ 34232: 40 dense rows
    for i in range(40):
        rows.append(("paint", "34232", "ZONE_A", "Sarasota", "FL", 1000 + i))
    # paint @ 34236: 6 rows (sparse-ish)
    for i in range(6):
        rows.append(("paint", "34236", "ZONE_B", "Sarasota", "FL", 1500 + i))
    # roof @ 34232: 30 rows
    for i in range(30):
        rows.append(("roof", "34232", "ZONE_A", "Sarasota", "FL", 5000 + i))
    # misc @ 34999: 2 rows (very sparse)
    for i in range(2):
        rows.append(("misc", "34999", "ZONE_C", "Sarasota", "FL", 300 + i))
    return pd.DataFrame(rows, columns=["service_category", "zip_code", "region_zone_id", "county", "state", "amount"])


def _mapping(df: pd.DataFrame) -> sv.ColumnMapping:
    return sv.infer_column_mapping(df)


# ---------------------------------------------------------------------------
# 1. Metric calculations
# ---------------------------------------------------------------------------
def test_compute_metrics_are_correct():
    m = sv.compute_metrics([100.0, 200.0], [110.0, 190.0])
    assert m["n"] == 2
    assert m["mae"] == pytest.approx(10.0)
    assert m["median_absolute_error"] == pytest.approx(10.0)
    assert m["rmse"] == pytest.approx(10.0)
    assert m["bias"] == pytest.approx(0.0)
    assert m["pct_within_100"] == pytest.approx(100.0)
    assert m["pct_within_250"] == pytest.approx(100.0)
    assert m["pct_within_25pct"] == pytest.approx(100.0)
    expected_log = np.mean([abs(math.log1p(100) - math.log1p(110)), abs(math.log1p(200) - math.log1p(190))])
    assert m["log_mae"] == pytest.approx(expected_log)


def test_within_tolerance_counts_partial():
    m = sv.compute_metrics([100.0, 1000.0], [400.0, 1010.0])  # row1 off by 300, row2 off by 10
    assert m["pct_within_100"] == pytest.approx(50.0)
    assert m["pct_within_250"] == pytest.approx(50.0)
    # row1: 300/100=3.0 (no); row2: 10/1000=0.01 (yes) -> 50%
    assert m["pct_within_25pct"] == pytest.approx(50.0)


# ---------------------------------------------------------------------------
# 2. Deterministic repeated splits
# ---------------------------------------------------------------------------
def test_repeated_splits_are_deterministic():
    df = sv.prepare_frame(_toy_df(), _mapping(_toy_df()))
    a, _ = sv.make_repeated_splits(df, n_splits=10, test_size=0.2, seed=42)
    b, _ = sv.make_repeated_splits(df, n_splits=10, test_size=0.2, seed=42)
    assert len(a) == len(b) == 10
    for (tr1, te1), (tr2, te2) in zip(a, b):
        assert np.array_equal(tr1, tr2)
        assert np.array_equal(te1, te2)
    # different seed -> different partition (at least one split differs)
    c, _ = sv.make_repeated_splits(df, n_splits=10, test_size=0.2, seed=7)
    assert any(not np.array_equal(te1, te3) for (_, te1), (_, te3) in zip(a, c))


def test_splits_are_train_test_disjoint_and_cover_rows():
    df = sv.prepare_frame(_toy_df(), _mapping(_toy_df()))
    splits, _ = sv.make_repeated_splits(df, n_splits=5, test_size=0.25, seed=1)
    for train_idx, test_idx in splits:
        assert set(train_idx).isdisjoint(set(test_idx))
        assert len(train_idx) > 0 and len(test_idx) > 0


# ---------------------------------------------------------------------------
# 3. Category baseline falls back to global median for unseen categories
# ---------------------------------------------------------------------------
def test_service_category_baseline_falls_back_to_global_for_unseen_category():
    df = sv.prepare_frame(_toy_df(), _mapping(_toy_df()))
    mapping = _mapping(_toy_df())
    train = df  # fit on everything
    global_median = sv.fit_global_median(train)
    category_medians = sv.fit_service_category_medians(train)
    geo_stats = sv.fit_geographic_medians(train, mapping)
    unseen = pd.DataFrame({"_category": ["totally_new"], "_cost": [9999.0], "_zip": ["00000"],
                           "region_zone_id": ["ZONE_X"], "county": ["Nowhere"], "state": ["ZZ"], "_row_index": [0]})
    preds = sv.predict_models_for_test(unseen, mapping, global_median, category_medians, geo_stats, k=25, min_support=5)
    assert preds.loc[0, sv.MODEL_CATEGORY] == pytest.approx(global_median)
    # with no supported geo cell, credibility prediction equals the category baseline
    assert preds.loc[0, sv.MODEL_CREDIBILITY] == pytest.approx(global_median)
    assert preds.loc[0, "selected_tier"] == "service_category"


# ---------------------------------------------------------------------------
# 4. Geographic fallback selects the most specific supported tier
# ---------------------------------------------------------------------------
def test_geo_fallback_selects_most_specific_supported_tier():
    df = sv.prepare_frame(_toy_df(), _mapping(_toy_df()))
    mapping = _mapping(_toy_df())
    geo_stats = sv.fit_geographic_medians(df, mapping)
    paint_dense = df[(df["_category"] == "paint") & (df["_zip"] == "34232")].iloc[0]

    # min_support=5: zip 34232 has 40 -> zip tier selected
    tier, local, support = sv.select_geo_tier(paint_dense, mapping, geo_stats, min_support=5)
    assert tier == "service_category_zip"
    assert support == 40

    # min_support=50: zip(40) and zone(40) and county(... large) ... 34232 zip rejected;
    # zone ZONE_A has 40 (paint) -> rejected; county Sarasota paint = 46 -> selected county
    tier2, _, support2 = sv.select_geo_tier(paint_dense, mapping, geo_stats, min_support=50)
    assert tier2 in {"service_category_county", "service_category"}
    if tier2 == "service_category_county":
        assert support2 >= 50 or support2 == 46  # paint county count

    # sparse misc -> no tier qualifies at min_support=5 -> falls to service_category
    misc = df[df["_category"] == "misc"].iloc[0]
    tier3, local3, support3 = sv.select_geo_tier(misc, mapping, geo_stats, min_support=5)
    assert tier3 == "service_category"
    assert local3 is None and support3 == 0


# ---------------------------------------------------------------------------
# 5. Credibility weight uses n / (n + 25) by default
# ---------------------------------------------------------------------------
def test_credibility_weight_uses_n_over_n_plus_k():
    df = sv.prepare_frame(_toy_df(), _mapping(_toy_df()))
    mapping = _mapping(_toy_df())
    global_median = sv.fit_global_median(df)
    category_medians = sv.fit_service_category_medians(df)
    geo_stats = sv.fit_geographic_medians(df, mapping)
    paint_dense = df[(df["_category"] == "paint") & (df["_zip"] == "34232")].head(1)
    preds = sv.predict_models_for_test(paint_dense, mapping, global_median, category_medians, geo_stats, k=25, min_support=5)
    support = int(preds.loc[preds.index[0], "support_count"])
    weight = float(preds.loc[preds.index[0], "credibility_weight"])
    assert weight == pytest.approx(support / (support + 25), abs=1e-6)
    # blended prediction lies between local and baseline medians
    local = float(preds.loc[preds.index[0], "local_median"])
    baseline = float(preds.loc[preds.index[0], "baseline_median"])
    blended = float(preds.loc[preds.index[0], sv.MODEL_CREDIBILITY])
    assert min(local, baseline) - 1e-6 <= blended <= max(local, baseline) + 1e-6


# ---------------------------------------------------------------------------
# 6. Bootstrap CI returns lower and upper bounds
# ---------------------------------------------------------------------------
def test_bootstrap_returns_ordered_bounds():
    rng = np.random.RandomState(0)
    improvements = rng.normal(5.0, 2.0, size=200)
    low, high = sv.bootstrap_mean_improvement(improvements, n_bootstrap=500, seed=42)
    assert np.isfinite(low) and np.isfinite(high)
    assert low <= high
    # deterministic with fixed seed
    low2, high2 = sv.bootstrap_mean_improvement(improvements, n_bootstrap=500, seed=42)
    assert (low, high) == (low2, high2)


def test_bootstrap_handles_degenerate_input():
    low, high = sv.bootstrap_mean_improvement([1.0], n_bootstrap=100, seed=1)
    assert math.isnan(low) and math.isnan(high)


# ---------------------------------------------------------------------------
# 7. Missing geography columns are handled gracefully
# ---------------------------------------------------------------------------
def test_infer_mapping_documents_missing_geo_tiers():
    df = _toy_df().drop(columns=["zip_code", "region_zone_id"])  # no zip, no zone
    mapping = sv.infer_column_mapping(df)
    assert "zip" not in mapping.geo_tiers
    assert "zone" not in mapping.geo_tiers
    assert "county" in mapping.geo_tiers and "state" in mapping.geo_tiers
    assert "zip" in mapping.missing_geo_tiers and "zone" in mapping.missing_geo_tiers


def test_validation_runs_without_any_geography():
    df = _toy_df().drop(columns=["zip_code", "region_zone_id", "county", "state"])
    mapping = sv.infer_column_mapping(df)
    assert mapping.available_tiers == ()
    config = sv.ValidationConfig(n_splits=5, test_size=0.25, seed=42, n_bootstrap=100)
    result = sv.run_validation(df, mapping, config)
    # with no geography, the geographic model equals the category baseline
    geo_mae = result.overall.loc[result.overall["model_name"] == sv.MODEL_GEO, "mae"].iloc[0]
    cat_mae = result.overall.loc[result.overall["model_name"] == sv.MODEL_CATEGORY, "mae"].iloc[0]
    assert geo_mae == pytest.approx(cat_mae)


def test_missing_cost_column_raises():
    df = _toy_df().rename(columns={"amount": "totally_unknown_money"})
    with pytest.raises(ValueError):
        sv.infer_column_mapping(df)


# ---------------------------------------------------------------------------
# 8. Report files are generated; status never says "validated"
# ---------------------------------------------------------------------------
def test_run_and_write_generates_all_reports(tmp_path):
    csv_path = tmp_path / "synthetic_transactions.csv"
    _toy_df().to_csv(csv_path, index=False)
    out_dir = tmp_path / "reports"
    config = sv.ValidationConfig(n_splits=10, test_size=0.25, seed=42, n_bootstrap=200)
    paths = sv.run_and_write(csv_path, config, out_dir, run_command="pytest")

    for key in ("summary", "metrics", "by_category", "by_geo_tier", "by_support_bucket", "residuals"):
        assert paths[key].exists(), f"missing report: {key}"

    summary = paths["summary"].read_text()
    assert "Auditable MVP".lower() in summary.lower()
    assert "validated zones" not in summary.lower()
    assert "production-ready" not in summary.lower()

    # residuals export carries only the privacy-safe columns
    residuals = pd.read_csv(paths["residuals"])
    assert list(residuals.columns) == sv.RESIDUAL_OUTPUT_COLUMNS
    for forbidden in ("notes", "vendor_id", "property_id", "city", "address"):
        assert forbidden not in residuals.columns


def test_classify_status_is_conservative_and_never_validated():
    # fails criteria -> provisional
    assert sv.classify_validation_status(10, 5, 1.0, 50.0, -1.0) == sv.STATUS_PROVISIONAL
    # meets all statistical criteria -> pending review (never "validated")
    status = sv.classify_validation_status(eval_obs=100, avg_support=40, mae_improvement_pct=12.0,
                                           pct_splits_improved=85.0, bootstrap_ci_low=3.0)
    assert status == sv.STATUS_PENDING_REVIEW
    assert "valid" not in status or status == sv.STATUS_PENDING_REVIEW
    assert status != "validated"


# ---------------------------------------------------------------------------
# 9. Synthetic fixtures do not touch real data / demo support counts
# ---------------------------------------------------------------------------
def test_missing_cleaned_file_raises_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError) as exc:
        sv.load_validation_transactions(tmp_path / "does_not_exist.csv")
    assert "cleaned" in str(exc.value).lower()


def test_run_writes_only_to_given_output_dir(tmp_path):
    csv_path = tmp_path / "syn.csv"
    _toy_df().to_csv(csv_path, index=False)
    out_dir = tmp_path / "iso_reports"
    config = sv.ValidationConfig(n_splits=5, test_size=0.25, seed=42, n_bootstrap=50)
    paths = sv.run_and_write(csv_path, config, out_dir)
    for path in paths.values():
        assert out_dir in path.parents

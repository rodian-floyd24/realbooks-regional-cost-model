"""Tests for grouped out-of-sample validation (property/vendor/time/ZIP)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import grouped_validation as gv
from realbooks_cost_model.evaluation import statistical_validation as sv


def _synthetic_transactions(n_properties=8, rows_per_property=12, seed=7) -> pd.DataFrame:
    """Deterministic synthetic dataset with property/vendor/date/zip structure."""
    rng = np.random.RandomState(seed)
    categories = ["repairs_maintenance", "contractor_labor", "utilities"]
    subs = {"repairs_maintenance": ["general_materials", "plumbing", None],
            "contractor_labor": ["painting", "general_contractor", None],
            "utilities": ["electric", "water", None]}
    base_cost = {"repairs_maintenance": 150.0, "contractor_labor": 1400.0, "utilities": 120.0}
    zips = ["34232", "34233", "34234", "33948"]
    rows = []
    day = 0
    for p in range(n_properties):
        prop = f"prop_{p:02d}"
        for r in range(rows_per_property):
            category = categories[(p + r) % len(categories)]
            sub = subs[category][r % 3]
            cost = base_cost[category] * (0.6 + 0.8 * rng.rand())
            day = (day + 3) % 360
            rows.append({
                "observation_id": f"obs_{p:02d}_{r:02d}",
                "amount": round(cost, 2),
                "service_category": category,
                "sub_category": sub,
                "state": "FL",
                "county": "Sarasota",
                "zip_code": zips[p % len(zips)],
                "transaction_date": (pd.Timestamp("2023-01-01") + pd.Timedelta(days=day)).date().isoformat(),
                "property_id": prop,
                "vendor_id": f"vendor_{(p * 3 + r) % 10:02d}",
            })
    return pd.DataFrame(rows).astype({"zip_code": "string"})


@pytest.fixture(scope="module")
def synthetic() -> pd.DataFrame:
    return _synthetic_transactions()


@pytest.fixture(scope="module")
def result(synthetic) -> gv.GroupedValidationResult:
    return gv.run_grouped_validation(synthetic, gv.GroupedValidationConfig(n_random_splits=5, n_folds=4))


# ---------------------------------------------------------------------------
# Split-builder leakage guarantees
# ---------------------------------------------------------------------------
def test_property_held_out_split_keeps_properties_disjoint(synthetic):
    mapping = sv.infer_column_mapping(synthetic)
    work, _ = gv.prepare_grouped_frame(synthetic, mapping)
    splits = gv.grouped_kfold_indices(work["property_id"], n_folds=4, seed=42)
    assert splits
    for train_idx, test_idx in splits:
        train_props = set(work["property_id"].iloc[train_idx])
        test_props = set(work["property_id"].iloc[test_idx])
        assert not (train_props & test_props)


def test_vendor_held_out_split_keeps_vendors_disjoint(synthetic):
    mapping = sv.infer_column_mapping(synthetic)
    work, _ = gv.prepare_grouped_frame(synthetic, mapping)
    splits = gv.grouped_kfold_indices(work["vendor_id"], n_folds=4, seed=42)
    for train_idx, test_idx in splits:
        assert not (set(work["vendor_id"].iloc[train_idx]) & set(work["vendor_id"].iloc[test_idx]))


def test_time_held_out_trains_only_on_earlier_dates(synthetic):
    mapping = sv.infer_column_mapping(synthetic)
    work, _ = gv.prepare_grouped_frame(synthetic, mapping)
    train_idx, test_idx = gv.time_held_out_split(work["transaction_date"], train_fraction=0.75)
    train_dates = pd.to_datetime(work["transaction_date"].iloc[train_idx])
    test_dates = pd.to_datetime(work["transaction_date"].iloc[test_idx])
    assert train_dates.max() < test_dates.min()


def test_time_split_requires_multiple_dates():
    dates = pd.Series(["2023-05-01"] * 10)
    with pytest.raises(ValueError):
        gv.time_held_out_split(dates, train_fraction=0.75)


def test_assert_group_disjoint_raises_on_leakage():
    groups = pd.Series(["a", "a", "b", "b"])
    with pytest.raises(AssertionError, match="leakage"):
        gv.assert_group_disjoint(groups, np.array([0, 2]), np.array([1, 3]))


def test_grouped_kfold_needs_at_least_two_groups():
    with pytest.raises(ValueError):
        gv.grouped_kfold_indices(pd.Series(["only_one"] * 10), n_folds=3, seed=1)


# ---------------------------------------------------------------------------
# End-to-end run
# ---------------------------------------------------------------------------
def test_all_expected_modes_run(result):
    modes = set(result.overall["mode"])
    assert {gv.MODE_RANDOM, gv.MODE_PROPERTY, gv.MODE_VENDOR, gv.MODE_TIME, gv.MODE_ZIP} <= modes


def test_all_models_reported_per_mode(result):
    for _, segment in result.overall.groupby("mode"):
        assert set(segment["model_name"]) == set(gv.GROUPED_MODEL_NAMES)


def test_metrics_are_present_and_finite(result):
    for column in ("mae", "rmse", "median_absolute_error"):
        assert result.overall[column].notna().all()
        assert (result.overall[column] >= 0).all()
    assert (result.overall["mape_rows_used"] <= result.overall["n_rows"]).all()


def test_credibility_model_is_flagged_experimental(result):
    flagged = result.overall[result.overall["model_name"] == sv.MODEL_CREDIBILITY]
    assert flagged["experimental"].all()
    baseline = result.overall[result.overall["model_name"] == sv.MODEL_CATEGORY]
    assert not baseline["experimental"].any()


def test_drop_summary_accounts_for_rows(result, synthetic):
    summary = dict(zip(result.drop_summary["reason"], result.drop_summary["n_rows"]))
    assert summary["rows_input"] == len(synthetic)
    assert summary["rows_used_for_validation"] <= summary["rows_input"]


def test_metrics_are_deterministic_with_fixed_seed(synthetic):
    config = gv.GroupedValidationConfig(seed=123, n_random_splits=3, n_folds=3)
    first = gv.run_grouped_validation(synthetic, config)
    second = gv.run_grouped_validation(synthetic, config)
    pd.testing.assert_frame_equal(first.overall, second.overall)
    pd.testing.assert_frame_equal(first.per_fold, second.per_fold)


def test_subcategory_model_falls_back_for_missing_subcategory(synthetic):
    """Rows without sub_category must still get a finite prediction."""
    result = gv.run_grouped_validation(synthetic, gv.GroupedValidationConfig(n_random_splits=2, n_folds=2))
    sub_preds = result.residuals[gv.MODEL_SUBCATEGORY]
    assert np.isfinite(sub_preds.to_numpy(dtype=float)).all()
    coverage = result.overall["subcategory_coverage_pct"]
    assert ((coverage >= 0) & (coverage <= 100)).all()


def test_safe_mape_excludes_tiny_denominators():
    actual = np.array([0.0, 0.5, 100.0, 200.0])
    predicted = np.array([10.0, 10.0, 110.0, 180.0])
    mape, n_used = gv._safe_mape(actual, predicted)
    assert n_used == 2  # only the rows with actual >= $1
    assert np.isfinite(mape)


def test_undersupported_cells_reported(result):
    cells = result.undersupported_cells
    assert {"zip_code", "service_category", "n", "threshold"} <= set(cells.columns)
    if not cells.empty:
        assert (cells["n"] < cells["threshold"]).all()


def test_missing_group_columns_skip_modes_gracefully():
    df = _synthetic_transactions().drop(columns=["property_id", "vendor_id", "transaction_date"])
    result = gv.run_grouped_validation(df, gv.GroupedValidationConfig(n_random_splits=2, n_folds=2))
    modes = set(result.overall["mode"])
    assert gv.MODE_PROPERTY not in modes
    assert gv.MODE_VENDOR not in modes
    assert gv.MODE_TIME not in modes
    assert any("property_held_out" in w for w in result.warnings)


# ---------------------------------------------------------------------------
# Guardrails
# ---------------------------------------------------------------------------
def test_grouped_validation_does_not_touch_resolver_or_zones():
    import realbooks_cost_model.evaluation.grouped_validation as module

    source = open(module.__file__, encoding="utf-8").read()
    assert "realbooks_cost_model.pricing" not in source
    assert "zone_promotion" not in source
    assert "canonical_validated" not in source


def test_report_never_uses_validated_language(result, tmp_path):
    path = gv.write_grouped_validation_summary(result, tmp_path)
    text = path.read_text().lower()
    assert "experimental" in text
    assert "nothing here is validated" in text

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import governed_estimators as ge


def _line_rows(n: int = 60) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "observation_id": [f"o{i}" for i in range(n)],
            "amount": [100.0 + (i % 7) * 10 for i in range(n)],
            "service_category": ["repairs_maintenance"] * n,
            "sub_category": ["general_materials"] * n,
            "property_id": [f"p{i % 6}" for i in range(n)],
            "vendor_id": [f"v{i % 8}" for i in range(n)],
            "source_type": ["live_transaction"] * n,
            "canonical_event_date": pd.date_range("2024-01-01", periods=n, freq="D"),
        }
    )


def test_prepare_line_frame_rejects_benchmark_or_synthetic_labels() -> None:
    frame = _line_rows(4)
    frame.loc[1, "source_type"] = "benchmark_prior"
    with pytest.raises(ValueError, match="benchmark/synthetic"):
        ge.prepare_line_frame(frame)


def test_channel_provenance_only_load_bearing_at_channel_tier() -> None:
    frame = _line_rows(6)
    frame["purchase_channel"] = ["retail_materials"] * 3 + ["unknown"] * 3
    frame["purchase_channel_source"] = ["vendor_class_backfill"] * 3 + ["not_available"] * 3

    without_channel = ge.fit_hierarchical_median(
        frame,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col=None,
    )
    plain = ge.predict_hierarchical(without_channel, frame.iloc[[0]])
    assert plain.loc[0, "prediction_level"] == "subcategory"
    assert plain.loc[0, "vendor_backfill_support"] == 0

    with_channel = ge.fit_hierarchical_median(
        frame,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col="purchase_channel",
    )
    selected = ge.predict_hierarchical(with_channel, frame.iloc[[0]])
    assert selected.loc[0, "prediction_level"] == "subcategory_x_purchase_channel"
    assert selected.loc[0, "vendor_backfill_support"] == 3


def test_unseen_subcategory_falls_back_to_training_category() -> None:
    frame = _line_rows(8)
    model = ge.fit_hierarchical_median(
        frame,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
    )
    request = pd.DataFrame(
        {"service_category": ["repairs_maintenance"], "sub_category": ["unseen"]}
    )
    result = ge.predict_hierarchical(model, request)
    assert result.loc[0, "prediction_level"] == "category"
    assert result.loc[0, "point_estimate"] == frame["amount"].median()


def test_asymmetric_log_calibrator_uses_mass_gate_and_nonnegative_bounds() -> None:
    calibration = _line_rows(70)
    predictions = pd.DataFrame({"point_estimate": [120.0] * len(calibration)})
    calibrator = ge.fit_log_calibrator(
        calibration,
        predictions,
        category_col="service_category",
        cost_col="amount",
    )
    assert calibrator.global_bounds.n == 70
    assert "repairs_maintenance" in calibrator.category_bounds
    request = calibration.iloc[:3]
    intervals = ge.apply_calibrator(
        calibrator,
        request,
        predictions.iloc[:3],
        category_col="service_category",
    )
    assert intervals["interval_low"].ge(0).all()
    assert (intervals["interval_low"] <= intervals["point_estimate"]).all()
    assert (intervals["interval_high"] >= intervals["point_estimate"]).all()
    assert set(intervals["interval_level"]) == {"category"}


def test_final_split_estimator_uses_every_row_once_and_keeps_time_order() -> None:
    frame = ge.prepare_line_frame(_line_rows(80))
    result = ge.fit_final_split_estimator(
        frame,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col=None,
    )
    assert result.n_point_fit + result.n_calibration == len(frame)
    assert result.point_fit_end < result.calibration_start
    assert result.calibrator.global_bounds.n == result.n_calibration


def test_confidence_is_medium_only_with_support_and_hard_split_coverage() -> None:
    frame = ge.prepare_line_frame(_line_rows(80))
    estimator = ge.fit_final_split_estimator(
        frame,
        category_col="service_category",
        cost_col="amount",
        subcategory_col="sub_category",
        channel_col=None,
    )
    requests = pd.DataFrame(
        {
            "service_category": ["repairs_maintenance", "unseen"],
            "sub_category": ["general_materials", ""],
        }
    )
    backtest = pd.DataFrame(
        {
            "lane": ["line_item"],
            "mode": ["property_held_out"],
            "category": ["repairs_maintenance"],
            "n": [40],
            "coverage": [0.90],
            "mean_width": [100.0],
            "median_width": [90.0],
        }
    )
    estimates = ge.estimate_requests(
        estimator,
        requests,
        category_col="service_category",
        interval_backtest=backtest,
    )
    assert estimates.loc[0, "confidence"] == "medium"
    assert not bool(estimates.loc[0, "manual_review_recommended"])
    assert estimates.loc[1, "confidence"] == "low"
    assert bool(estimates.loc[1, "manual_review_recommended"])


def test_promotion_summary_uses_hard_split_average() -> None:
    metrics = pd.DataFrame(
        [
            {"mode": "property", "model_name": ge.MODEL_CATEGORY, "mae": 100.0},
            {"mode": "property", "model_name": ge.MODEL_SUBCATEGORY, "mae": 90.0},
            {"mode": "vendor", "model_name": ge.MODEL_CATEGORY, "mae": 100.0},
            {"mode": "vendor", "model_name": ge.MODEL_SUBCATEGORY, "mae": 98.0},
        ]
    )
    result = ge.hard_split_promotion_summary(metrics, ge.MODEL_SUBCATEGORY)
    assert result["hard_splits_improved"] == 2
    assert result["hard_split_average_mae_improvement_pct"] == pytest.approx(6.0)
    assert result["clears_5pct_average_bar"] is True


def test_project_frame_withholds_nonpositive_costs() -> None:
    modeling = pd.DataFrame(
        {
            "record_id": ["a", "b", "c"],
            "observed_cost": [100.0, 0.0, np.nan],
            "item_category": ["painting"] * 3,
            "item_name_raw": ["paint"] * 3,
            "project_date": ["2024-01-01"] * 3,
        }
    )
    assert len(ge.prepare_project_frame(modeling)) == 1

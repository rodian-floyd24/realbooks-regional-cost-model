"""Controlled-training-arm experiment guardrails and metric coverage."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation.empirical_synthetic_training_arms import (
    ARM_LABELS,
    SUMMARY_METRICS,
    TrainingArmConfig,
    prepare_real_population,
    run_training_arm_experiment,
)
from realbooks_cost_model.pricing.geographic_support import (
    exclude_non_observed_sources,
)


def _real_fixture() -> pd.DataFrame:
    rng = np.random.default_rng(19)
    rows = []
    categories = [
        ("repairs", "materials", 110.0),
        ("repairs", "general", 420.0),
        ("contractor_labor", "general_contractor", 1900.0),
        ("utilities", "electric", 135.0),
    ]
    row_number = 1
    for property_number in range(14):
        for repeat in range(16):
            category, subcategory, median = categories[
                (property_number + repeat) % len(categories)
            ]
            amount = float(
                np.round(
                    np.exp(np.log(median) + rng.normal(0.0, 0.45)),
                    2,
                )
            )
            rows.append(
                {
                    "canonical_transaction_id": f"REAL-{row_number:05d}",
                    "observation_id": f"OBS-{row_number:05d}",
                    "amount": amount,
                    "realized_cost": amount,
                    "service_category": category,
                    "sub_category": subcategory,
                    "property_id": f"PROPERTY-{property_number:02d}",
                    "vendor_id": f"VENDOR-{repeat % 7}",
                    "zip_code": "02108" if property_number % 2 else "34236",
                    "county": "Example County",
                    "metro_area": "Example Metro",
                    "canonical_event_date": (
                        pd.Timestamp("2022-01-01")
                        + pd.Timedelta(days=row_number)
                    ).strftime("%Y-%m-%d"),
                    "source_type": "live_transaction",
                }
            )
            row_number += 1
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def results():
    config = TrainingArmConfig(
        n_splits=3,
        synthetic_multiplier=2.0,
        minimum_synthetic_rows=500,
        low_synthetic_weight=0.05,
        pretrain_prior_weight=3.0,
        seed=1234,
    )
    return run_training_arm_experiment(_real_fixture(), config=config)


def test_all_arms_share_identical_real_test_rows(results):
    predictions = results.predictions
    assert set(predictions["arm"]) == set(ARM_LABELS)
    assert not predictions["synthetic_evaluation_row"].any()
    for fold_id, fold in predictions.groupby("fold_id"):
        membership = fold.groupby("arm")["evaluation_row_hash"].apply(
            lambda values: tuple(sorted(values))
        )
        assert len(set(membership)) == 1, fold_id
        assert fold.groupby("arm")["test_membership_hash"].nunique().eq(1).all()
        assert set(fold["evaluation_source_type"]) == {"live_transaction"}


def test_synthetic_never_enters_calibration_or_outer_test(results):
    audit = results.fold_audit
    assert audit["synthetic_calibration_rows"].eq(0).all()
    assert audit["synthetic_outer_test_rows"].eq(0).all()
    assert audit["point_calibration_property_overlap"].eq(0).all()
    assert audit["outer_train_test_property_overlap"].eq(0).all()
    assert (
        audit["generator_source_real_rows"] == audit["point_fit_real_rows"]
    ).all()
    assert (
        audit["generator_source_membership_hash"].str.len() == 64
    ).all()


def test_evidence_tiers_are_real_support_only_and_identical(results):
    counts = results.predictions.groupby(
        ["fold_id", "evaluation_row_hash"]
    )["evidence_tier"].nunique()
    assert counts.eq(1).all()


def test_required_metrics_and_segments_are_reported(results):
    summary = results.overall_summary
    assert set(summary["metric"]) == set(SUMMARY_METRICS)
    assert set(summary["arm"]) == set(ARM_LABELS)
    segments = set(results.segment_metrics["segment_type"])
    assert segments == {
        "overall",
        "service_category",
        "evidence_tier",
        "job_size_stratum",
    }
    required = {
        "mae",
        "median_absolute_error",
        "wape",
        "underestimation_rate",
        "p90_tail_mae",
        "p90_tail_underestimation_rate",
        "p95_tail_mae",
        "p95_tail_underestimation_rate",
        "interval_coverage",
        "mean_interval_width",
        "median_interval_width",
    }
    assert required <= set(results.segment_metrics.columns)
    assert set(results.segment_summary["segment_type"]) == segments
    assert {
        "mae_mean",
        "mae_std_across_splits",
        "interval_coverage_mean",
        "interval_coverage_std_across_splits",
    } <= set(results.segment_summary.columns)


def test_intervals_are_real_calibrated_and_numerically_valid(results):
    predictions = results.predictions
    assert (predictions["interval_low"] >= 0).all()
    assert (
        predictions["interval_high"] > predictions["interval_low"]
    ).all()
    coverage = results.segment_metrics["interval_coverage"]
    assert coverage.between(0, 1).all()
    assert (results.segment_metrics["mean_interval_width"] > 0).all()


def test_arm_training_changes_locations_without_changing_rows(results):
    points = results.predictions.pivot_table(
        index=["fold_id", "evaluation_row_hash"],
        columns="arm",
        values="point",
    )
    assert points.notna().all().all()
    assert (points["A"] != points["B"]).any()
    assert (points["A"] != points["D"]).any()
    assert (points["D"] != points["E"]).any()


def test_paired_comparisons_use_every_identical_fold(results):
    paired = results.paired_comparisons
    assert set(paired["arm"]) == {"B", "C", "D", "E"}
    assert paired["paired_folds"].eq(3).all()
    assert paired["win_rate_vs_A"].between(0, 1).all()


def test_empirical_model_role_is_excluded_without_source_type():
    frame = pd.DataFrame(
        [
            {
                "model_role": "synthetic_empirical_research",
                "observed_cost": 100.0,
            },
            {
                "model_role": "observed_transaction",
                "observed_cost": 120.0,
            },
        ]
    )
    filtered = exclude_non_observed_sources(frame)
    assert len(filtered) == 1
    assert filtered.iloc[0]["model_role"] == "observed_transaction"


def test_experiment_is_deterministic_for_same_seed():
    config = TrainingArmConfig(
        n_splits=2,
        synthetic_multiplier=1.0,
        minimum_synthetic_rows=200,
        seed=77,
    )
    first = run_training_arm_experiment(_real_fixture(), config=config)
    second = run_training_arm_experiment(_real_fixture(), config=config)
    pd.testing.assert_frame_equal(first.fold_audit, second.fold_audit)
    pd.testing.assert_frame_equal(first.overall_summary, second.overall_summary)


def test_invalid_split_count_is_rejected():
    with pytest.raises(ValueError, match="n_splits"):
        TrainingArmConfig(n_splits=1).validate()


def test_prepare_real_population_rejects_too_few_properties():
    small = _real_fixture()
    small["property_id"] = "ONLY-ONE"
    with pytest.raises(ValueError, match="five independent properties"):
        prepare_real_population(small)

"""Identical-universe and leakage-safe normalization experiment tests."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from realbooks_cost_model.evaluation.normalization_v2 import (
    ARM_COLUMNS,
    assign_leakage_safe_splits,
    build_interval_calibration_artifact,
    evaluate_normalization_arms,
    validate_interval_calibration_artifact,
)


def _frame() -> pd.DataFrame:
    rows = []
    for index in range(12):
        actual = 100.0 + index * 10
        rows.append(
            {
                "record_id": f"record_{index}",
                "actual": actual,
                "weight": 1.0 + index,
                "nominal_prediction": actual - 10,
                "time_only_prediction": actual - 5,
                "market_only_prediction": actual - 8,
                "time_market_prediction": actual - 2,
                "property_id": f"property_{index // 2}",
                "family_id": f"family_{index // 2}",
                "project_id": f"project_{index // 2}",
                "vendor_id": f"vendor_{index // 2}",
                "market_id": f"market_{index % 3}",
                "effective_date": date(2025, 1, 1) if index < 8 else date(2026, 1, 1),
            }
        )
    return pd.DataFrame(rows)


def _calibration_frame(*, record_id: str = "calibration_record_1") -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "record_id": record_id,
                "actual": 100,
                "nominal_prediction": 80,
                "property_id": "calibration_property_1",
                "family_id": "calibration_family_1",
                "project_id": "calibration_project_1",
                "vendor_id": "calibration_vendor_1",
                "source_artifact_sha256": "c" * 64,
            }
        ]
    )


def test_group_and_future_splits_do_not_leak_connected_identities() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )

    for key in ("property_id", "family_id", "project_id", "vendor_id"):
        roles_per_key = assigned.groupby(key)["group_split_role"].nunique()
        assert roles_per_key.max() == 1
    assert set(assigned.loc[assigned["future_time_role"] == "train", "effective_date"]) == {
        date(2025, 1, 1)
    }
    assert set(assigned.loc[assigned["future_time_role"] == "test", "effective_date"]) == {
        date(2026, 1, 1)
    }


def test_future_split_excludes_a_property_or_family_seen_before_cutoff() -> None:
    frame = _frame()
    frame.loc[8, "property_id"] = frame.loc[0, "property_id"]
    frame.loc[9, "family_id"] = frame.loc[1, "family_id"]
    assigned = assign_leakage_safe_splits(
        frame, future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )

    assert assigned.loc[8, "future_time_role"] == "excluded_group_leakage"
    assert assigned.loc[9, "future_time_role"] == "excluded_group_leakage"


def test_evaluator_rejects_caller_supplied_group_leakage() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    assigned.loc[0, "group_split_role"] = "train"
    assigned.loc[1, "group_split_role"] = "test"

    with pytest.raises(ValueError, match="differs from deterministic split policy"):
        evaluate_normalization_arms(
            assigned, future_cutoff=date(2026, 1, 1), group_holdout_fraction=0.5
        )


def test_evaluator_recomputes_and_rejects_reversed_future_roles() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    assigned["future_time_role"] = assigned["future_time_role"].map(
        {"train": "test", "test": "train", "excluded_group_leakage": "train"}
    )

    with pytest.raises(ValueError, match="declared future_time_role differs"):
        evaluate_normalization_arms(
            assigned, future_cutoff=date(2026, 1, 1), group_holdout_fraction=0.5
        )


def test_optional_vendor_identity_cannot_cross_group_holdout() -> None:
    frame = _frame()
    frame.loc[4, "vendor_id"] = frame.loc[0, "vendor_id"]
    assigned = assign_leakage_safe_splits(
        frame, future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )

    shared = assigned.loc[assigned["vendor_id"] == frame.loc[0, "vendor_id"]]
    assert shared["group_split_role"].nunique() == 1
    assert shared["evaluation_group_id"].nunique() == 1


def test_all_four_arms_use_identical_membership_and_report_full_metrics() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    result = evaluate_normalization_arms(
        assigned,
        future_cutoff=date(2026, 1, 1),
        group_holdout_fraction=0.5,
        rolling_cutoffs=(date(2025, 7, 1), date(2026, 1, 1)),
    )

    for split in ("group_holdout", "future_time"):
        hashes = result["splits"][split]["membership_sha256_by_arm"]
        assert set(hashes) == set(ARM_COLUMNS)
        assert len(set(hashes.values())) == 1
        for metrics in result["splits"][split]["arms"].values():
            assert {
                "mae",
                "weighted_mae",
                "signed_bias",
                "underestimation_rate",
                "p90_absolute_error",
                "p95_absolute_error",
                "interval_coverage",
                "central_mae",
                "p90_tail_mae",
                "p95_tail_mae",
            } <= set(metrics)
        support = result["splits"][split]["support"]
        assert support["rows"] >= support["independent_properties"]
        assert support["independent_families"] > 0
        assert support["independent_markets"] > 0
    assert result["promotion"]["decision"] == "not_promoted"
    assert result["rolling_future_cutoffs"] == ["2025-07-01", "2026-01-01"]
    for split in ("rolling_future_2025-07-01", "rolling_future_2026-01-01"):
        hashes = result["splits"][split]["membership_sha256_by_arm"]
        assert len(set(hashes.values())) == 1


def test_one_missing_arm_excludes_row_from_every_arm_and_records_missingness() -> None:
    frame = _frame()
    frame.loc[8, "market_only_prediction"] = None
    assigned = assign_leakage_safe_splits(
        frame, future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    result = evaluate_normalization_arms(
        assigned, future_cutoff=date(2026, 1, 1), group_holdout_fraction=0.5
    )
    future = result["splits"]["future_time"]

    assert future["candidate_rows"] == 4
    assert future["identical_eligible_rows"] == 3
    assert future["missingness_by_arm"]["market_only_prediction"] == 1
    assert {metrics["n"] for metrics in future["arms"].values()} == {3}


def test_interval_coverage_requires_explicit_held_out_calibration_status() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    assigned["nominal_interval_low"] = assigned["nominal_prediction"] - 20
    assigned["nominal_interval_high"] = assigned["nominal_prediction"] + 20
    assigned["nominal_interval_status"] = "descriptive_range"
    descriptive = evaluate_normalization_arms(
        assigned, future_cutoff=date(2026, 1, 1), group_holdout_fraction=0.5
    )
    assert descriptive["splits"]["future_time"]["arms"]["nominal"][
        "interval_coverage"
    ] is None

    assigned["nominal_interval_status"] = "calibrated_held_out"
    self_label_only = evaluate_normalization_arms(
        assigned, future_cutoff=date(2026, 1, 1), group_holdout_fraction=0.5
    )
    assert self_label_only["splits"]["future_time"]["arms"]["nominal"][
        "interval_coverage"
    ] is None

    artifact = build_interval_calibration_artifact(
        _calibration_frame(), arm="nominal"
    )
    calibrated = evaluate_normalization_arms(
        assigned,
        future_cutoff=date(2026, 1, 1),
        group_holdout_fraction=0.5,
        interval_calibration_artifacts_by_arm={"nominal": artifact},
    )
    assert calibrated["splits"]["future_time"]["arms"]["nominal"][
        "interval_coverage"
    ] == 1.0
    assert calibrated["splits"]["future_time"]["arms"]["nominal"][
        "interval_calibration_provenance"
    ]["artifact_sha256"] == artifact.artifact_sha256


def test_interval_calibration_must_be_disjoint_from_evaluated_holdout() -> None:
    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    assigned["nominal_interval_low"] = assigned["nominal_prediction"] - 20
    assigned["nominal_interval_high"] = assigned["nominal_prediction"] + 20
    assigned["nominal_interval_status"] = "calibrated_held_out"
    artifact = build_interval_calibration_artifact(
        _calibration_frame(record_id="record_8"), arm="nominal"
    )

    with pytest.raises(ValueError, match="overlaps evaluated holdout"):
        evaluate_normalization_arms(
            assigned,
            future_cutoff=date(2026, 1, 1),
            group_holdout_fraction=0.5,
            interval_calibration_artifacts_by_arm={"nominal": artifact},
        )


def test_interval_artifact_hash_and_generated_bounds_are_verified() -> None:
    artifact = build_interval_calibration_artifact(
        _calibration_frame(), arm="nominal"
    )
    with pytest.raises(ValueError, match="SHA-256"):
        validate_interval_calibration_artifact(
            artifact.model_copy(update={"artifact_sha256": "d" * 64})
        )

    assigned = assign_leakage_safe_splits(
        _frame(), future_cutoff=date(2026, 1, 1), holdout_fraction=0.5
    )
    assigned["nominal_interval_low"] = assigned["actual"] - 1
    assigned["nominal_interval_high"] = assigned["actual"] + 1
    assigned["nominal_interval_status"] = "calibrated_held_out"
    with pytest.raises(ValueError, match="bounds do not match"):
        evaluate_normalization_arms(
            assigned,
            future_cutoff=date(2026, 1, 1),
            group_holdout_fraction=0.5,
            interval_calibration_artifacts_by_arm={"nominal": artifact},
        )

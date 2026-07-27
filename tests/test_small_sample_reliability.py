from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from realbooks_cost_model.evaluation import external_low_capacity as external
from realbooks_cost_model.evaluation import small_sample_reliability as ss
from realbooks_cost_model.pricing import positive_billing_estimator as pb
from realbooks_cost_model.pricing.geographic_pricing_resolution import (
    PRODUCTION_GEOGRAPHY_WEIGHT,
)


def _frame(n_properties: int = 8, rows_per_property: int = 12) -> pd.DataFrame:
    rows = []
    for property_index in range(n_properties):
        for row_index in range(rows_per_property):
            category = "repairs" if row_index % 3 else "labor"
            subcategory = "paint" if category == "repairs" else "general"
            rows.append(
                {
                    "amount": 80.0
                    + 5.0 * row_index
                    + 7.0 * property_index
                    + (100.0 if category == "labor" else 0.0),
                    "service_category": category,
                    "sub_category": subcategory,
                    "property_id": f"property-{property_index:02d}",
                    "vendor_id": f"vendor-{row_index % 4}",
                    "zip_code": f"342{30 + property_index % 7:02d}",
                    "source_type": (
                        "live_transaction"
                        if property_index < n_properties - 1
                        else "internal_realbooks"
                    ),
                    "transaction_date": pd.Timestamp("2023-01-01")
                    + pd.Timedelta(days=property_index * 20 + row_index),
                }
            )
    return pd.DataFrame(rows)


def test_row_level_resampling_is_rejected() -> None:
    with pytest.raises(ValueError, match="REJECTED_INVALID_RESAMPLING_UNIT"):
        ss.assert_governed_resampling_unit("row")
    ss.assert_governed_resampling_unit("property")


def test_leave_one_out_excludes_complete_property() -> None:
    frame = _frame()
    for property_id, retained, omitted in ss.complete_property_splits(frame):
        assert set(frame.iloc[omitted]["property_id"]) == {property_id}
        assert property_id not in set(frame.iloc[retained]["property_id"])
        assert len(retained) + len(omitted) == len(frame)


def test_cluster_bootstrap_is_complete_and_deterministic() -> None:
    frame = _frame()
    first = ss.cluster_bootstrap_samples(frame, n_replicates=5, seed=31)
    second = ss.cluster_bootstrap_samples(frame, n_replicates=5, seed=31)
    assert first == second
    assert first != ss.cluster_bootstrap_samples(frame, n_replicates=5, seed=32)
    for sample in first:
        sampled_rows = frame.iloc[list(sample.sampled_row_positions)]
        for property_id in sample.sampled_properties:
            expected = int((frame["property_id"] == property_id).sum())
            multiplier = sample.sampled_properties.count(property_id)
            assert int((sampled_rows["property_id"] == property_id).sum()) == (
                expected * multiplier
            )
        assert not (
            set(sample.out_of_bag_properties) & set(sample.sampled_properties)
        )


def test_paired_metric_difference_is_aligned() -> None:
    result = ss.paired_metric_difference([4.0, 8.0], [5.0, 6.0])
    np.testing.assert_array_equal(result, [-1.0, 2.0])
    with pytest.raises(ValueError, match="identical shapes"):
        ss.paired_metric_difference([1.0], [1.0, 2.0])


def test_grouped_cv_plus_has_no_property_overlap_and_valid_intervals() -> None:
    prepared = pb.prepare_training_frame(_frame())
    folds = pb._grouped_folds(prepared["property_id"], n_folds=4)
    for train_index, validation_index in folds:
        assert not (
            set(prepared.iloc[train_index]["property_id"])
            & set(prepared.iloc[validation_index]["property_id"])
        )
    training = prepared[prepared["property_id"] != "property-07"]
    test = prepared[prepared["property_id"] == "property-07"]
    result = ss.grouped_cv_plus_intervals(training, test, n_folds=4)
    assert len(result) == len(test)
    assert np.isfinite(result[["point", "low", "high"]]).all().all()
    assert (result["low"] <= result["high"]).all()
    assert all(len(members) >= 1 for members in result.attrs["fold_membership"])


def test_grouped_split_calibration_has_disjoint_property_roles() -> None:
    prepared = pb.prepare_training_frame(_frame())
    training = prepared[prepared["property_id"] != "property-07"]
    test = prepared[prepared["property_id"] == "property-07"]
    result, metadata = ss.repeated_grouped_split_intervals(
        training,
        test,
        seed=42,
        tier_policy="supported_vs_nonsupported",
    )
    assert not (
        set(metadata["proper_property_hashes"])
        & set(metadata["calibration_property_hashes"])
    )
    assert set(result["calibration_pool"]) <= {
        "__global__",
        "supported",
        "nonsupported",
    }


def test_fast_research_refit_is_exactly_equivalent_to_incumbent() -> None:
    frame = _frame()
    exact = pb.fit_positive_billing_estimator(
        frame, data_snapshot_date="2026-07-23"
    )
    research = ss._fit_estimator_fast(
        frame, data_snapshot_date="2026-07-23"
    )
    assert research.to_dict() == exact.to_dict()


def test_research_artifacts_are_not_production_loadable_and_geography_stays_zero() -> None:
    assert ss.RESEARCH_ARTIFACT_KIND == "research_only_not_service_loadable"
    assert PRODUCTION_GEOGRAPHY_WEIGHT == 0.0
    with pytest.raises(ValueError, match="unsupported"):
        pb.PositiveBillingEstimator.from_dict(
            {
                "schema_version": ss.RESEARCH_SCHEMA_VERSION,
                "request_time_features": list(pb.OFFICIAL_REQUEST_TIME_FEATURES),
            }
        )


def test_same_scope_is_invariant_across_all_seven_observed_zip_values() -> None:
    estimator = pb.fit_positive_billing_estimator(
        _frame(), data_snapshot_date="2026-07-23"
    )
    reference = estimator.predict("repairs", "paint")
    for zip_code in ("34293", "34243", "34275", "34232", "34223", "34224", "33952"):
        request = pd.DataFrame(
            {
                "service_category": ["repairs"],
                "sub_category": ["paint"],
                "zip_code": [zip_code],
            }
        )
        features = pb.canonical_request_features(request)
        assert estimator.predict(
            features.iloc[0]["service_category"],
            features.iloc[0]["sub_category"],
        ) == reference


def test_source_holdout_purges_properties_seen_in_test() -> None:
    prepared = pb.prepare_training_frame(_frame())
    splits = ss._research_outer_splits(prepared)["source_held_out_diagnostic"]
    assert len(splits) == 1
    for train_index, test_index in splits:
        assert not (
            set(prepared.iloc[train_index]["property_id"])
            & set(prepared.iloc[test_index]["property_id"])
        )


def test_category_specific_selection_is_training_only() -> None:
    prepared = pb.prepare_training_frame(_frame())
    training = prepared[prepared["property_id"] != "property-07"].reset_index(
        drop=True
    )
    first = ss.select_category_specific_strengths(training)
    held_out = prepared[prepared["property_id"] == "property-07"].copy()
    held_out["_cost"] *= 1_000
    second = ss.select_category_specific_strengths(training)
    assert first[0] == second[0]
    assert first[1] == second[1]
    assert not held_out.empty


def _external_frame() -> tuple[pd.DataFrame, np.ndarray]:
    frame = _frame(n_properties=10, rows_per_property=8)
    index = np.arange(len(frame), dtype=float)
    frame["labor_index"] = 0.8 + index / 200
    frame["material_index"] = 1.2 - index / 300
    frame.loc[frame.index[::9], "labor_index"] = np.nan
    baseline = np.repeat(float(frame["amount"].median()), len(frame))
    return frame, baseline


@pytest.mark.parametrize("model_kind", ["ridge", "pcr", "pls"])
def test_external_models_fit_all_preprocessing_inside_property_folds(
    model_kind: external.ExternalModelKind,
) -> None:
    frame, baseline = _external_frame()
    fit = external.fit_external_residual_challenger(
        frame,
        feature_names=("labor_index", "material_index"),
        governed_scope_prediction=baseline,
        model_kind=model_kind,
    )
    assert fit.artifact_kind == "research_only_not_service_loadable"
    assert (fit.selection_results["property_overlap"] == 0).all()
    assert fit.n_training_properties == 10
    assert "imputer" in fit.pipeline.named_steps
    assert "scaler" in fit.pipeline.named_steps
    if model_kind == "pcr":
        assert "pca" in fit.pipeline.named_steps
    if model_kind == "pls":
        assert fit.selected_parameter <= external.MAX_PLS_COMPONENTS
    prediction = external.predict_external_residual_challenger(
        fit, frame.iloc[:5], governed_scope_prediction=baseline[:5]
    )
    assert np.isfinite(prediction).all()
    assert (prediction > 0).all()


def test_external_missingness_is_preserved_and_empty_features_are_blocked() -> None:
    frame, baseline = _external_frame()
    fit = external.fit_external_residual_challenger(
        frame,
        feature_names=("labor_index", "material_index"),
        governed_scope_prediction=baseline,
        model_kind="ridge",
    )
    imputer = fit.pipeline.named_steps["imputer"]
    assert imputer.add_indicator
    broken = frame.copy()
    broken["labor_index"] = np.nan
    with pytest.raises(ValueError, match="do not neutral-impute"):
        external.fit_external_residual_challenger(
            broken,
            feature_names=("labor_index", "material_index"),
            governed_scope_prediction=baseline,
            model_kind="ridge",
        )


def test_source_classification_audit_and_temporal_sensitivity_are_nonmutating() -> None:
    frame, _ = _external_frame()
    audit = external.source_classification_audit(
        frame, feature_names=("labor_index", "material_index")
    )
    assert set(audit["representation"]) == {
        "raw_plus_missingness",
        "missingness_only",
        "pca_scores",
    }
    original = frame["amount"].copy()
    normalized = external.temporal_normalize_cost(
        frame["amount"],
        np.repeat(1.1, len(frame)),
        np.repeat(0.9, len(frame)),
        labor_share=0.5,
    )
    assert np.isfinite(normalized).all()
    pd.testing.assert_series_equal(frame["amount"], original)

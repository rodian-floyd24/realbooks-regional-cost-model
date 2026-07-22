from __future__ import annotations

import pandas as pd
import pytest

from realbooks_cost_model.pricing import positive_billing_estimator as pb


def _frame(n: int = 80) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "amount": [100.0 + i for i in range(n)],
            "service_category": ["repairs"] * n,
            "sub_category": ["paint" if i < n - 1 else "rare" for i in range(n)],
            "property_id": [f"p{i % 8}" for i in range(n)],
            "vendor_id": [f"v{i % 5}" for i in range(n)],
            "zip_code": [f"342{30 + i % 7:02d}" for i in range(n)],
            "transaction_date": pd.date_range("2023-01-01", periods=n, freq="3D"),
            "job_size": [999] * n,
        }
    )


def test_request_time_features_are_complete_and_exclusive() -> None:
    frame = _frame(8)
    features = pb.canonical_request_features(frame)
    assert list(features) == ["service_category", "sub_category"]
    changed = frame.copy()
    changed["amount"] *= 100
    changed["zip_code"] = "99999"
    changed["job_size"] = range(len(changed))
    pd.testing.assert_frame_equal(features, pb.canonical_request_features(changed))
    with pytest.raises(ValueError, match="deployment-invalid"):
        pb.assert_official_feature_contract(["service_category", "job_size"])


def test_missing_subcategory_never_becomes_nan_string() -> None:
    frame = _frame(8)
    frame["sub_category"] = [None, float("nan"), "", "None", "paint", None, "null", "unknown"]
    values = pb.canonical_request_features(frame)["sub_category"]
    assert "nan" not in set(values)
    assert values.iloc[0] == pb.UNKNOWN_SUBCATEGORY


def test_partial_pooling_serialization_and_geographic_invariance(tmp_path) -> None:
    estimator = pb.fit_positive_billing_estimator(_frame(), data_snapshot_date="2026-07-14")
    rare = estimator.predict("repairs", "rare")
    parent = estimator.predict("repairs", None)
    assert rare.point_estimate is not None and parent.point_estimate is not None
    assert rare.fallback_level == "parent_category_fallback"  # singleton lands outside point-fit
    assert rare.evidence_tier == pb.EvidenceTier.parent_category_fallback
    artifact = pb.save_estimator(estimator, tmp_path / "estimator.json")
    loaded = pb.load_estimator(artifact)
    assert loaded.predict("repairs", "paint") == estimator.predict("repairs", "paint")
    assert loaded.artifact_id == estimator.artifact_id
    payload = loaded.to_dict()
    assert payload["evidence_policy"]["source"] == "serialized_point_fit_support_only"
    assert payload["request_time_features"] == ["service_category", "sub_category"]


def test_future_rows_cannot_change_existing_request_features() -> None:
    original = _frame(12)
    before = pb.canonical_request_features(original)
    future = _frame(5)
    future["property_id"] = "p0"
    future["transaction_date"] = pd.date_range("2030-01-01", periods=5)
    combined = pd.concat([original, future], ignore_index=True)
    pd.testing.assert_frame_equal(
        before.reset_index(drop=True),
        pb.canonical_request_features(combined).iloc[: len(original)].reset_index(drop=True),
    )

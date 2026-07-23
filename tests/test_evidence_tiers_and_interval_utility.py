from __future__ import annotations

import math

import pandas as pd
import pytest

from realbooks_cost_model.pricing import interval_utility as iu
from realbooks_cost_model.pricing import positive_billing_estimator as pb


def _tier_frame() -> pd.DataFrame:
    rows = []
    for i in range(200):
        if i % 10 == 0:
            sub = None
        elif i % 10 == 1:
            sub = "sparse"
        else:
            sub = "supported"
        rows.append(
            {
                "amount": 100.0 + i,
                "service_category": "repairs",
                "sub_category": sub,
                "property_id": f"p{i % 10}",
                "vendor_id": f"v{i % 7}",
                "transaction_date": pd.Timestamp("2023-01-01")
                + pd.Timedelta(days=i),
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def estimator() -> pb.PositiveBillingEstimator:
    return pb.fit_positive_billing_estimator(_tier_frame())


def test_all_evidence_tiers_use_serialized_point_fit_support(estimator) -> None:
    supported = estimator.predict(" Repairs ", "SUPPORTED")
    sparse = estimator.predict("repairs", "sparse")
    unknown = estimator.predict("repairs", "not-in-artifact")
    missing = estimator.predict("repairs", None)
    global_result = estimator.predict("not-in-artifact", "anything")

    assert supported.evidence_tier == pb.EvidenceTier.supported_subcategory
    assert supported.subcategory_support_n >= pb.SUPPORTED_SUBCATEGORY_MIN_EVENTS
    assert 0 < supported.subcategory_weight < 1
    assert sparse.evidence_tier == pb.EvidenceTier.partially_pooled_subcategory
    assert 0 < sparse.subcategory_support_n < pb.SUPPORTED_SUBCATEGORY_MIN_EVENTS
    assert unknown.evidence_tier == pb.EvidenceTier.parent_category_fallback
    assert missing.evidence_tier == pb.EvidenceTier.parent_category_fallback
    assert global_result.evidence_tier == pb.EvidenceTier.global_fallback
    assert global_result.point_estimate == estimator.point_model.global_median
    assert all(result.point_estimate is not None for result in (supported, sparse, unknown, missing, global_result))


@pytest.mark.parametrize("value", [None, "", "  ", "nan", "None", float("nan")])
def test_missing_subcategory_never_creates_false_key(estimator, value) -> None:
    result = estimator.predict("repairs", value)
    assert result.evidence_tier == pb.EvidenceTier.parent_category_fallback
    assert result.subcategory_support_n == 0


@pytest.mark.parametrize("category", [None, "", "  ", "NaN", "!!!"])
def test_missing_or_malformed_category_routes_global(estimator, category) -> None:
    assert estimator.predict(category, None).evidence_tier == pb.EvidenceTier.global_fallback


def test_evidence_metadata_round_trips_stably(estimator, tmp_path) -> None:
    path = pb.save_estimator(estimator, tmp_path / "artifact.json")
    loaded = pb.load_estimator(path)
    assert loaded.predict("repairs", "sparse") == estimator.predict("repairs", "sparse")
    assert loaded.to_dict()["artifact_id"] == estimator.to_dict()["artifact_id"]


@pytest.mark.parametrize(
    ("point", "low", "high", "severity", "code", "ratio"),
    [
        (100.0, 0.0, 200.0, "NORMAL", None, 2.0),
        (100.0, 0.0, 200.01, "BROAD", iu.BROAD_PREDICTIVE_INTERVAL, 2.0001),
        (100.0, 0.0, 500.0, "BROAD", iu.BROAD_PREDICTIVE_INTERVAL, 5.0),
        (100.0, 0.0, 500.01, "VERY_BROAD", iu.VERY_BROAD_PREDICTIVE_INTERVAL, 5.0001),
        (0.0, 0.0, 1.0, "VERY_BROAD", iu.VERY_BROAD_PREDICTIVE_INTERVAL, 1e9),
        (1e-12, 0.0, 1.0, "VERY_BROAD", iu.VERY_BROAD_PREDICTIVE_INTERVAL, 1e9),
    ],
)
def test_interval_utility_boundaries(point, low, high, severity, code, ratio) -> None:
    result = iu.evaluate_interval_utility(point, low, high)
    assert result.warning_status is (code is not None)
    assert result.relative_interval_width == pytest.approx(ratio)
    assert result.severity == severity
    assert result.warning_code == code
    assert result.broad_threshold == 2.0
    assert result.very_broad_threshold == 5.0
    assert result.threshold_version == "relative-width-severity-provisional.v2"


@pytest.mark.parametrize(
    ("point", "low", "high"),
    [(None, 0.0, 1.0), (1.0, None, 2.0), (1.0, 2.0, 1.0), (1.0, -1.0, 2.0), (math.inf, 0.0, 2.0)],
)
def test_interval_utility_invalid_inputs_are_not_available(point, low, high) -> None:
    result = iu.evaluate_interval_utility(point, low, high)
    assert result.relative_interval_width is None
    assert not result.warning_status
    assert result.severity == "NOT_AVAILABLE"


def test_general_contractor_ratio_triggers_provisional_warning() -> None:
    result = iu.evaluate_interval_utility(1594.21296296, 153.70811411, 9098.00846105)
    assert result.warning_status
    assert result.warning_code == iu.VERY_BROAD_PREDICTIVE_INTERVAL
    assert result.severity == "VERY_BROAD"


def test_legacy_interval_policy_remains_readable() -> None:
    result = iu.evaluate_interval_utility_v1(100.0, 0.0, 300.01)
    assert result.threshold_version == "relative-width-provisional.v1"
    assert result.warning_code == iu.INSUFFICIENT_SCOPE_SPECIFICITY

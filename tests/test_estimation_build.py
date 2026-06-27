"""End-to-end: canonical CSV → schema adapter → fitted CostEstimator → estimate."""
import os

import pandas as pd
import pytest

from realbooks_cost_model.estimation.build import (
    build_estimator_from_canonical,
    select_observed_truth,
)
from realbooks_cost_model.estimation.contracts import EstimateRequest

REPO = os.path.dirname(os.path.dirname(__file__))
FIXTURE = os.path.join(REPO, "tests", "fixtures", "estimation", "canonical_sample.csv")
REAL_CANONICAL = os.path.join(REPO, "data", "processed", "k5_canonical_transactions.csv")


# --------------------------------------------------------------------------- #
# Observed-truth selection
# --------------------------------------------------------------------------- #
def test_select_observed_truth_drops_external_benchmark():
    df = pd.DataFrame([
        {"canonical_transaction_id": "a", "amount": 100, "service_category": "painting",
         "source_type": "live_transaction"},
        {"canonical_transaction_id": "b", "amount": 999, "service_category": "painting",
         "source_type": "cost_to_renovate"},  # benchmark — must be excluded
        {"canonical_transaction_id": "c", "amount": 120, "service_category": "painting",
         "source_type": "internal_realbooks"},
    ])
    observed = select_observed_truth(df)
    assert set(observed["transaction_id"]) == {"a", "c"}
    assert 999 not in observed["amount"].tolist()


# --------------------------------------------------------------------------- #
# End-to-end build from a sanitized canonical CSV
# --------------------------------------------------------------------------- #
def test_build_from_fixture_matches_known_cohort():
    est = build_estimator_from_canonical(FIXTURE)
    it = est.estimate_item(EstimateRequest(category="flooring_install", zip_code="34293"))
    assert it.fallback_level == "category×zip"
    assert it.geographic_level_used == "zip"
    assert it.sample_support == 5
    assert it.low_estimate == 200.0 and it.high_estimate == 400.0   # observed p25/p75
    assert 330 < it.central_estimate < 350                          # 300 blended toward 350
    # Regression for the source-type fix: live_transaction rows are observed truth,
    # not benchmark. Previously only `internal_realbooks` counted, so a real-data
    # cohort would have been mislabeled benchmark-heavy.
    assert it.source_basis["observed_internal"] == 1.0


def test_build_project_estimate_is_deterministic_and_not_naive():
    est = build_estimator_from_canonical(FIXTURE)
    reqs = [
        EstimateRequest(category="flooring_install", zip_code="34293", room="kitchen"),
        EstimateRequest(category="painting", zip_code="34293", room="kitchen"),
    ]
    p1 = est.estimate_project(reqs)
    p2 = est.estimate_project(reqs)
    assert p1.model_dump() == p2.model_dump()                       # deterministic
    assert p1.high_estimate <= p1.naive_high                        # quadrature ≤ naive
    assert p1.central_estimate > 0 and p1.low_estimate >= 0


def test_build_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        build_estimator_from_canonical(os.path.join(REPO, "does_not_exist.csv"))


# --------------------------------------------------------------------------- #
# Real-data smoke (skip if the gitignored canonical dataset is absent)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not os.path.exists(REAL_CANONICAL),
                    reason="canonical dataset not present (run reconciliation first)")
def test_real_canonical_builds_and_estimates():
    est = build_estimator_from_canonical(REAL_CANONICAL)
    it = est.estimate_item(EstimateRequest(category="repairs_maintenance",
                                           zip_code="34293", county="Sarasota", state="FL"))
    assert it.central_estimate > 0
    assert it.low_estimate <= it.central_estimate <= it.high_estimate
    # All 1,246 canonical rows are observed internal truth (no benchmark leakage).
    assert it.source_basis["observed_internal"] == 1.0

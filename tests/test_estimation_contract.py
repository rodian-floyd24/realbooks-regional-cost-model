"""Estimate contract: schema unification, deterministic estimator, aggregation."""
import pandas as pd
import pytest

from realbooks_cost_model.data.schema import (
    CANONICAL_COLUMNS,
    CanonicalTransaction,
    normalize_transactions,
)
from realbooks_cost_model.estimation.contracts import EstimateRequest
from realbooks_cost_model.estimation.estimator import CostEstimator


# --------------------------------------------------------------------------- #
# Schema unification
# --------------------------------------------------------------------------- #
def test_normalize_modeling_dataset_to_canonical():
    df = pd.DataFrame([
        {"record_id": "RB-1", "observed_cost": 1200.0, "item_category": "painting",
         "item_subcategory": "interior", "zip_code": "34293", "state": "FL",
         "project_date": "2023-06-01", "unit_type": "job"},
    ])
    out = normalize_transactions(df, "modeling_dataset")
    assert list(out.columns) == CANONICAL_COLUMNS
    row = out.iloc[0]
    assert row["transaction_id"] == "RB-1" and row["amount"] == 1200.0
    assert row["category"] == "painting" and row["subcategory"] == "interior"
    assert row["unit"] == "job"
    CanonicalTransaction.model_validate(row.to_dict())  # validates as canonical


def test_normalize_k5_and_expense_share_schema():
    k5 = pd.DataFrame([{"observation_id": "k5_1", "amount": 10.0, "service_category": "hvac",
                        "vendor_id": "v", "zip_code": "34232"}])
    exp = pd.DataFrame([{"transaction_id": "e1", "amount": 20.0, "category": "hvac",
                         "vendor": "Lowe's", "zip_code": "34232"}])
    a = normalize_transactions(k5, "k5_cleaned")
    b = normalize_transactions(exp, "expense_reports")
    assert list(a.columns) == list(b.columns) == CANONICAL_COLUMNS
    assert a.iloc[0]["vendor"] == "v" and b.iloc[0]["vendor"] == "Lowe's"


def test_normalize_unknown_source_raises():
    with pytest.raises(ValueError):
        normalize_transactions(pd.DataFrame(), "nope")


# --------------------------------------------------------------------------- #
# Contract types
# --------------------------------------------------------------------------- #
def test_estimate_request_defaults_and_taxonomy_validation():
    r = EstimateRequest(category="painting")
    assert r.quantity == 1.0
    with pytest.raises(Exception):
        EstimateRequest(category="painting", finish_tier="gold")  # not in taxonomy


# --------------------------------------------------------------------------- #
# Estimator
# --------------------------------------------------------------------------- #
def _fitted() -> CostEstimator:
    rows = []
    for a in [100, 200, 300, 400, 500]:
        rows.append({"category": "flooring_install", "subcategory": None, "zip_code": "34293",
                     "county": "Sarasota", "metro_area": None, "state": "FL", "amount": a,
                     "source_type": "internal_realbooks"})
    for a in [1000, 1100, 1200]:
        rows.append({"category": "flooring_install", "subcategory": None, "zip_code": "33602",
                     "county": "Hillsborough", "metro_area": None, "state": "FL", "amount": a,
                     "source_type": "internal_realbooks"})
    for a in [250, 260]:  # sparse subcategory (n=2), different ZIP to keep cohorts clean
        rows.append({"category": "flooring_install", "subcategory": "tile", "zip_code": "34232",
                     "county": "Sarasota", "metro_area": None, "state": "FL", "amount": a,
                     "source_type": "internal_realbooks"})
    for a in [200, 300, 400]:
        rows.append({"category": "painting", "subcategory": None, "zip_code": "34293",
                     "county": "Sarasota", "metro_area": None, "state": "FL", "amount": a,
                     "source_type": "internal_realbooks"})
    return CostEstimator(min_support=3).fit(pd.DataFrame(rows))


def test_item_uses_empirical_median_quantiles_and_credibility():
    est = _fitted()
    it = est.estimate_item(EstimateRequest(category="flooring_install", zip_code="34293"))
    assert it.fallback_level == "category×zip"
    assert it.geographic_level_used == "zip"
    assert it.sample_support == 5
    assert it.low_estimate == 200.0 and it.high_estimate == 400.0   # observed p25/p75
    # local median 300 blended toward the broader category median (~350)
    assert 330 < it.central_estimate < 350
    assert it.method == "empirical_median_credibility_weighted"
    assert any("not a confidence interval" in w for w in it.warnings)
    assert "category×zip:n=5" in it.fallback_trace


def test_quantity_scales_estimate():
    est = _fitted()
    one = est.estimate_item(EstimateRequest(category="flooring_install", zip_code="34293"))
    two = est.estimate_item(EstimateRequest(category="flooring_install", zip_code="34293", quantity=2))
    assert two.central_estimate == pytest.approx(one.central_estimate * 2, abs=0.02)
    assert two.high_estimate == pytest.approx(one.high_estimate * 2, abs=0.02)


def test_hierarchical_fallback_from_sparse_subcategory():
    est = _fitted()
    it = est.estimate_item(EstimateRequest(category="flooring_install", subcategory="tile"))
    # tile has only 2 obs (< min_support) -> falls back to the category cohort
    assert it.fallback_level == "category"
    assert any(t.startswith("subcategory:n=2") for t in it.fallback_trace)


def test_determinism():
    est = _fitted()
    req = EstimateRequest(category="flooring_install", zip_code="34293")
    assert est.estimate_item(req).model_dump() == est.estimate_item(req).model_dump()


def test_room_and_project_aggregation_is_not_naive():
    est = _fitted()
    reqs = [EstimateRequest(category="painting", room="kitchen"),
            EstimateRequest(category="flooring_install", zip_code="34293", room="kitchen")]
    room = est.estimate_room("kitchen", reqs)
    # central rolls up additively
    assert room.central_estimate == pytest.approx(sum(i.central_estimate for i in room.items), abs=0.02)
    # naive band retained, but the reported band is narrower (quadrature)
    assert room.naive_high == pytest.approx(sum(i.high_estimate for i in room.items), abs=0.02)
    assert room.high_estimate < room.naive_high
    assert room.low_estimate >= 0.0
    assert any("quadrature" in w for w in room.warnings)

    proj = est.estimate_project(reqs)
    assert proj.rooms and proj.central_estimate == pytest.approx(room.central_estimate, abs=0.02)
    assert proj.high_estimate <= proj.naive_high


def test_unseen_category_falls_back_to_global_with_warning():
    est = _fitted()
    it = est.estimate_item(EstimateRequest(category="does_not_exist"))
    assert it.fallback_level == "global"
    assert it.fallback_trace[-1].startswith("global:")
    assert any("Fell back to 'global'" in w for w in it.warnings)


def test_estimate_on_empty_estimator_raises():
    import pandas as pd
    empty = CostEstimator().fit(pd.DataFrame({"category": [], "amount": []}))
    with pytest.raises(ValueError):
        empty.estimate_item(EstimateRequest(category="x"))
